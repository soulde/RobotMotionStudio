"""Qt orchestration for asynchronous, optional SOMA retarget requests."""

from __future__ import annotations

import copy
from collections.abc import Callable, Sequence
from importlib.util import find_spec

from PySide6.QtCore import Property, QObject, QTimer, Signal, Slot

from robot_motion_studio.core.editing import MotionEditState
from robot_motion_studio.core.retarget import RetargetFailure, RetargetRequest, RetargetResult
from robot_motion_studio.core.timeline_sequence import TimelineSequence
from robot_motion_studio.retarget.sequence import location_for_playhead, source_frames_for_clip
from robot_motion_studio.retarget.worker import RetargetWorker, WorkerMessage


def _retarget_extra_available() -> bool:
    try:
        return find_spec("soma_retargeter") is not None
    except (ImportError, ValueError):
        return False


class RetargetService(QObject):
    """Submit retarget work to one spawned worker without blocking Qt."""

    stateChanged = Signal()
    resultChanged = Signal()
    errorChanged = Signal()

    def __init__(
        self,
        parent: QObject | None = None,
        *,
        worker_factory: Callable[[], object] = RetargetWorker,
        dependency_available: Callable[[], bool] = _retarget_extra_available,
        target_names: Sequence[str] = (),
    ) -> None:
        super().__init__(parent)
        self._worker_factory = worker_factory
        self._dependency_available = dependency_available
        self._available = bool(dependency_available())
        self._target_names = tuple(target_names)
        self._target = self._target_names[0] if self._target_names else "unitree_g1"
        self._config: dict[str, object] = {}
        self._config_revision = 0
        self._next_request_id = 1
        self._active_request_id: int | None = None
        self._active_operation = ""
        self._worker: object | None = None
        self._worker_started = False
        self._busy = False
        self._status = "idle" if self._available else "unavailable"
        self._error = (
            "SOMA retargeting is not installed; run `uv sync --extra retarget`."
            if not self._available
            else ""
        )
        self._current_result: RetargetResult | None = None
        self._motion_path = ""
        self._edit_state: MotionEditState | None = None
        self._sequence: TimelineSequence | None = None
        self._global_frame = 0
        self._context_key: tuple[str, MotionEditState | None] = ("", None)
        self._timer = QTimer(self)
        self._timer.setInterval(30)
        self._timer.timeout.connect(self._poll_worker)

    available = Property(bool, lambda self: self._available, notify=stateChanged)
    busy = Property(bool, lambda self: self._busy, notify=stateChanged)
    status = Property(str, lambda self: self._status, notify=stateChanged)
    error = Property(str, lambda self: self._error, notify=errorChanged)
    currentResult = Property(object, lambda self: self._current_result, notify=resultChanged)
    target = Property(str, lambda self: self._target, notify=stateChanged)
    targetNames = Property(
        "QVariantList", lambda self: list(self._target_names), notify=stateChanged
    )
    config = Property("QVariantMap", lambda self: copy.deepcopy(self._config), notify=stateChanged)
    configRevision = Property(int, lambda self: self._config_revision, notify=stateChanged)
    active_request_id = Property(object, lambda self: self._active_request_id, notify=stateChanged)

    def set_context(
        self,
        motion_path: str,
        edit_state: MotionEditState | None,
        sequence: TimelineSequence | None,
        global_frame: int,
    ) -> None:
        """Refresh active timeline context and invalidate work tied to older edits."""
        context_key = (motion_path, edit_state)
        identity_changed = context_key != self._context_key
        playhead_changed = global_frame != self._global_frame
        self._motion_path = motion_path
        self._edit_state = edit_state
        self._sequence = sequence
        self._global_frame = global_frame
        self._context_key = context_key
        if identity_changed:
            self._invalidate_active()
            if self._current_result is not None:
                self._current_result = None
                self.resultChanged.emit()
            if self._error:
                self._error = ""
                self.errorChanged.emit()
        elif playhead_changed and self._active_operation == "fit_frame":
            self._invalidate_active()

    @Slot()
    def fit_current_frame(self) -> None:
        """Fit the single source pose at the current global timeline frame."""
        if self._sequence is None or self._edit_state is None:
            self._fail_without_request("Load a motion before fitting the current frame.")
            return
        try:
            location = location_for_playhead(self._sequence, self._global_frame)
        except (TypeError, ValueError) as error:
            self._fail_without_request(str(error))
            return
        request = self._new_request(
            operation="fit_frame",
            clip_id=location.clip_id,
            source_frames=(location.source_frame,),
            timeline_frames=(location.sequence_frame,),
        )
        self._submit(request)

    @Slot()
    def retarget_selected_clip(self) -> None:
        """Retarget the selected Clip's ordered source frames."""
        if self._edit_state is None or self._sequence is None:
            self._fail_without_request("Load a motion before retargeting a Clip.")
            return
        clip_id = self._edit_state.selected_clip_id
        try:
            source_frames = source_frames_for_clip(self._edit_state, clip_id)
            timeline_start = self._sequence.clip_start(clip_id)
        except (TypeError, ValueError) as error:
            self._fail_without_request(str(error))
            return
        request = self._new_request(
            operation="retarget_clip",
            clip_id=clip_id,
            source_frames=source_frames,
            timeline_frames=tuple(range(timeline_start, timeline_start + len(source_frames))),
        )
        self._submit(request)

    @Slot(str)
    def set_target(self, name: str) -> None:
        """Change target and advance the revision so earlier results go stale."""
        target = name.strip()
        if not target:
            self._fail_without_request("Choose a robot target.")
            return
        if self._target_names and target not in self._target_names:
            self._fail_without_request(f"Unknown robot target: {target}")
            return
        if target == self._target:
            return
        self._target = target
        self._configuration_changed()

    @Slot(str, "QVariant")
    def set_config_value(self, path: str, value: object) -> None:
        """Set a supported dotted config key without mutating fork-owned data."""
        keys = tuple(part.strip() for part in path.split("."))
        if not path.strip() or any(not key for key in keys):
            self._fail_without_request("Configuration key path must not be empty.")
            return
        updated = copy.deepcopy(self._config)
        branch = updated
        for key in keys[:-1]:
            child = branch.get(key)
            if child is None:
                child = {}
                branch[key] = child
            if not isinstance(child, dict):
                self._fail_without_request(f"Configuration path is not a section: {key}")
                return
            branch = child
        if branch.get(keys[-1]) == value:
            return
        branch[keys[-1]] = value
        self._config = updated
        self._configuration_changed()

    @Slot()
    def shutdown(self) -> None:
        """Stop the Qt poller and ask the worker to exit within its bounded timeout."""
        self._timer.stop()
        if self._worker is not None:
            try:
                self._worker.stop(timeout_seconds=2.0)
            except Exception as error:  # noqa: BLE001 - shutdown must report and finish.
                self._error = str(error) or "Could not stop the retarget worker."
                self.errorChanged.emit()
            self._worker = None
        self._worker_started = False
        self._active_request_id = None
        self._active_operation = ""
        self._busy = False
        self._set_status("idle" if self._available else "unavailable")

    def _new_request(
        self,
        *,
        operation: str,
        clip_id: str,
        source_frames: tuple[int, ...],
        timeline_frames: tuple[int, ...],
    ) -> RetargetRequest:
        if self._edit_state is None:
            raise RuntimeError("motion context is unavailable")
        request_id = self._next_request_id
        self._next_request_id += 1
        return RetargetRequest(
            request_id=request_id,
            config_revision=self._config_revision,
            motion_path=self._motion_path,
            clip_id=clip_id,
            source_frame_indices=source_frames,
            timeline_frame_indices=timeline_frames,
            sample_rate=self._edit_state.fps,
            target=self._target,
            config=copy.deepcopy(self._config),
            operation=operation,  # type: ignore[arg-type]
        )

    def _submit(self, request: RetargetRequest) -> None:
        if not self._available:
            self._error = "SOMA retargeting is not installed; run `uv sync --extra retarget`."
            self._set_status("unavailable")
            self.errorChanged.emit()
            return
        try:
            if self._worker is None:
                self._worker = self._worker_factory()
                self._worker_started = False
            if not self._worker_started:
                self._worker.start()
                self._worker_started = True
            self._worker.submit(request)
        except Exception as error:  # noqa: BLE001 - worker startup/IPC errors are user-facing.
            self._active_request_id = None
            self._active_operation = ""
            self._busy = False
            self._error = str(error).splitlines()[0] or "Could not start retarget worker."
            self._set_status("failed")
            self.errorChanged.emit()
            return
        self._active_request_id = request.request_id
        self._active_operation = request.operation
        self._busy = True
        self._error = ""
        self._set_status("running")
        self._timer.start()
        self.errorChanged.emit()

    def _poll_worker(self) -> None:
        if self._worker is None:
            self._timer.stop()
            return
        try:
            messages: list[WorkerMessage] = self._worker.poll()
        except Exception as error:  # noqa: BLE001 - IPC failures must clear the UI busy state.
            self._timer.stop()
            self._worker = None
            self._worker_started = False
            self._active_request_id = None
            self._active_operation = ""
            self._busy = False
            self._error = str(error).splitlines()[0] or "Retarget worker communication failed."
            self._set_status("failed")
            self.errorChanged.emit()
            return
        for message in messages:
            if message.request_id != self._active_request_id:
                continue
            if message.config_revision != self._config_revision:
                continue
            if isinstance(message, RetargetResult):
                if self._edit_state is None:
                    continue
                if message.motion_path != self._motion_path or message.clip_id not in {
                    clip.clip_id for clip in self._edit_state.clips
                }:
                    continue
            self._active_request_id = None
            self._active_operation = ""
            self._busy = False
            if isinstance(message, RetargetFailure):
                self._error = message.message
                self._set_status("failed")
                self.errorChanged.emit()
                if "exited unexpectedly" in message.message:
                    self._worker.stop(timeout_seconds=0.0)
                    self._worker = None
                    self._worker_started = False
            else:
                self._current_result = message
                self._error = ""
                self.resultChanged.emit()
                self.errorChanged.emit()
                self._set_status("succeeded")
        if not self._busy:
            self._timer.stop()

    def _invalidate_active(self) -> None:
        self._active_request_id = None
        self._active_operation = ""
        if self._busy:
            self._busy = False
            self._set_status("idle" if self._available else "unavailable")

    def _configuration_changed(self) -> None:
        self._config_revision += 1
        self._invalidate_active()
        self.stateChanged.emit()

    def _fail_without_request(self, message: str) -> None:
        self._error = message
        self._busy = False
        self._set_status("failed")
        self.errorChanged.emit()

    def _set_status(self, status: str) -> None:
        self._status = status
        self.stateChanged.emit()


__all__ = ["RetargetService"]
