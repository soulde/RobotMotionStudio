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
        self.messages: list[RetargetResult | RetargetFailure] = []
        self.stopped = False
        self.catalog_requested = False
        self.poll_error: Exception | None = None

    def start(self) -> None:
        self.started = True

    def submit(self, request: RetargetRequest) -> None:
        self.requests.append(request)

    def poll(self) -> list[RetargetResult | RetargetFailure]:
        if self.poll_error is not None:
            raise self.poll_error
        messages, self.messages = self.messages, []
        return messages

    def load_catalog(self) -> None:
        self.catalog_requested = True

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
    new_request = worker.requests[-1]

    worker.messages.append(_result(old_request))
    service._poll_worker()

    assert service.busy
    assert service.currentResult is None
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
