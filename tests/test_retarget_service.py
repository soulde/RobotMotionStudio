from __future__ import annotations

import numpy as np
from PySide6.QtCore import QCoreApplication, QSettings
from PySide6.QtTest import QSignalSpy

from robot_motion_studio.app.retarget_preferences import RetargetPreferences
from robot_motion_studio.app.retarget_service import RetargetService
from robot_motion_studio.core.editing import Clip, MotionEditState, SourceFrameRange
from robot_motion_studio.core.retarget import (
    RetargetCatalog,
    RetargetFailure,
    RetargetRequest,
    RetargetResult,
    RetargetTargetConfig,
)
from robot_motion_studio.core.timeline_sequence import TimelineSequence

_APP = QCoreApplication.instance() or QCoreApplication([])


class FakeWorker:
    def __init__(self) -> None:
        self.started = False
        self.requests: list[RetargetRequest] = []
        self.messages: list[RetargetResult | RetargetFailure | RetargetCatalog] = []
        self.stopped = False
        self.catalog_requested = False
        self.catalog_package_paths: tuple[str, ...] = ()
        self.poll_error: Exception | None = None

    def start(self) -> None:
        self.started = True

    def submit(self, request: RetargetRequest) -> None:
        self.requests.append(request)

    def poll(self) -> list[RetargetResult | RetargetFailure | RetargetCatalog]:
        if self.poll_error is not None:
            raise self.poll_error
        messages, self.messages = self.messages, []
        return messages

    def load_catalog(self, package_paths: tuple[str, ...] = ()) -> None:
        self.catalog_requested = True
        self.catalog_package_paths = tuple(package_paths)

    def stop(self, timeout_seconds: float = 2.0) -> None:
        self.stopped = True


def _state(selected: str = "clip-a") -> MotionEditState:
    return MotionEditState(
        source_frame_count=12,
        fps=30.0,
        clips=(
            Clip("clip-a", (SourceFrameRange(1, 3), SourceFrameRange(8, 10))),
            Clip("clip-b", (SourceFrameRange(4, 7),)),
        ),
        selected_clip_id=selected,
    )


def _result(request: RetargetRequest) -> RetargetResult:
    return RetargetResult(
        request_id=request.request_id,
        config_revision=request.config_revision,
        motion_path=request.motion_path,
        clip_id=request.clip_id,
        source_frame_indices=request.source_frame_indices,
        timeline_frame_indices=request.timeline_frame_indices,
        joint_names=("root",),
        parent_indices=(-1,),
        joint_values=np.zeros((len(request.source_frame_indices), 1, 7)),
        joint_positions=np.zeros((len(request.source_frame_indices), 1, 3)),
        sample_rate=request.sample_rate,
    )


def _service(
    *, available: bool = True, worker: FakeWorker | None = None
) -> tuple[RetargetService, FakeWorker]:
    created_worker = worker or FakeWorker()
    settings = QSettings(
        QSettings.Format.IniFormat,
        QSettings.Scope.UserScope,
        "RobotMotionStudioTests",
        "RetargetService",
    )
    settings.clear()
    service = RetargetService(
        worker_factory=lambda: created_worker,
        dependency_available=lambda: available,
        target_names=("unitree_g1", "unitree_h1"),
        preferences=RetargetPreferences(settings),
    )
    service.set_context("/data/walk.bvh", _state(), TimelineSequence(_state().clips), 3)
    return service, created_worker


def test_absent_optional_dependency_disables_actions_without_starting_worker() -> None:
    service, worker = _service(available=False)

    service.fit_current_frame()

    assert not service.available
    assert not service.busy
    assert service.status == "unavailable"
    assert not worker.started
    assert "uv sync --extra retarget" in service.error


def test_retarget_clip_builds_ordered_source_and_global_timeline_indices() -> None:
    service, worker = _service()
    state = _state()
    service.set_context("/data/walk.bvh", state, TimelineSequence(state.clips), 0)

    service.retarget_selected_clip()

    request = worker.requests[0]
    assert worker.started
    assert request.operation == "retarget_clip"
    assert request.clip_id == "clip-a"
    assert request.source_frame_indices == (1, 2, 8, 9)
    assert request.timeline_frame_indices == (0, 1, 2, 3)
    assert request.target == "unitree_g1"


def test_fit_current_frame_uses_playhead_clip_and_global_frame() -> None:
    service, worker = _service()
    state = _state()
    sequence = TimelineSequence(state.clips)
    service.set_context("/data/walk.bvh", state, sequence, 4)

    service.fit_current_frame()

    request = worker.requests[0]
    assert request.operation == "fit_frame"
    assert request.clip_id == "clip-b"
    assert request.source_frame_indices == (4,)
    assert request.timeline_frame_indices == (4,)


def test_worker_success_emits_status_and_publishes_result() -> None:
    service, worker = _service()
    state_spy = QSignalSpy(service.stateChanged)
    result_spy = QSignalSpy(service.resultChanged)
    service.retarget_selected_clip()
    request = worker.requests[-1]

    worker.messages.append(_result(request))
    service._poll_worker()

    assert not service.busy
    assert service.status == "succeeded"
    assert service.currentResult.request_id == request.request_id
    assert state_spy.count() >= 1
    assert result_spy.count() == 1


def test_project_robot_package_paths_are_sent_to_catalog_worker(tmp_path) -> None:
    service, worker = _service()

    service.set_robot_packages((tmp_path / "soma-chocolate",))

    assert worker.started
    assert worker.catalog_requested
    assert worker.catalog_package_paths == (str((tmp_path / "soma-chocolate").resolve()),)


def test_catalog_keeps_builtin_targets_when_a_project_package_is_unavailable() -> None:
    service, worker = _service()
    service.refresh_targets()
    worker.messages.append(
        RetargetCatalog(
            (RetargetTargetConfig("unitree_g1", {"ik_iterations": 24}, {}),),
            "missing-robot: folder not found",
        )
    )

    service._poll_worker()

    assert service.targetNames == ["unitree_g1"]
    assert service.error == "missing-robot: folder not found"


def test_worker_failure_clears_busy_but_preserves_previous_valid_result() -> None:
    service, worker = _service()
    service.retarget_selected_clip()
    previous_request = worker.requests[-1]
    worker.messages.append(_result(previous_request))
    service._poll_worker()
    previous_result = service.currentResult

    service.fit_current_frame()
    failed_request = worker.requests[-1]
    error_spy = QSignalSpy(service.errorChanged)
    worker.messages.append(
        RetargetFailure(failed_request.request_id, failed_request.config_revision, "bad config")
    )
    service._poll_worker()

    assert not service.busy
    assert service.status == "failed"
    assert service.error == "bad config"
    assert service.currentResult is previous_result
    assert error_spy.count() == 1


def test_results_are_ignored_after_motion_clip_or_config_changes() -> None:
    service, worker = _service()
    service.retarget_selected_clip()
    motion_stale = worker.requests[-1]
    service.set_context("/data/run.bvh", _state(), TimelineSequence(_state().clips), 0)
    worker.messages.append(_result(motion_stale))
    service._poll_worker()
    assert service.currentResult is None

    service.retarget_selected_clip()
    clip_stale = worker.requests[-1]
    new_state = _state(selected="clip-b")
    service.set_context("/data/run.bvh", new_state, TimelineSequence(new_state.clips), 4)
    worker.messages.append(_result(clip_stale))
    service._poll_worker()
    assert service.currentResult is None

    service.retarget_selected_clip()
    target_stale = worker.requests[-1]
    service.set_target("unitree_h1")
    worker.messages.append(_result(target_stale))
    service._poll_worker()
    assert service.currentResult is None

    service.retarget_selected_clip()
    config_stale = worker.requests[-1]
    service.set_config_value("ik_iterations", 12)
    worker.messages.append(_result(config_stale))
    service._poll_worker()
    assert service.currentResult is None
    assert service.configRevision == config_stale.config_revision + 1


def test_stale_reply_does_not_clear_busy_state_for_the_newest_request() -> None:
    service, worker = _service()
    service.fit_current_frame()
    old_request = worker.requests[-1]
    service.set_config_value("ik_iterations", 14)
    service.fit_current_frame()
    assert len(worker.requests) == 1

    worker.messages.append(_result(old_request))
    service._poll_worker()

    assert service.busy
    assert service.currentResult is None
    assert len(worker.requests) == 2
    new_request = worker.requests[-1]
    assert service.active_request_id == new_request.request_id


def test_shutdown_stops_worker_and_clears_busy_state() -> None:
    service, worker = _service()
    service.retarget_selected_clip()

    service.shutdown()

    assert worker.stopped
    assert not service.busy


def test_catalog_populates_fork_targets_and_config_defaults() -> None:
    service, worker = _service()
    service.refresh_targets()
    assert worker.catalog_requested

    worker.messages.append(
        RetargetCatalog(
            (
                RetargetTargetConfig(
                    "unitree_g1",
                    {"ik_iterations": 24, "ik_match_table": {"Hips": {"t_body": "pelvis"}}},
                    {"human_scale_ratio": 1.0},
                ),
                RetargetTargetConfig(
                    "unitree_h1", {"ik_iterations": 20}, {"human_scale_ratio": 0.9}
                ),
            )
        )
    )
    service._poll_worker()

    assert service.targetNames == ["unitree_g1", "unitree_h1"]
    assert service.config["retargeter"]["ik_iterations"] == 24
    assert service.config["scaler"]["human_scale_ratio"] == 1.0


def test_worker_poll_error_clears_catalog_loading_state() -> None:
    service, worker = _service()
    service.refresh_targets()
    assert service.catalogLoading
    worker.poll_error = RuntimeError("queue disconnected")

    service._poll_worker()

    assert not service.catalogLoading
    assert service.status == "failed"


def test_clip_result_is_discarded_when_same_clip_ranges_change_in_flight() -> None:
    service, worker = _service()
    service.retarget_selected_clip()
    old_request = worker.requests[-1]
    edited_state = MotionEditState(
        source_frame_count=12,
        fps=30.0,
        clips=(
            Clip("clip-a", (SourceFrameRange(5, 7),)),
            Clip("clip-b", (SourceFrameRange(4, 7),)),
        ),
        selected_clip_id="clip-a",
    )
    service.set_context("/data/walk.bvh", edited_state, TimelineSequence(edited_state.clips), 0)

    worker.messages.append(_result(old_request))
    service._poll_worker()

    assert service.currentResult is None

    service.shutdown()


def test_live_fit_debounces_burst_of_config_changes() -> None:
    from PySide6.QtTest import QTest

    service, worker = _service()
    service.set_live_fit(True)
    service.set_config_value("retargeter.ik_iterations", 30)
    service.set_config_value("retargeter.joint_limit_weight", 12.0)
    service.set_config_value("scaler.human_scale_ratio", 0.95)

    QTest.qWait(130)

    assert len(worker.requests) == 1
    assert worker.requests[0].operation == "fit_frame"
    assert worker.requests[0].config["retargeter"]["ik_iterations"] == 30
    assert worker.requests[0].config["scaler"]["human_scale_ratio"] == 0.95


def test_retarget_workspace_loads_preview_and_frame_changes_do_not_fit() -> None:
    from PySide6.QtTest import QTest

    service, worker = _service()
    service.set_workspace_active(True)
    QTest.qWait(110)
    assert len(worker.requests) == 1
    assert worker.requests[0].operation == "preview"
    assert worker.requests[0].source_frame_indices == (1, 2, 8, 9)
    assert worker.requests[0].timeline_frame_indices == (0, 1, 2, 3)
    worker.messages.append(_result(worker.requests[-1]))
    service._poll_worker()

    state = _state()
    sequence = TimelineSequence(state.clips)
    service.set_context("/data/walk.bvh", state, sequence, 2)
    QTest.qWait(110)

    assert len(worker.requests) == 1
    assert not service.previewStale

    service.set_context("/data/walk.bvh", state, sequence, 4)
    QTest.qWait(110)
    assert len(worker.requests) == 2
    assert worker.requests[-1].operation == "preview"
    assert worker.requests[-1].source_frame_indices == (4, 5, 6)
    assert worker.requests[-1].timeline_frame_indices == (4, 5, 6)

    service.shutdown()


def test_parameter_change_fits_current_frame_after_preview() -> None:
    from PySide6.QtTest import QTest

    service, worker = _service()
    service.set_workspace_active(True)
    QTest.qWait(110)
    assert worker.requests[-1].operation == "preview"
    worker.messages.append(_result(worker.requests[-1]))
    service._poll_worker()

    service._target_defaults[service.target] = {
        "retargeter": {"ik_iterations": 24},
        "scaler": {"human_scale_ratio": 1.0},
    }
    service._config = service._preferences.effective_config(
        service.target, service._target_defaults[service.target]
    )
    service.set_config_value("retargeter.ik_iterations", 12)
    QTest.qWait(110)

    assert worker.requests[-1].operation == "fit_frame"
    assert worker.requests[-1].source_frame_indices == (9,)
    service.shutdown()


def test_current_frame_fits_do_not_replace_explicit_clip_requests() -> None:
    from PySide6.QtTest import QTest

    service, worker = _service()
    service.retarget_selected_clip()
    clip_request = worker.requests[-1]
    service.set_workspace_active(True)
    state = _state()
    service.set_context("/data/walk.bvh", state, TimelineSequence(state.clips), 5)
    QTest.qWait(110)
    assert len(worker.requests) == 1

    worker.messages.append(_result(clip_request))
    service._poll_worker()

    assert service.currentResult.request_id == clip_request.request_id
    assert len(worker.requests) == 2
    assert worker.requests[-1].operation == "preview"
    assert worker.requests[-1].source_frame_indices == (4, 5, 6)
    service.shutdown()


def test_unexpected_worker_exit_restarts_before_dispatching_latest_pending_fit() -> None:
    from PySide6.QtTest import QTest

    first_worker = FakeWorker()
    recovered_worker = FakeWorker()
    service, _ = _service(worker=first_worker)
    service.set_workspace_active(True)
    QTest.qWait(110)
    first_request = first_worker.requests[-1]
    service._worker_factory = lambda: recovered_worker
    state = _state()
    service.set_context("/data/walk.bvh", state, TimelineSequence(state.clips), 4)
    QTest.qWait(110)
    assert not recovered_worker.requests

    first_worker.messages.append(
        RetargetFailure(
            first_request.request_id,
            first_request.config_revision,
            "worker exited unexpectedly",
        )
    )
    service._poll_worker()

    assert first_worker.stopped
    assert recovered_worker.started
    assert recovered_worker.requests[-1].source_frame_indices == (4, 5, 6)
    service.shutdown()


def test_recovered_worker_loads_project_robot_packages_before_pending_fit(tmp_path) -> None:
    from PySide6.QtTest import QTest

    first_worker = FakeWorker()
    recovered_worker = FakeWorker()
    service, _ = _service(worker=first_worker)
    package_path = str((tmp_path / "soma-dr02").resolve())
    service.set_robot_packages((package_path,))
    first_worker.messages.append(
        RetargetCatalog((RetargetTargetConfig("unitree_g1", {"ik_iterations": 24}, {}),))
    )
    service._poll_worker()

    service.set_workspace_active(True)
    QTest.qWait(110)
    first_request = first_worker.requests[-1]
    service.set_context("/data/walk.bvh", _state(), TimelineSequence(_state().clips), 4)
    QTest.qWait(110)
    service._worker_factory = lambda: recovered_worker
    first_worker.messages.append(
        RetargetFailure(
            first_request.request_id,
            first_request.config_revision,
            "worker exited unexpectedly",
        )
    )
    service._poll_worker()

    assert recovered_worker.catalog_requested
    assert recovered_worker.catalog_package_paths == (package_path,)
    assert recovered_worker.requests == []

    recovered_worker.messages.append(
        RetargetCatalog((RetargetTargetConfig("unitree_g1", {"ik_iterations": 24}, {}),))
    )
    service._poll_worker()

    assert recovered_worker.requests
    assert recovered_worker.requests[-1].source_frame_indices == (4, 5, 6)
    service.shutdown()


def test_user_retry_after_worker_crash_loads_project_robot_packages(tmp_path) -> None:
    first_worker = FakeWorker()
    recovered_worker = FakeWorker()
    service, _ = _service(worker=first_worker)
    package_path = str((tmp_path / "soma-dr02").resolve())
    service.set_robot_packages((package_path,))
    first_worker.messages.append(
        RetargetCatalog((RetargetTargetConfig("unitree_g1", {"ik_iterations": 24}, {}),))
    )
    service._poll_worker()
    service.retarget_selected_clip()
    failed_request = first_worker.requests[-1]
    service._worker_factory = lambda: recovered_worker
    first_worker.messages.append(
        RetargetFailure(
            failed_request.request_id,
            failed_request.config_revision,
            "worker exited unexpectedly",
        )
    )
    service._poll_worker()

    service.fit_current_frame()

    assert recovered_worker.catalog_requested
    assert recovered_worker.catalog_package_paths == (package_path,)
    assert recovered_worker.requests == []

    recovered_worker.messages.append(
        RetargetCatalog((RetargetTargetConfig("unitree_g1", {"ik_iterations": 24}, {}),))
    )
    service._poll_worker()

    assert recovered_worker.requests
    assert recovered_worker.requests[-1].operation == "fit_frame"
    service.shutdown()


def test_leaving_workspace_cancels_fit_waiting_for_recovery_catalog(tmp_path) -> None:
    from PySide6.QtTest import QTest

    first_worker = FakeWorker()
    recovered_worker = FakeWorker()
    service, _ = _service(worker=first_worker)
    package_path = str((tmp_path / "soma-dr02").resolve())
    service.set_robot_packages((package_path,))
    first_worker.messages.append(
        RetargetCatalog((RetargetTargetConfig("unitree_g1", {"ik_iterations": 24}, {}),))
    )
    service._poll_worker()
    service.set_workspace_active(True)
    QTest.qWait(110)
    first_request = first_worker.requests[-1]
    service.set_context("/data/walk.bvh", _state(), TimelineSequence(_state().clips), 4)
    QTest.qWait(110)
    service._worker_factory = lambda: recovered_worker
    first_worker.messages.append(
        RetargetFailure(
            first_request.request_id,
            first_request.config_revision,
            "worker exited unexpectedly",
        )
    )
    service._poll_worker()
    assert recovered_worker.catalog_requested

    service.set_workspace_active(False)
    recovered_worker.messages.append(
        RetargetCatalog((RetargetTargetConfig("unitree_g1", {"ik_iterations": 24}, {}),))
    )
    service._poll_worker()

    assert recovered_worker.requests == []
    service.shutdown()


def test_leaving_retarget_workspace_stops_automatic_fits() -> None:
    from PySide6.QtTest import QTest

    service, worker = _service()
    service.set_workspace_active(True)
    service.set_workspace_active(False)
    QTest.qWait(110)

    assert worker.requests == []


def test_last_valid_preview_reports_the_frame_after_playhead_moves() -> None:
    service, worker = _service()
    state = _state()
    sequence = TimelineSequence(state.clips)
    service.set_context("/data/walk.bvh", state, sequence, 4)
    service.fit_current_frame()
    request = worker.requests[-1]
    worker.messages.append(_result(request))
    service._poll_worker()

    assert not service.previewStale
    assert service.previewFrame == request.timeline_frame_indices[0]

    service.set_context("/data/walk.bvh", state, sequence, 5)

    assert service.previewStale
    assert service.previewFrame == request.timeline_frame_indices[0]
    service.shutdown()


def test_retarget_workspace_fit_edit_export_and_clip_flow(tmp_path) -> None:
    import json

    from PySide6.QtTest import QTest

    service, worker = _service()
    state = _state()
    sequence = TimelineSequence(state.clips)
    service._target_defaults[service.target] = {
        "retargeter": {"ik_iterations": 24},
        "scaler": {"human_scale_ratio": 1.0},
    }
    service._config = service._preferences.effective_config(
        service.target, service._target_defaults[service.target]
    )
    service.set_context("/data/walk.bvh", state, sequence, 4)
    service.set_workspace_active(True)
    QTest.qWait(110)
    first_request = worker.requests[-1]

    service.set_context("/data/walk.bvh", state, sequence, 5)
    service.set_config_value("scaler.human_scale_ratio", 0.92)
    QTest.qWait(110)
    assert len(worker.requests) == 1
    worker.messages.append(_result(first_request))
    service._poll_worker()
    updated_request = worker.requests[-1]
    assert updated_request.config_revision > first_request.config_revision
    assert updated_request.source_frame_indices == (5,)
    assert updated_request.config["scaler"]["human_scale_ratio"] == 0.92
    worker.messages.append(_result(updated_request))
    service._poll_worker()
    assert not service.previewStale

    exported_path = tmp_path / "tuned-config.json"
    assert service.export_config(str(exported_path))
    exported = json.loads(exported_path.read_text(encoding="utf-8"))
    assert exported["scaler"]["human_scale_ratio"] == 0.92

    service.retarget_selected_clip()
    assert worker.requests[-1].operation == "retarget_clip"
    service.shutdown()


def test_export_config_writes_complete_target_sections_without_changing_service_state(
    tmp_path,
) -> None:
    import json

    service, _ = _service()
    service._config = {
        "retargeter": {"ik_match_table": {"Hips": {"t_body": "pelvis"}}},
        "scaler": {
            "human_scale_ratio": 0.9,
            "human_joint_offsets": {"Hips": [[0, 0, 0], [0, 0, 0, 1]]},
        },
    }
    original_result = service.currentResult

    assert service.export_config(str(tmp_path / "robot.json"))

    exported = json.loads((tmp_path / "robot.json").read_text(encoding="utf-8"))
    assert exported == {"target": "unitree_g1", **service._config}
    assert service.currentResult is original_result


def test_export_config_failure_preserves_existing_file_and_service_state(tmp_path) -> None:
    service, _ = _service()
    service._config = {"retargeter": {}, "scaler": {}}
    destination = tmp_path / "missing" / "robot.json"

    assert not service.export_config(str(destination))

    assert not destination.exists()
    assert service.status == "failed"
