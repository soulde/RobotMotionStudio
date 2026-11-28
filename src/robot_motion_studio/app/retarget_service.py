"""Qt orchestration for asynchronous, optional SOMA retarget requests."""

from __future__ import annotations

import copy
import json
import logging
import os
import tempfile
from collections.abc import Callable, Sequence
from importlib.util import find_spec
from pathlib import Path

from PySide6.QtCore import Property, QObject, QTimer, Signal, Slot

from robot_motion_studio.app.retarget_config_export import build_target_config_export
from robot_motion_studio.app.retarget_preferences import RetargetPreferences
from robot_motion_studio.core.editing import MotionEditState
from robot_motion_studio.core.retarget import (
    RetargetCatalog,
    RetargetFailure,
    RetargetRequest,
    RetargetResult,
)
from robot_motion_studio.core.timeline_sequence import TimelineSequence
from robot_motion_studio.retarget.sequence import location_for_playhead, source_frames_for_clip
from robot_motion_studio.retarget.worker import RetargetWorker, WorkerMessage


def _retarget_extra_available() -> bool:
    try:
        return find_spec("soma_retargeter") is not None
    except (ImportError, ValueError):
        return False


logger = logging.getLogger(__name__)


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
        preferences: RetargetPreferences | None = None,
    ) -> None:
        super().__init__(parent)
        self._worker_factory = worker_factory
        self._dependency_available = dependency_available
        self._available = bool(dependency_available())
        self._target_names = tuple(target_names)
        self._robot_package_paths: tuple[str, ...] = ()
        self._preferences = preferences or RetargetPreferences()
        preferred_target = self._preferences.target_name
        self._target = (
            preferred_target
            if preferred_target
            and (not self._target_names or preferred_target in self._target_names)
            else self._target_names[0]
            if self._target_names
            else "unitree_g1"
        )
        self._config: dict[str, object] = {}
        self._target_defaults: dict[str, dict[str, object]] = {}
        self._catalog_loading = False
        self._live_fit = False
        self._workspace_active = False
        self._config_revision = 0
        self._next_request_id = 1
        self._active_request_id: int | None = None
        self._active_request: RetargetRequest | None = None
        self._inflight_request_id: int | None = None
        self._inflight_request: RetargetRequest | None = None
        self._pending_request: RetargetRequest | None = None
        self._pending_clip_request: RetargetRequest | None = None
        self._request_after_catalog: RetargetRequest | None = None
        self._active_operation = ""
        self._worker: object | None = None
        self._worker_started = False
        self._worker_packages_loaded = False
        self._busy = False
        self._status = "idle" if self._available else "unavailable"
        self._error = (
            "SOMA retargeting is not installed; run `uv sync --extra retarget`."
            if not self._available
            else ""
        )
        self._current_result: RetargetResult | None = None
        self._current_result_operation = ""
        self._motion_path = ""
        self._edit_state: MotionEditState | None = None
        self._sequence: TimelineSequence | None = None
        self._global_frame = 0
        self._context_key: tuple[str, MotionEditState | None] = ("", None)
        self._timer = QTimer(self)
        self._timer.setInterval(30)
        self._timer.timeout.connect(self._poll_worker)
        self._live_timer = QTimer(self)
        self._live_timer.setSingleShot(True)
        self._live_timer.setInterval(75)
        self._scheduled_operation = "fit_frame"
        self._live_timer.timeout.connect(self._run_scheduled_operation)

    available = Property(bool, lambda self: self._available, notify=stateChanged)
    busy = Property(bool, lambda self: self._busy, notify=stateChanged)
    status = Property(str, lambda self: self._status, notify=stateChanged)
    error = Property(str, lambda self: self._error, notify=errorChanged)
    currentResult = Property(object, lambda self: self._current_result, notify=resultChanged)
    previewStale = Property(bool, lambda self: self._preview_is_stale(), notify=stateChanged)
    previewFrame = Property(
        int,
        lambda self: (
            self._current_result.timeline_frame_indices[0]
            if self._current_result is not None
            else -1
        ),
        notify=resultChanged,
    )
    target = Property(str, lambda self: self._target, notify=stateChanged)
    targetNames = Property(
        "QVariantList", lambda self: list(self._target_names), notify=stateChanged
    )
    config = Property("QVariantMap", lambda self: copy.deepcopy(self._config), notify=stateChanged)
    configRevision = Property(int, lambda self: self._config_revision, notify=stateChanged)
    liveFit = Property(bool, lambda self: self._live_fit, notify=stateChanged)
    catalogLoading = Property(bool, lambda self: self._catalog_loading, notify=stateChanged)
    activeOperation = Property(str, lambda self: self._active_operation, notify=stateChanged)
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
        elif playhead_changed and self._active_operation in ("preview", "fit_frame"):
            if not self._active_request_covers_playhead():
                self._invalidate_active()
        needs_preview = identity_changed or (
            playhead_changed
            and not self._result_covers_playhead(self._current_result)
            and not self._active_request_covers_playhead()
        )
        if needs_preview and self._workspace_active:
            self.schedule_current_preview()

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
    def load_current_preview(self) -> None:
        """Load scaled source FK and default robot FK without running IK."""
        if self._sequence is None or self._edit_state is None:
            self._fail_without_request("Load a motion before previewing the current frame.")
            return
        try:
            location = location_for_playhead(self._sequence, self._global_frame)
        except (TypeError, ValueError) as error:
            self._fail_without_request(str(error))
            return
        source_frames = source_frames_for_clip(self._edit_state, location.clip_id)
        timeline_start = self._sequence.clip_start(location.clip_id)
        request = self._new_request(
            operation="preview",
            clip_id=location.clip_id,
            source_frames=source_frames,
            timeline_frames=tuple(range(timeline_start, timeline_start + len(source_frames))),
        )
        self._submit(request)

    @Slot(bool)
    def set_workspace_active(self, active: bool) -> None:
        """Load a lightweight skeleton preview while the Retarget workspace is active."""
        active = bool(active)
        if active == self._workspace_active:
            return
        self._workspace_active = active
        self._live_timer.stop()
        if active:
            self.schedule_current_preview()
        else:
            if (
                self._request_after_catalog is not None
                and self._request_after_catalog.operation in ("preview", "fit_frame")
            ):
                self._request_after_catalog = None
            self._invalidate_active()
        self.stateChanged.emit()

    @Slot()
    def schedule_current_frame_fit(self) -> None:
        """Debounce a current-frame fit while automatic fitting is enabled."""
        if not self._auto_fit_enabled() or self._sequence is None or self._edit_state is None:
            return
        if not self._available:
            return
        if not self._target_names and not self._catalog_loading:
            self.refresh_targets()
            return
        if self._sequence is not None and self._edit_state is not None:
            self._scheduled_operation = "fit_frame"
            self._live_timer.start()

    @Slot()
    def schedule_current_preview(self) -> None:
        """Debounce the lightweight skeleton-only preview while the workspace is active."""
        if not self._workspace_active or self._sequence is None or self._edit_state is None:
            return
        if not self._available:
            return
        if not self._target_names and not self._catalog_loading:
            self.refresh_targets()
            return
        self._scheduled_operation = "preview"
        self._live_timer.start()

    def _run_scheduled_operation(self) -> None:
        if self._scheduled_operation == "preview":
            self.load_current_preview()
        else:
            self.fit_current_frame()

    def _auto_fit_enabled(self) -> bool:
        return self._workspace_active or self._live_fit

    @Slot(str, result=bool)
    def export_config(self, path: str) -> bool:
        """Atomically export the selected target's effective fork config as JSON."""
        temporary_path = ""
        try:
            destination = os.path.abspath(os.path.expanduser(path.strip()))
            if not path.strip():
                raise ValueError("Choose a destination file for the config export.")
            payload = build_target_config_export(self._target, self._config)
            destination_directory = os.path.dirname(destination)
            with tempfile.NamedTemporaryFile(
                "w",
                encoding="utf-8",
                dir=destination_directory,
                prefix=".rms-retarget-",
                delete=False,
            ) as temporary_file:
                temporary_path = temporary_file.name
                json.dump(payload, temporary_file, indent=2, ensure_ascii=False, allow_nan=False)
                temporary_file.write("\n")
            os.replace(temporary_path, destination)
        except (OSError, TypeError, ValueError) as error:
            if temporary_path:
                try:
                    os.unlink(temporary_path)
                except OSError:
                    pass
            self._error = str(error).splitlines()[0] or "Could not export target config."
            self._set_status("failed")
            self.errorChanged.emit()
            return False
        self._error = ""
        self.errorChanged.emit()
        return True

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
        self._preferences.set_target_name(target)
        defaults = self._target_defaults.get(target)
        if defaults is not None:
            self._config = self._preferences.effective_config(target, defaults)
        self._configuration_changed(fit=False)

    @Slot()
    def refresh_targets(self) -> None:
        """Load fork-owned targets and defaults through the isolated worker."""
        if not self._available or self._catalog_loading:
            return
        try:
            if self._worker is None:
                self._worker = self._worker_factory()
                self._worker_started = False
                self._worker_packages_loaded = False
            if not self._worker_started:
                self._worker.start()
                self._worker_started = True
            if self._robot_package_paths:
                self._worker_packages_loaded = False
            self._worker.load_catalog(self._robot_package_paths)
        except Exception as error:  # noqa: BLE001 - catalog failures are user-visible.
            self._error = str(error).splitlines()[0] or "Could not load robot targets."
            self._request_after_catalog = None
            self._busy = False
            self._set_status("failed")
            self.errorChanged.emit()
            return
        self._catalog_loading = True
        self._set_status("loading_targets")
        self._timer.start()

    def set_robot_packages(self, package_paths: Sequence[str | Path]) -> None:
        """Replace project-scoped robot packages and reload them in a fresh worker."""
        normalized = tuple(
            dict.fromkeys(
                str(Path(path).expanduser().resolve(strict=False)) for path in package_paths
            )
        )
        if normalized == self._robot_package_paths:
            return
        self._robot_package_paths = normalized
        self.shutdown()
        self._target_names = ()
        self._target_defaults = {}
        self._config = {}
        if self._current_result is not None:
            self._current_result = None
            self.resultChanged.emit()
        self._error = ""
        self.errorChanged.emit()
        self.stateChanged.emit()
        self.refresh_targets()

    @Slot(bool)
    def set_live_fit(self, enabled: bool) -> None:
        self._live_fit = bool(enabled)
        self._live_timer.stop()
        if self._live_fit and self._sequence is not None and self._edit_state is not None:
            self._scheduled_operation = "fit_frame"
            self._live_timer.start()
        self.stateChanged.emit()

    @Slot(str, "QVariant")
    def set_config_value(self, path: str, value: object) -> None:
        """Set a supported dotted config key without mutating fork-owned data."""
        to_variant = getattr(value, "toVariant", None)
        if callable(to_variant):
            value = to_variant()
        normalized = path.strip()
        if "." not in normalized:
            normalized = f"retargeter.{normalized}"
        keys = tuple(part.strip() for part in normalized.split("."))
        if not path.strip() or any(not key for key in keys):
            self._fail_without_request("Configuration key path must not be empty.")
            return
        if self._target in self._target_defaults:
            dotted = ".".join(keys)
            defaults = self._target_defaults[self._target]
            if not self._preferences.set_override(self._target, dotted, value, defaults):
                self._fail_without_request(f"Unsupported or invalid retarget setting: {dotted}")
                return
            updated = self._preferences.effective_config(self._target, defaults)
            if updated == self._config:
                return
            self._config = updated
            self._configuration_changed()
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
        self._live_timer.stop()
        if self._worker is not None:
            try:
                self._worker.stop(timeout_seconds=2.0)
            except Exception as error:  # noqa: BLE001 - shutdown must report and finish.
                self._error = str(error) or "Could not stop the retarget worker."
                self.errorChanged.emit()
            self._worker = None
        self._worker_started = False
        self._worker_packages_loaded = False
        self._catalog_loading = False
        self._active_request_id = None
        self._active_request = None
        self._inflight_request_id = None
        self._inflight_request = None
        self._pending_request = None
        self._pending_clip_request = None
        self._request_after_catalog = None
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
        if self._inflight_request_id is not None:
            if request.operation == "retarget_clip":
                self._pending_clip_request = request
            else:
                self._pending_request = request
            self._active_request = request
            self._active_request_id = request.request_id
            self._active_operation = request.operation
            self._busy = True
            self._error = ""
            self._set_status("running")
            self.errorChanged.emit()
            return
        self._dispatch(request)

    def _dispatch(self, request: RetargetRequest) -> None:
        try:
            if self._worker is None:
                self._worker = self._worker_factory()
                self._worker_started = False
                self._worker_packages_loaded = False
            if not self._worker_started:
                self._worker.start()
                self._worker_started = True
            if self._robot_package_paths and not self._worker_packages_loaded:
                current_retry = self._request_after_catalog
                if (
                    current_retry is None
                    or request.operation == "retarget_clip"
                    or current_retry.operation != "retarget_clip"
                ):
                    self._request_after_catalog = request
                if not self._catalog_loading:
                    self._worker.load_catalog(self._robot_package_paths)
                    self._catalog_loading = True
                self._busy = False
                self._set_status("loading_targets")
                self._timer.start()
                self.errorChanged.emit()
                return
            self._worker.submit(request)
        except Exception as error:  # noqa: BLE001 - worker startup/IPC errors are user-facing.
            worker = self._worker
            if worker is not None:
                try:
                    worker.stop(timeout_seconds=0.0)
                except Exception:
                    logger.exception("Could not stop failed retarget worker")
            self._worker = None
            self._worker_started = False
            self._worker_packages_loaded = False
            self._catalog_loading = False
            self._request_after_catalog = None
            self._active_request_id = None
            self._active_request = None
            self._inflight_request_id = None
            self._inflight_request = None
            self._active_operation = ""
            self._busy = False
            self._error = str(error).splitlines()[0] or "Could not start retarget worker."
            self._set_status("failed")
            self.errorChanged.emit()
            return
        self._active_request_id = request.request_id
        self._active_request = request
        self._active_operation = request.operation
        self._inflight_request_id = request.request_id
        self._inflight_request = request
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
            self._worker_packages_loaded = False
            self._catalog_loading = False
            self._active_request_id = None
            self._active_request = None
            self._inflight_request_id = None
            self._inflight_request = None
            self._pending_request = None
            self._pending_clip_request = None
            self._request_after_catalog = None
            self._active_operation = ""
            self._busy = False
            self._error = str(error).splitlines()[0] or "Retarget worker communication failed."
            self._set_status("failed")
            self.errorChanged.emit()
            return
        for message in messages:
            if isinstance(message, RetargetCatalog):
                self._catalog_loading = False
                if not message.targets:
                    self._worker_packages_loaded = False
                    self._error = message.error or "No configured SOMA robot targets were found."
                    self._request_after_catalog = None
                    self._busy = False
                    self._set_status("failed")
                    self.errorChanged.emit()
                    continue
                self._worker_packages_loaded = True
                self._target_defaults = {
                    target.name: {
                        "retargeter": copy.deepcopy(target.retargeter_config),
                        "scaler": copy.deepcopy(target.scaler_config),
                    }
                    for target in message.targets
                }
                self._target_names = tuple(target.name for target in message.targets)
                preferred = self._preferences.target_name
                self._target = (
                    preferred if preferred in self._target_names else self._target_names[0]
                )
                self._preferences.set_target_name(self._target)
                self._config = self._preferences.effective_config(
                    self._target, self._target_defaults[self._target]
                )
                self._configuration_changed(fit=False)
                self._error = message.error
                self.errorChanged.emit()
                self._set_status("idle")
                recovery_request = self._request_after_catalog
                self._request_after_catalog = None
                if recovery_request is not None:
                    self._live_timer.stop()
                    if recovery_request.operation == "retarget_clip":
                        if (
                            self._edit_state is not None
                            and self._edit_state.selected_clip_id == recovery_request.clip_id
                        ):
                            self.retarget_selected_clip()
                    elif recovery_request.operation == "preview":
                        self.load_current_preview()
                    else:
                        self.fit_current_frame()
                continue
            if message.request_id != self._inflight_request_id:
                continue
            inflight_request = self._inflight_request
            self._inflight_request_id = None
            self._inflight_request = None
            is_latest = (
                message.request_id == self._active_request_id
                and message.config_revision == self._config_revision
                and self._active_request is not None
                and self._active_request.target == self._target
            )
            is_current = is_latest
            if inflight_request is not None and inflight_request.operation == "retarget_clip":
                try:
                    current_clip_frames = (
                        source_frames_for_clip(self._edit_state, inflight_request.clip_id)
                        if self._edit_state is not None
                        else ()
                    )
                    current_clip_start = (
                        self._sequence.clip_start(inflight_request.clip_id)
                        if self._sequence is not None
                        else -1
                    )
                except (KeyError, TypeError, ValueError):
                    current_clip_frames = ()
                    current_clip_start = -1
                current_timeline_frames = (
                    tuple(
                        range(
                            current_clip_start,
                            current_clip_start + len(current_clip_frames),
                        )
                    )
                    if current_clip_start >= 0
                    else ()
                )
                is_current = (
                    message.config_revision == self._config_revision
                    and inflight_request.target == self._target
                    and self._edit_state is not None
                    and inflight_request.motion_path == self._motion_path
                    and inflight_request.clip_id == self._edit_state.selected_clip_id
                    and inflight_request.source_frame_indices == current_clip_frames
                    and inflight_request.timeline_frame_indices == current_timeline_frames
                    and (
                        not isinstance(message, RetargetResult)
                        or (
                            message.source_frame_indices == current_clip_frames
                            and message.timeline_frame_indices == current_timeline_frames
                        )
                    )
                )
            if is_current and isinstance(message, RetargetResult):
                if inflight_request is None:
                    is_current = False
                elif inflight_request.operation in ("preview", "fit_frame"):
                    try:
                        location = location_for_playhead(self._sequence, self._global_frame)
                    except (TypeError, ValueError):
                        is_current = False
                    else:
                        is_current = (
                            is_current
                            and self._edit_state is not None
                            and message.motion_path == self._motion_path
                            and message.clip_id == location.clip_id
                            and self._result_contains_location(message, location)
                        )
                else:
                    is_current = (
                        is_current
                        and message.motion_path == self._motion_path
                        and message.clip_id == inflight_request.clip_id
                    )
            if isinstance(message, RetargetFailure) and "exited unexpectedly" in message.message:
                worker = self._worker
                if worker is not None:
                    worker.stop(timeout_seconds=0.0)
                self._worker = None
                self._worker_started = False
                self._worker_packages_loaded = False
            if is_current:
                completed_operation = inflight_request.operation if inflight_request else ""
                if is_latest:
                    self._active_request_id = None
                    self._active_request = None
                    self._active_operation = ""
                    self._busy = False
                if isinstance(message, RetargetFailure):
                    self._error = message.message
                    self._set_status("failed")
                    self.errorChanged.emit()
                else:
                    self._current_result = message
                    self._current_result_operation = completed_operation
                    self._error = ""
                    self.resultChanged.emit()
                    self.errorChanged.emit()
                    self._set_status("succeeded")
            if self._pending_clip_request is not None:
                pending = self._pending_clip_request
                self._pending_clip_request = None
            else:
                pending = self._pending_request
                self._pending_request = None
            if pending is not None:
                self._active_request = pending
                self._active_request_id = pending.request_id
                self._active_operation = pending.operation
                self._dispatch(pending)
            elif is_current:
                self._active_request_id = None
                self._active_request = None
                self._active_operation = ""
                self._busy = False
            elif not is_current:
                self._active_request_id = None
                self._active_request = None
                self._active_operation = ""
                self._busy = False
                self._set_status("idle" if self._available else "unavailable")
        if not self._busy and not self._catalog_loading:
            self._timer.stop()

    def _invalidate_active(self) -> None:
        self._pending_request = None
        self._active_request_id = None
        self._active_request = None
        self._active_operation = ""
        self._busy = self._inflight_request_id is not None
        if self._busy:
            self._set_status("running")
        else:
            self._set_status("idle" if self._available else "unavailable")

    def _configuration_changed(self, *, fit: bool = True) -> None:
        self._config_revision += 1
        self._invalidate_active()
        self.stateChanged.emit()
        if fit:
            self.schedule_current_frame_fit()
        else:
            self.schedule_current_preview()

    def _fail_without_request(self, message: str) -> None:
        self._error = message
        self._busy = False
        self._set_status("failed")
        self.errorChanged.emit()

    def _set_status(self, status: str) -> None:
        self._status = status
        self.stateChanged.emit()

    def _preview_is_stale(self) -> bool:
        result = self._current_result
        if result is None:
            return False
        if (
            result.config_revision != self._config_revision
            or result.motion_path != self._motion_path
            or self._edit_state is None
        ):
            return True
        if self._current_result_operation not in ("preview", "fit_frame"):
            return False
        try:
            location = location_for_playhead(self._sequence, self._global_frame)
        except (TypeError, ValueError):
            return True
        return not self._result_contains_location(result, location)

    def _active_request_covers_playhead(self) -> bool:
        request = self._active_request
        if request is None or request.operation != "preview" or self._sequence is None:
            return False
        try:
            location = location_for_playhead(self._sequence, self._global_frame)
        except (TypeError, ValueError):
            return False
        return (
            request.motion_path == self._motion_path
            and request.clip_id == location.clip_id
            and any(
                source_frame == location.source_frame
                and timeline_frame == location.sequence_frame
                for source_frame, timeline_frame in zip(
                    request.source_frame_indices, request.timeline_frame_indices, strict=True
                )
            )
        )

    def _result_covers_playhead(self, result: RetargetResult | None) -> bool:
        if result is None or self._sequence is None:
            return False
        try:
            location = location_for_playhead(self._sequence, self._global_frame)
        except (TypeError, ValueError):
            return False
        return (
            result.config_revision == self._config_revision
            and result.motion_path == self._motion_path
            and result.clip_id == location.clip_id
            and self._result_contains_location(result, location)
        )

    @staticmethod
    def _result_contains_location(result: RetargetResult, location: object) -> bool:
        return any(
            source_frame == location.source_frame
            and timeline_frame == location.sequence_frame
            for source_frame, timeline_frame in zip(
                result.source_frame_indices, result.timeline_frame_indices, strict=True
            )
        )


__all__ = ["RetargetService"]
