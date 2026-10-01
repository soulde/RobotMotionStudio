"""Qt-facing application state and asynchronous dataset/motion loading."""

from __future__ import annotations

import logging
from concurrent.futures import Future, ThreadPoolExecutor
from pathlib import Path

from PySide6.QtCore import Property, QObject, QTimer, Signal, Slot
from PySide6.QtWidgets import QFileDialog

from robot_motion_studio.core.models import (
    MotionInfo,
    PlaybackState,
    SkeletonDefinition,
    SkeletonMotion,
)
from robot_motion_studio.core.playback import PlaybackClock
from robot_motion_studio.core.timecode import parse_time_input
from robot_motion_studio.dataset.adapters.soma_bvh import parse_bvh
from robot_motion_studio.dataset.scanner import filter_motions, scan_dataset
from robot_motion_studio.timeline import TimelineViewModel
from robot_motion_studio.viewport.controller import ViewportController

logger = logging.getLogger(__name__)


class AppController(QObject):
    """Own dataset selection, loaded motion, and the single playback clock."""

    datasetRootChanged = Signal()
    datasetStatsChanged = Signal()
    motionsChanged = Signal()
    groupedMotionsChanged = Signal()
    selectedIndexChanged = Signal()
    activeMotionChanged = Signal()
    statusMessageChanged = Signal()
    playbackStateChanged = Signal()
    skeletonFrameChanged = Signal()
    datasetScanned = Signal()
    datasetScanFailed = Signal()
    motionLoaded = Signal()
    motionLoadFailed = Signal()

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._dataset_root = ""
        self._dataset_duration_hours = 0.0
        self._dataset_frame_count = 0
        self._all_motions: list[MotionInfo] = []
        self._visible_motions: list[MotionInfo] = []
        self._grouped_motions: list[dict[str, object]] = []
        self._search_query = ""
        self._selected_index = -1
        self._active_motion: dict[str, object] = {}
        self._skeleton: SkeletonDefinition | None = None
        self._motion: SkeletonMotion | None = None
        self._clock: PlaybackClock | None = None
        self._playback_snapshot: PlaybackState | None = None
        self._viewport = ViewportController(self)
        self._timeline_view = TimelineViewModel(self)
        self._status_message = "Choose a folder containing SOMA BVH files."
        self._scan_revision = 0
        self._load_revision = 0
        self._executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="rms-io")
        self._pending_futures: dict[tuple[str, int], Future[object]] = {}
        self._task_roots: dict[int, str] = {}
        self._task_paths: dict[int, Path] = {}
        self._task_timer = QTimer(self)
        self._task_timer.setInterval(25)
        self._task_timer.timeout.connect(self._poll_tasks)
        self._timer = QTimer(self)
        self._timer.setInterval(16)
        self._timer.timeout.connect(self._tick_clock)
        self.destroyed.connect(lambda: self._executor.shutdown(wait=False, cancel_futures=True))

    datasetRoot = Property(str, lambda self: self._dataset_root, notify=datasetRootChanged)
    datasetDurationHours = Property(
        float, lambda self: self._dataset_duration_hours, notify=datasetStatsChanged
    )
    datasetFrameCount = Property(
        int, lambda self: self._dataset_frame_count, notify=datasetStatsChanged
    )
    motions = Property("QVariantList", lambda self: self._motion_maps(), notify=motionsChanged)
    groupedMotions = Property(
        "QVariantList", lambda self: self._grouped_motions, notify=groupedMotionsChanged
    )
    selectedIndex = Property(int, lambda self: self._selected_index, notify=selectedIndexChanged)
    totalMotions = Property(int, lambda self: len(self._visible_motions), notify=motionsChanged)
    activeMotion = Property(
        "QVariantMap", lambda self: self._active_motion, notify=activeMotionChanged
    )
    statusMessage = Property(str, lambda self: self._status_message, notify=statusMessageChanged)
    currentTime = Property(
        float, lambda self: self._state_value("current_time"), notify=playbackStateChanged
    )
    currentFrame = Property(
        int, lambda self: self._state_value("current_frame"), notify=playbackStateChanged
    )
    duration = Property(
        float, lambda self: self._state_value("duration"), notify=playbackStateChanged
    )
    totalFrames = Property(
        int, lambda self: self._state_value("total_frames"), notify=playbackStateChanged
    )
    fps = Property(float, lambda self: self._state_value("fps"), notify=playbackStateChanged)
    speed = Property(float, lambda self: self._state_value("speed"), notify=playbackStateChanged)
    playing = Property(bool, lambda self: self._state_value("playing"), notify=playbackStateChanged)
    direction = Property(
        int, lambda self: self._state_value("direction"), notify=playbackStateChanged
    )
    playbackState = Property(
        "QVariantMap", lambda self: self._state_map(), notify=playbackStateChanged
    )
    viewport = Property(QObject, lambda self: self._viewport, constant=True)
    timelineView = Property(QObject, lambda self: self._timeline_view, constant=True)
    jointNames = Property(
        "QVariantList",
        lambda self: self._skeleton.joint_names if self._skeleton else [],
        notify=skeletonFrameChanged,
    )
    jointParents = Property(
        "QVariantList",
        lambda self: self._skeleton.parents.tolist() if self._skeleton else [],
        notify=skeletonFrameChanged,
    )
    jointPositions = Property(
        "QVariantList", lambda self: self._joint_positions(), notify=skeletonFrameChanged
    )

    @Slot()
    def choose_dataset_root(self) -> None:
        selected = QFileDialog.getExistingDirectory(
            None, "Choose SOMA BVH Dataset", self._dataset_root
        )
        if selected:
            self.set_dataset_root(selected)

    @Slot(str)
    def set_dataset_root(self, path: str) -> None:
        root = str(Path(path).expanduser())
        self._scan_revision += 1
        self._load_revision += 1
        self._dataset_root = root
        self._dataset_duration_hours = 0.0
        self._dataset_frame_count = 0
        self.datasetStatsChanged.emit()
        self.datasetRootChanged.emit()
        self._clear_motion()
        self._all_motions = []
        self._visible_motions = []
        self._grouped_motions = []
        self._selected_index = -1
        self.motionsChanged.emit()
        self.groupedMotionsChanged.emit()
        self.selectedIndexChanged.emit()
        self._set_status(f"Scanning {root}…")
        revision = self._scan_revision
        self._task_roots[revision] = root
        self._pending_futures[("scan", revision)] = self._executor.submit(scan_dataset, Path(root))
        self._task_timer.start()

    @Slot()
    def refresh_dataset(self) -> None:
        if self._dataset_root:
            self.set_dataset_root(self._dataset_root)

    @Slot(str)
    def set_search_query(self, query: str) -> None:
        self._search_query = query
        self._rebuild_visible_motions()

    @Slot(int)
    def load_motion(self, index: int) -> None:
        if not 0 <= index < len(self._visible_motions):
            return
        info = self._visible_motions[index]
        self._selected_index = index
        self.selectedIndexChanged.emit()
        self._clear_motion()
        self._load_revision += 1
        self._set_status(f"Loading {info.name}…")
        revision = self._load_revision
        self._task_paths[revision] = info.path
        self._pending_futures[("load", revision)] = self._executor.submit(parse_bvh, info.path)
        self._task_timer.start()

    @Slot()
    def previous_motion(self) -> None:
        if self._selected_index > 0:
            self.load_motion(self._selected_index - 1)

    @Slot()
    def next_motion(self) -> None:
        if self._selected_index + 1 < len(self._visible_motions):
            self.load_motion(self._selected_index + 1)

    @Slot()
    def play(self) -> None:
        if self._clock is not None:
            state = self._clock.play()
            if state.playing:
                self._timer.start()
            self._emit_playback()

    @Slot()
    def toggle_playback(self) -> None:
        if self._clock is None:
            return
        if self._clock.state.playing:
            self.pause()
        else:
            self.play()

    @Slot()
    def reverse_playback(self) -> None:
        if self._clock is not None:
            self._clock.set_direction(-1)
            self.play()

    @Slot()
    def forward_playback(self) -> None:
        if self._clock is not None:
            self._clock.set_direction(1)
            self.play()

    @Slot()
    def pause(self) -> None:
        if self._clock is not None:
            self._clock.pause()
            self._timer.stop()
            self._emit_playback()

    @Slot(int)
    def seek_frame(self, frame: int) -> None:
        if self._clock is not None:
            self._clock.seek_frame(frame)
            self._emit_playback()

    @Slot(float)
    def seek_time(self, seconds: float) -> None:
        if self._clock is not None:
            self._clock.seek_time(seconds)
            self._emit_playback()

    @Slot(str, result=bool)
    def seek_time_text(self, value: str) -> bool:
        try:
            seconds = parse_time_input(value)
        except ValueError as error:
            self._set_status(str(error))
            return False
        self.seek_time(seconds)
        return True

    @Slot(str, result=bool)
    def seek_frame_text(self, value: str) -> bool:
        text = value.strip()
        if not text.isdecimal():
            self._set_status("Frame must be a non-negative integer.")
            return False
        self.seek_frame(int(text))
        return True

    @Slot(int)
    def step_frame(self, delta: int) -> None:
        if self._clock is not None:
            self._timer.stop()
            self._clock.step_frame(delta)
            self._emit_playback()

    @Slot()
    def previous_frame(self) -> None:
        self.step_frame(-1)

    @Slot()
    def next_frame(self) -> None:
        self.step_frame(1)

    @Slot(float)
    def jump_seconds(self, delta: float) -> None:
        if self._clock is not None:
            self._clock.jump_seconds(delta)
            self._emit_playback()

    @Slot(float)
    def set_speed(self, speed: float) -> None:
        if self._clock is not None:
            self._clock.set_speed(speed)
            self._emit_playback()

    @Slot()
    def home(self) -> None:
        self.seek_frame(0)

    @Slot()
    def end(self) -> None:
        self.seek_frame(self.totalFrames - 1)

    @Slot()
    def _tick_clock(self) -> None:
        if self._clock is None:
            self._timer.stop()
            return
        state = self._clock.tick()
        self._emit_playback(state)
        if not state.playing:
            self._timer.stop()

    @Slot()
    def _poll_tasks(self) -> None:
        for (task_type, revision), future in list(self._pending_futures.items()):
            if not future.done():
                continue
            self._pending_futures.pop((task_type, revision), None)
            try:
                result = future.result()
            except Exception as error:
                if task_type == "scan":
                    root = self._task_roots.pop(revision, "")
                    logger.exception("Dataset scan failed for %s", root)
                    self._on_scan_failed(revision, root, str(error))
                else:
                    path = self._task_paths.pop(revision, Path(""))
                    logger.exception("Motion load failed for %s", path)
                    self._on_load_failed(revision, str(path), str(error))
            else:
                if task_type == "scan":
                    root = self._task_roots.pop(revision, "")
                    self._on_scan_succeeded(revision, root, result)
                else:
                    path = self._task_paths.pop(revision, Path(""))
                    skeleton, motion = result
                    self._on_load_succeeded(revision, str(path), skeleton, motion)
        if not self._pending_futures:
            self._task_timer.stop()

    def _on_scan_succeeded(self, revision: int, root: str, motions: object) -> None:
        if revision != self._scan_revision or root != self._dataset_root:
            return
        self._all_motions = list(motions)
        self._dataset_duration_hours = sum(motion.duration for motion in self._all_motions) / 3600.0
        self._dataset_frame_count = sum(motion.frame_count for motion in self._all_motions)
        self.datasetStatsChanged.emit()
        self._rebuild_visible_motions()
        self._set_status(f"Indexed {len(self._all_motions)} motions.")
        self.datasetScanned.emit()

    def _on_scan_failed(self, revision: int, root: str, error: str) -> None:
        if revision != self._scan_revision or root != self._dataset_root:
            return
        self._set_status(f"Dataset scan failed: {error}")
        self.datasetScanFailed.emit()

    def _on_load_succeeded(
        self, revision: int, path: str, skeleton: object, motion: object
    ) -> None:
        if revision != self._load_revision:
            return
        self._skeleton = skeleton  # type: ignore[assignment]
        self._motion = motion  # type: ignore[assignment]
        assert isinstance(self._motion, SkeletonMotion)
        assert isinstance(self._skeleton, SkeletonDefinition)
        self._clock = PlaybackClock(self._motion.fps, self._motion.frame_count)
        self._viewport.set_motion(self._skeleton, self._motion)
        self._timeline_view.set_clip(self._motion.duration, self._motion.fps)
        matching = next((item for item in self._all_motions if str(item.path) == path), None)
        self._active_motion = self._motion_map(matching) if matching else {"path": path}
        self.activeMotionChanged.emit()
        self.skeletonFrameChanged.emit()
        self._emit_playback()
        self._set_status(f"Loaded {self._active_motion.get('name', Path(path).stem)}.")
        self.motionLoaded.emit()

    def _on_load_failed(self, revision: int, path: str, error: str) -> None:
        if revision != self._load_revision:
            return
        self._set_status(f"Could not load {Path(path).name}: {error}")
        self.motionLoadFailed.emit()

    def _clear_motion(self) -> None:
        self._timer.stop()
        self._clock = None
        self._playback_snapshot = None
        self._motion = None
        self._skeleton = None
        self._active_motion = {}
        self._viewport.clear()
        self._timeline_view.set_clip(0.0, 1.0)
        self.activeMotionChanged.emit()
        self.playbackStateChanged.emit()
        self.skeletonFrameChanged.emit()

    def _rebuild_visible_motions(self) -> None:
        selected_path = (
            self._visible_motions[self._selected_index].path
            if 0 <= self._selected_index < len(self._visible_motions)
            else None
        )
        self._visible_motions = filter_motions(self._all_motions, self._search_query)
        self._selected_index = next(
            (
                index
                for index, motion in enumerate(self._visible_motions)
                if motion.path == selected_path
            ),
            -1,
        )
        grouped: dict[str, list[dict[str, object]]] = {}
        for index, motion in enumerate(self._visible_motions):
            directory = motion.relative_path.parent.as_posix()
            if directory == ".":
                directory = "Root"
            grouped.setdefault(directory, []).append(self._motion_map(motion, index))
        self._grouped_motions = [
            {"directory": directory, "motions": items} for directory, items in grouped.items()
        ]
        self.motionsChanged.emit()
        self.groupedMotionsChanged.emit()
        self.selectedIndexChanged.emit()

    def _motion_maps(self) -> list[dict[str, object]]:
        return [
            self._motion_map(motion, index) for index, motion in enumerate(self._visible_motions)
        ]

    @staticmethod
    def _motion_map(info: MotionInfo | None, index: int | None = None) -> dict[str, object]:
        if info is None:
            return {}
        result: dict[str, object] = {
            "name": info.name,
            "path": str(info.path),
            "relativePath": info.relative_path.as_posix(),
            "frameCount": info.frame_count,
            "fps": info.fps,
            "duration": info.duration,
        }
        if index is not None:
            result["index"] = index
        return result

    def _state_value(self, name: str) -> object:
        state = self._playback_snapshot
        return (
            getattr(state, name)
            if state is not None
            else {
                "current_time": 0.0,
                "current_frame": 0,
                "duration": 0.0,
                "total_frames": 0,
                "fps": 0.0,
                "speed": 1.0,
                "playing": False,
                "direction": 1,
            }[name]
        )

    def _state_map(self) -> dict[str, object]:
        return {
            "currentTime": self._state_value("current_time"),
            "currentFrame": self._state_value("current_frame"),
            "duration": self._state_value("duration"),
            "totalFrames": self._state_value("total_frames"),
            "fps": self._state_value("fps"),
            "speed": self._state_value("speed"),
            "playing": self._state_value("playing"),
            "direction": self._state_value("direction"),
        }

    def _joint_positions(self) -> list[list[float]]:
        if self._motion is None or self._playback_snapshot is None:
            return []
        return self._motion.global_positions[self._playback_snapshot.current_frame].tolist()

    def _emit_playback(self, state: PlaybackState | None = None) -> None:
        if self._clock is not None:
            self._playback_snapshot = state if state is not None else self._clock.state
            self._viewport.set_frame(self._playback_snapshot.current_frame)
        else:
            self._playback_snapshot = None
        self.playbackStateChanged.emit()
        self.skeletonFrameChanged.emit()

    def _set_status(self, message: str) -> None:
        self._status_message = message
        self.statusMessageChanged.emit()


__all__ = ["AppController"]
