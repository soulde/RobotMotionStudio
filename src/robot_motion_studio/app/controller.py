"""Qt-facing application state and asynchronous dataset/motion loading."""

from __future__ import annotations

import logging
import math
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path

import numpy as np
from PySide6.QtCore import Property, QObject, QTimer, Signal, Slot
from PySide6.QtWidgets import QFileDialog

from robot_motion_studio.core.edit_commands import EditCommandStack
from robot_motion_studio.core.editing import (
    ClipSegment,
    FrameRange,
    MotionEditState,
    delete_segment,
    delete_selection,
    split_at_playhead,
    trim_left,
    trim_right,
    trim_to_selection,
)
from robot_motion_studio.core.models import (
    MotionInfo,
    PlaybackState,
    SkeletonDefinition,
    SkeletonMotion,
)
from robot_motion_studio.core.playback import PlaybackClock
from robot_motion_studio.core.project import (
    ProjectFileError,
    RMSProject,
    load_project,
    save_project,
)
from robot_motion_studio.core.timecode import parse_time_input
from robot_motion_studio.dataset.adapters.soma_bvh import export_bvh_clip, parse_bvh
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
    projectChanged = Signal()
    editStateChanged = Signal()
    projectRelinkRequired = Signal(str)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._dataset_root = ""
        self._project: RMSProject | None = None
        self._source_motion: SkeletonMotion | None = None
        self._active_edit_state: MotionEditState | None = None
        self._active_edit_is_stale = False
        self._active_motion_key = ""
        self._edit_history: dict[str, EditCommandStack[MotionEditState]] = {}
        self._restore_project_selection = False
        self._project_relink_path = ""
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
    projectName = Property(str, lambda self: self._project_name(), notify=projectChanged)
    projectPath = Property(
        str,
        lambda self: (
            str(self._project.project_path) if self._project and self._project.project_path else ""
        ),
        notify=projectChanged,
    )
    projectDirty = Property(
        bool, lambda self: bool(self._project and self._project.dirty), notify=projectChanged
    )
    canUndo = Property(bool, lambda self: self._history().can_undo, notify=editStateChanged)
    canRedo = Property(bool, lambda self: self._history().can_redo, notify=editStateChanged)
    activeSegmentId = Property(
        str,
        lambda self: self._active_edit_state.active_segment_id if self._active_edit_state else "",
        notify=editStateChanged,
    )
    editSegments = Property(
        "QVariantList", lambda self: self._segment_maps(), notify=editStateChanged
    )
    inFrame = Property(
        int,
        lambda self: (
            self._active_edit_state.in_frame
            if self._active_edit_state and self._active_edit_state.in_frame is not None
            else -1
        ),
        notify=editStateChanged,
    )
    outFrame = Property(
        int,
        lambda self: (
            self._active_edit_state.out_frame
            if self._active_edit_state and self._active_edit_state.out_frame is not None
            else -1
        ),
        notify=editStateChanged,
    )
    editSelectionValid = Property(
        bool,
        lambda self: bool(
            self._active_edit_state
            and self._active_edit_state.in_frame is not None
            and self._active_edit_state.out_frame is not None
            and self._active_edit_state.in_frame < self._active_edit_state.out_frame
        ),
        notify=editStateChanged,
    )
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

    @Slot(str, result=bool)
    def new_project(self, dataset_root: str) -> bool:
        """Create an unsaved project bound to one existing dataset root."""
        root = Path(dataset_root).expanduser().resolve(strict=False)
        if not root.is_dir():
            self._set_status(f"Dataset folder does not exist: {root}")
            return False
        self._project = RMSProject(dataset_root=root, dirty=True)
        self._edit_history.clear()
        self._restore_project_selection = False
        self._project_relink_path = ""
        self.projectChanged.emit()
        self.editStateChanged.emit()
        self.set_search_query("")
        self.set_dataset_root(str(root))
        return True

    @Slot(str, result=bool)
    @Slot(str, str, result=bool)
    def open_project(self, path: str, dataset_root_override: str = "") -> bool:
        """Load a project, optionally relinking its missing dataset root."""
        try:
            candidate = load_project(Path(path))
        except (OSError, ProjectFileError) as error:
            self._set_status(f"Could not open project: {error}")
            return False
        if dataset_root_override:
            relinked_root = Path(dataset_root_override).expanduser().resolve(strict=False)
            if not relinked_root.is_dir():
                self._set_status(f"Dataset folder does not exist: {relinked_root}")
                return False
            candidate = replace(candidate, dataset_root=relinked_root, dirty=True)
        if not candidate.dataset_root.is_dir():
            self._project_relink_path = str(candidate.project_path or path)
            self.projectRelinkRequired.emit(self._project_relink_path)
            self._set_status("Project dataset folder is missing; choose its new location.")
            return False
        self._project = candidate
        self._edit_history.clear()
        self._restore_project_selection = True
        self._project_relink_path = ""
        self.projectChanged.emit()
        self.editStateChanged.emit()
        self.set_search_query("")
        self.set_dataset_root(str(candidate.dataset_root))
        return True

    @Slot(result=bool)
    def save_project(self) -> bool:
        if self._project is None:
            self._set_status("Create or open a project before saving.")
            return False
        if self._project.project_path is None:
            self._set_status("Choose Save As to select a project file.")
            return False
        return self._save_project_to(self._project.project_path)

    @Slot(str, result=bool)
    def save_project_as(self, path: str) -> bool:
        if self._project is None:
            self._set_status("Create or open a project before saving.")
            return False
        destination = Path(path).expanduser()
        if destination.suffix.casefold() != ".rmsproj":
            destination = destination.with_suffix(".rmsproj")
        return self._save_project_to(destination)

    @Slot(str, result=bool)
    def export_clip(self, path: str) -> bool:
        if (
            self._source_motion is None
            or self._active_edit_state is None
            or not self._active_motion
        ):
            self._set_status("Load a motion segment before exporting.")
            return False
        source_path = Path(str(self._active_motion["path"]))
        try:
            count = export_bvh_clip(
                source_path,
                self._active_edit_state.active_segment.source_ranges,
                Path(path).expanduser(),
            )
        except (OSError, ValueError) as error:
            self._set_status(f"Could not export clip: {error}")
            return False
        self._set_status(f"Exported {count} frames to {Path(path).name}.")
        return True

    @Slot(str)
    def set_dataset_root(self, path: str) -> None:
        root_path = Path(path).expanduser().resolve(strict=False)
        if self._project is not None and root_path != self._project.dataset_root:
            self._set_status("Use New Project to work with a different dataset.")
            return
        root = str(root_path)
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
        self._set_active_project_target(info)
        self._load_revision += 1
        self._set_status(f"Loading {info.name}…")
        revision = self._load_revision
        self._task_paths[revision] = info.path
        self._pending_futures[("load", revision)] = self._executor.submit(parse_bvh, info.path)
        self._task_timer.start()

    @Slot(int, int, result=bool)
    def set_edit_selection(self, in_frame: int, out_frame: int) -> bool:
        state = self._active_edit_state
        if state is None:
            return False
        active_count = state.active_segment.frame_count
        in_boundary = min(active_count, max(0, int(in_frame)))
        out_boundary = min(active_count, max(0, int(out_frame)))
        if in_boundary >= out_boundary:
            self._set_status("Selection must include at least one frame.")
            return False
        updated = state.with_selection(in_boundary, out_boundary)
        if updated != state:
            self._active_edit_state = updated
            self._active_edit_is_stale = False
            self._persist_active_edit_state(dirty=True)
            self.editStateChanged.emit()
        return True

    @Slot(result=bool)
    def set_in_point(self) -> bool:
        state = self._active_edit_state
        if state is None:
            return False
        in_boundary = min(state.active_segment.frame_count, self.currentFrame)
        out_boundary = state.out_frame
        if out_boundary is not None and in_boundary >= out_boundary:
            out_boundary = None
        self._active_edit_state = state.with_selection(in_boundary, out_boundary)
        self._active_edit_is_stale = False
        self._persist_active_edit_state(dirty=True)
        self.editStateChanged.emit()
        return True

    @Slot(result=bool)
    def set_out_point(self) -> bool:
        state = self._active_edit_state
        if state is None:
            return False
        out_boundary = min(state.active_segment.frame_count, self.currentFrame + 1)
        in_boundary = state.in_frame
        if in_boundary is not None and in_boundary >= out_boundary:
            in_boundary = None
        self._active_edit_state = state.with_selection(in_boundary, out_boundary)
        self._active_edit_is_stale = False
        self._persist_active_edit_state(dirty=True)
        self.editStateChanged.emit()
        return True

    @Slot()
    def trim_left(self) -> None:
        self._execute_edit(trim_left, "Trimmed left")

    @Slot()
    def trim_right(self) -> None:
        self._execute_edit(trim_right, "Trimmed right")

    @Slot()
    def trim_to_selection(self) -> None:
        self._execute_edit(trim_to_selection, "Trimmed to selection")

    @Slot()
    def delete_selection(self) -> None:
        self._execute_edit(delete_selection, "Deleted selected frames")

    @Slot()
    def delete_active_segment(self) -> None:
        state = self._active_edit_state
        if state is None:
            return
        try:
            updated = delete_segment(state, state.active_segment_id)
        except ValueError as error:
            self._set_status(str(error))
            return
        self._record_edit(state, updated, "Deleted clip segment")

    @Slot()
    def split_at_playhead(self) -> None:
        state = self._active_edit_state
        if state is None:
            return
        try:
            updated = split_at_playhead(state, self.currentFrame)
        except ValueError as error:
            self._set_status(str(error))
            return
        self._record_edit(state, updated, "Split clip")

    @Slot(str, result=bool)
    def select_segment(self, segment_id: str) -> bool:
        state = self._active_edit_state
        if state is None or not any(segment.segment_id == segment_id for segment in state.segments):
            return False
        if state.active_segment_id == segment_id:
            return True
        updated = replace(
            state,
            active_segment_id=segment_id,
            in_frame=None,
            out_frame=None,
        )
        self._active_edit_state = updated
        self._persist_active_edit_state(dirty=True)
        self._install_active_segment()
        self.editStateChanged.emit()
        return True

    @Slot(result=bool)
    def undo_edit(self) -> bool:
        previous = self._history().undo()
        if previous is None:
            return False
        self._active_edit_state = previous
        self._persist_active_edit_state(dirty=True)
        self._install_active_segment()
        self.editStateChanged.emit()
        return True

    @Slot(result=bool)
    def redo_edit(self) -> bool:
        following = self._history().redo()
        if following is None:
            return False
        self._active_edit_state = following
        self._persist_active_edit_state(dirty=True)
        self._install_active_segment()
        self.editStateChanged.emit()
        return True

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
        incompatible = self._incompatible_project_motions()
        if incompatible:
            self._set_status(
                f"Indexed {len(self._all_motions)} motions; {len(incompatible)} project edits need attention."
            )
        else:
            self._set_status(f"Indexed {len(self._all_motions)} motions.")
        self.datasetScanned.emit()
        if self._restore_project_selection:
            self._restore_project_selection = False
            if self._project is not None and self._project.active_motion:
                target = next(
                    (
                        index
                        for index, motion in enumerate(self._visible_motions)
                        if motion.relative_path.as_posix() == self._project.active_motion
                    ),
                    -1,
                )
                if target >= 0:
                    self.load_motion(target)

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
        self._source_motion = motion  # type: ignore[assignment]
        assert isinstance(self._source_motion, SkeletonMotion)
        assert isinstance(self._skeleton, SkeletonDefinition)
        matching = next((item for item in self._all_motions if str(item.path) == path), None)
        self._active_motion = self._motion_map(matching) if matching else {"path": path}
        self._active_motion_key = (
            matching.relative_path.as_posix() if matching is not None else Path(path).name
        )
        state = self._project.motions.get(self._active_motion_key) if self._project else None
        stale_edit = state is not None and (
            state.source_frame_count != self._source_motion.frame_count
            or not math.isclose(state.fps, self._source_motion.fps, rel_tol=1e-8, abs_tol=1e-8)
        )
        if state is None or stale_edit:
            state = self._default_edit_state(self._source_motion)
        elif (
            self._project is not None
            and self._project.active_motion == self._active_motion_key
            and self._project.active_segment
            and any(
                segment.segment_id == self._project.active_segment for segment in state.segments
            )
        ):
            state = replace(state, active_segment_id=self._project.active_segment)
        self._active_edit_state = state
        self._active_edit_is_stale = stale_edit
        if stale_edit:
            self._edit_history.pop(self._active_motion_key, None)
        self._install_active_segment()
        self.activeMotionChanged.emit()
        self.skeletonFrameChanged.emit()
        if stale_edit:
            self._set_status(
                f"Loaded {self._active_motion.get('name', Path(path).stem)} without stale project edits; source timing changed."
            )
        else:
            self._set_status(f"Loaded {self._active_motion.get('name', Path(path).stem)}.")
        self.editStateChanged.emit()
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
        self._source_motion = None
        self._active_edit_state = None
        self._active_edit_is_stale = False
        self._active_motion_key = ""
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

    def _execute_edit(
        self, operation: Callable[[MotionEditState], MotionEditState], status: str
    ) -> None:
        if self._project is None:
            self._set_status("Create or open a project before editing.")
            return
        state = self._active_edit_state
        if state is None:
            self._set_status("Load a motion before editing.")
            return
        try:
            updated = operation(state)
        except ValueError as error:
            self._set_status(str(error))
            return
        self._record_edit(state, updated, status)

    def _record_edit(self, before: MotionEditState, after: MotionEditState, status: str) -> None:
        if before == after:
            return
        self._history().execute(before, after)
        self._active_edit_state = after
        self._active_edit_is_stale = False
        self._persist_active_edit_state(dirty=True)
        self._install_active_segment()
        self.editStateChanged.emit()
        self._set_status(status)

    def _install_active_segment(self) -> None:
        if self._source_motion is None or self._skeleton is None or self._active_edit_state is None:
            return
        segment = self._active_edit_state.active_segment
        source_indices = np.fromiter(
            (
                source_frame
                for source_range in segment.source_ranges
                for source_frame in range(source_range.start_frame, source_range.end_frame)
            ),
            dtype=np.intp,
            count=segment.frame_count,
        )
        source = self._source_motion
        self._motion = SkeletonMotion(
            fps=source.fps,
            local_positions=source.local_positions[source_indices],
            local_rotations=source.local_rotations[source_indices],
            global_positions=source.global_positions[source_indices],
            global_rotations=source.global_rotations[source_indices],
        )
        self._timer.stop()
        self._clock = PlaybackClock(self._motion.fps, self._motion.frame_count)
        self._viewport.set_motion(self._skeleton, self._motion)
        self._timeline_view.set_clip(self._motion.duration, self._motion.fps)
        self._emit_playback()

    def _persist_active_edit_state(self, *, dirty: bool) -> None:
        if self._project is None or self._active_edit_state is None or not self._active_motion_key:
            self.editStateChanged.emit()
            return
        motions = dict(self._project.motions)
        if not self._active_edit_is_stale:
            if self._is_default_edit_state(self._active_edit_state):
                motions.pop(self._active_motion_key, None)
            else:
                motions[self._active_motion_key] = self._active_edit_state
        self._project = replace(
            self._project,
            motions=motions,
            active_motion=self._active_motion_key,
            active_segment=(
                self._project.active_segment
                if self._active_edit_is_stale
                and self._project.active_motion == self._active_motion_key
                else self._active_edit_state.active_segment_id
            ),
            dirty=self._project.dirty or dirty,
        )
        self.projectChanged.emit()

    def _set_active_project_target(self, info: MotionInfo) -> None:
        key = info.relative_path.as_posix()
        self._active_motion_key = key
        if self._project is None:
            return
        state = self._project.motions.get(key)
        segment_id = state.active_segment_id if state is not None else "clip-1"
        if self._project.active_motion != key or self._project.active_segment != segment_id:
            self._project = replace(
                self._project,
                active_motion=key,
                active_segment=segment_id,
                dirty=True,
            )
            self.projectChanged.emit()

    def _save_project_to(self, path: Path) -> bool:
        if self._project is None:
            return False
        self._persist_active_edit_state(dirty=self._project.dirty)
        try:
            self._project = save_project(self._project, path)
        except (OSError, ValueError) as error:
            self._set_status(f"Could not save project: {error}")
            return False
        self.projectChanged.emit()
        self._set_status(f"Saved project {self._project.project_path.name}.")
        return True

    def _project_name(self) -> str:
        if self._project is None or self._project.project_path is None:
            return "Untitled Project" if self._project is not None else "No Project"
        return self._project.project_path.stem

    def _history(self) -> EditCommandStack[MotionEditState]:
        return self._edit_history.setdefault(self._active_motion_key, EditCommandStack())

    def _segment_maps(self) -> list[dict[str, object]]:
        if self._active_edit_state is None:
            return []
        return [
            {
                "id": segment.segment_id,
                "name": f"Clip {index + 1}",
                "frameCount": segment.frame_count,
                "selected": segment.segment_id == self._active_edit_state.active_segment_id,
            }
            for index, segment in enumerate(self._active_edit_state.segments)
        ]

    @staticmethod
    def _default_edit_state(motion: SkeletonMotion) -> MotionEditState:
        return MotionEditState(
            source_frame_count=motion.frame_count,
            fps=motion.fps,
            segments=(ClipSegment("clip-1", (FrameRange(0, motion.frame_count),)),),
            active_segment_id="clip-1",
        )

    @staticmethod
    def _is_default_edit_state(state: MotionEditState) -> bool:
        return (
            len(state.segments) == 1
            and state.active_segment_id == "clip-1"
            and state.active_segment.source_ranges == (FrameRange(0, state.source_frame_count),)
            and state.in_frame is None
            and state.out_frame is None
        )

    def _incompatible_project_motions(self) -> list[str]:
        if self._project is None:
            return []
        indexed = {motion.relative_path.as_posix(): motion for motion in self._all_motions}
        incompatible: list[str] = []
        for key, state in self._project.motions.items():
            info = indexed.get(key)
            if (
                info is None
                or info.frame_count != state.source_frame_count
                or not math.isclose(info.fps, state.fps, rel_tol=1e-8, abs_tol=1e-8)
            ):
                incompatible.append(key)
        return incompatible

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
