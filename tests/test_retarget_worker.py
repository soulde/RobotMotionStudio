from __future__ import annotations

import os
import sys
import time

import numpy as np
import pytest

from robot_motion_studio.core.retarget import (
    RetargetCatalog,
    RetargetFailure,
    RetargetRequest,
    RetargetResult,
    RetargetTargetConfig,
)
from robot_motion_studio.retarget.worker import RetargetWorker


def _request(request_id: int = 1) -> RetargetRequest:
    return RetargetRequest(
        request_id=request_id,
        config_revision=0,
        motion_path="/tmp/walk.bvh",
        clip_id="clip-a",
        source_frame_indices=(2,),
        timeline_frame_indices=(0,),
        sample_rate=30.0,
        target="unitree_g1",
        config={},
        operation="fit_frame",
    )


class FakeAdapter:
    def run(self, request: RetargetRequest) -> RetargetResult:
        return RetargetResult(
            request_id=request.request_id,
            config_revision=request.config_revision,
            motion_path=request.motion_path,
            clip_id=request.clip_id,
            source_frame_indices=request.source_frame_indices,
            timeline_frame_indices=request.timeline_frame_indices,
            joint_names=("root",),
            parent_indices=(-1,),
            joint_values=np.zeros((1, 1, 7)),
            joint_positions=np.zeros((1, 1, 3)),
            sample_rate=request.sample_rate,
        )


def fake_adapter_factory() -> FakeAdapter:
    return FakeAdapter()


class ErrorAdapter:
    def run(self, request: RetargetRequest) -> RetargetResult:
        raise ValueError("invalid target\nTraceback: private detail")


def error_adapter_factory() -> ErrorAdapter:
    return ErrorAdapter()


class CrashAdapter:
    def run(self, request: RetargetRequest) -> RetargetResult:
        os._exit(17)


def crash_adapter_factory() -> CrashAdapter:
    return CrashAdapter()


class SlowAdapter:
    def run(self, request: RetargetRequest) -> RetargetResult:
        time.sleep(5)
        return FakeAdapter().run(request)


def slow_adapter_factory() -> SlowAdapter:
    return SlowAdapter()


class CatalogAdapter(FakeAdapter):
    def list_targets(self) -> RetargetCatalog:
        return RetargetCatalog(
            (
                RetargetTargetConfig(
                    "unitree_g1",
                    {"ik_iterations": 24},
                    {"human_scale_ratio": 1.0},
                ),
            )
        )


class ProjectPackageCatalogAdapter(CatalogAdapter):
    def configure_robot_packages(self, package_paths: tuple[str, ...]) -> None:
        self.package_paths = package_paths

    def list_targets(self) -> RetargetCatalog:
        return RetargetCatalog(
            (
                RetargetTargetConfig(
                    "unitree_g1",
                    {"project_packages": list(getattr(self, "package_paths", ()))},
                    {"human_scale_ratio": 1.0},
                ),
            )
        )


def project_package_catalog_adapter_factory() -> ProjectPackageCatalogAdapter:
    return ProjectPackageCatalogAdapter()


def catalog_adapter_factory() -> CatalogAdapter:
    return CatalogAdapter()


def _wait_for_message(worker: RetargetWorker, timeout: float = 3.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        messages = worker.poll()
        if messages:
            return messages
        time.sleep(0.01)
    pytest.fail("retarget worker did not return a message before timeout")


def test_worker_starts_lazily_and_round_trips_rms_data() -> None:
    worker = RetargetWorker(fake_adapter_factory)
    assert worker._process is None

    worker.start()
    try:
        worker.submit(_request())
        messages = _wait_for_message(worker)
    finally:
        worker.stop()

    assert len(messages) == 1
    assert isinstance(messages[0], RetargetResult)
    assert messages[0].joint_positions.shape == (1, 1, 3)


def test_worker_converts_adapter_errors_to_traceback_free_failures() -> None:
    worker = RetargetWorker(error_adapter_factory)
    worker.start()
    try:
        worker.submit(_request())
        messages = _wait_for_message(worker)
    finally:
        worker.stop()

    assert messages == [RetargetFailure(1, 0, "invalid target")]
    assert "Traceback" not in messages[0].message


def test_worker_fetches_target_catalog_inside_spawned_process() -> None:
    worker = RetargetWorker(catalog_adapter_factory)
    worker.start()
    try:
        worker.load_catalog()
        messages = _wait_for_message(worker)
    finally:
        worker.stop()

    assert len(messages) == 1
    assert isinstance(messages[0], RetargetCatalog)
    assert messages[0].targets[0].name == "unitree_g1"
    assert messages[0].targets[0].retargeter_config["ik_iterations"] == 24


def test_worker_passes_project_robot_subpackage_paths_to_adapter(tmp_path) -> None:
    worker = RetargetWorker(project_package_catalog_adapter_factory)
    worker.start()
    try:
        worker.load_catalog((str(tmp_path / "soma-chocolate"),))
        messages = _wait_for_message(worker)
    finally:
        worker.stop()

    assert messages[0].targets[0].retargeter_config["project_packages"] == [
        str(tmp_path / "soma-chocolate")
    ]


def test_worker_exit_while_processing_fails_pending_request() -> None:
    worker = RetargetWorker(crash_adapter_factory)
    worker.start()
    worker.submit(_request(23))

    try:
        messages = _wait_for_message(worker)
    finally:
        worker.stop()

    assert len(messages) == 1
    assert isinstance(messages[0], RetargetFailure)
    assert messages[0].request_id == 23
    assert "exited" in messages[0].message


@pytest.mark.parametrize("factory", [None, slow_adapter_factory])
def test_worker_shutdown_is_bounded_while_idle_or_busy(factory) -> None:
    worker = RetargetWorker(factory)
    worker.start()
    if factory is not None:
        worker.submit(_request())
        deadline = time.monotonic() + 2.0
        while worker._pending_requests == {} and time.monotonic() < deadline:
            time.sleep(0.005)

    start = time.monotonic()
    worker.stop(timeout_seconds=0.05)

    assert time.monotonic() - start < 1.0
    assert worker._process is None
    if factory is not None:
        assert worker.poll() == [
            RetargetFailure(1, 0, "Retarget worker stopped before the request completed.")
        ]


def test_worker_module_does_not_load_optional_backend_in_parent() -> None:
    assert "soma_retargeter" not in sys.modules
    assert "newton" not in sys.modules
    assert not any(name == "warp" or name.startswith("warp.") for name in sys.modules)
