from __future__ import annotations

import hashlib
import os
import time
from importlib.util import find_spec
from pathlib import Path

import pytest
from PySide6.QtCore import QCoreApplication
from PySide6.QtTest import QTest

from robot_motion_studio.app.retarget_service import RetargetService
from robot_motion_studio.core.retarget import RetargetCatalog, RetargetRequest, RetargetResult
from robot_motion_studio.dataset.adapters.soma_bvh import parse_bvh
from robot_motion_studio.retarget.worker import RetargetWorker

_ENABLED = os.environ.get("RMS_RUN_RETARGET_INTEGRATION") == "1"
_APP = QCoreApplication.instance() or QCoreApplication([])
try:
    _BACKEND_INSTALLED = find_spec("soma_retargeter") is not None
except (ImportError, ValueError):
    _BACKEND_INSTALLED = False
pytestmark = pytest.mark.skipif(
    not (_ENABLED and _BACKEND_INSTALLED),
    reason=(
        "requires the optional retarget extra and RMS_RUN_RETARGET_INTEGRATION=1 "
        "to run the Newton/GPU integration smoke"
    ),
)


def _wait_for(worker: RetargetWorker, expected_type: type, timeout: float = 180.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        messages = worker.poll()
        matching = [message for message in messages if isinstance(message, expected_type)]
        if matching:
            return matching[-1]
        failures = [message for message in messages if hasattr(message, "message")]
        if failures:
            pytest.fail(f"retarget worker failed: {failures[-1].message}")
        time.sleep(0.05)
    pytest.fail(f"retarget worker timed out waiting for {expected_type.__name__}")


def test_optional_fork_fits_frame_and_clip_without_mutating_source() -> None:
    source_value = os.environ.get("RMS_RETARGET_BVH", "").strip()
    if not source_value:
        pytest.fail("set RMS_RETARGET_BVH to a small local SOMA BVH when enabling this smoke")
    source = Path(source_value).expanduser().resolve(strict=True)
    source_hash = hashlib.sha256(source.read_bytes()).hexdigest()
    _, motion = parse_bvh(source)
    if motion.frame_count < 2:
        pytest.fail("integration BVH must contain at least two frames")

    worker = RetargetWorker()
    try:
        worker.start()
        worker.load_catalog()
        catalog = _wait_for(worker, RetargetCatalog)
        if catalog.error or not catalog.targets:
            pytest.fail(catalog.error or "fork returned no configured SOMA robot targets")
        target = catalog.targets[0]
        config = {
            "retargeter": target.retargeter_config,
            "scaler": target.scaler_config,
        }
        sample_rate = motion.fps
        fit_request = RetargetRequest(
            request_id=1,
            config_revision=0,
            motion_path=str(source),
            clip_id="integration-fit",
            source_frame_indices=(0,),
            timeline_frame_indices=(0,),
            sample_rate=sample_rate,
            target=target.name,
            config=config,
            operation="fit_frame",
        )
        worker.submit(fit_request)
        fit_result = _wait_for(worker, RetargetResult)
        assert fit_result.joint_values.shape[0] == 1
        assert fit_result.joint_positions.shape[0] == 1
        assert fit_result.sample_rate == pytest.approx(sample_rate)

        clip_frames = tuple(range(min(motion.frame_count, 3)))
        clip_request = RetargetRequest(
            request_id=2,
            config_revision=0,
            motion_path=str(source),
            clip_id="integration-clip",
            source_frame_indices=clip_frames,
            timeline_frame_indices=tuple(range(len(clip_frames))),
            sample_rate=sample_rate,
            target=target.name,
            config=config,
            operation="retarget_clip",
        )
        worker.submit(clip_request)
        clip_result = _wait_for(worker, RetargetResult)
        assert clip_result.joint_values.shape[0] == len(clip_frames)
        assert clip_result.joint_positions.shape[0] == len(clip_frames)
        assert clip_result.source_frame_indices == clip_frames
        assert clip_result.sample_rate == pytest.approx(sample_rate)
        assert hashlib.sha256(source.read_bytes()).hexdigest() == source_hash
    finally:
        worker.stop()


def test_optional_fork_fits_single_frame_on_cpu() -> None:
    source_value = os.environ.get("RMS_RETARGET_BVH", "").strip()
    if not source_value:
        pytest.fail("set RMS_RETARGET_BVH to a small local SOMA BVH when enabling this smoke")
    source = Path(source_value).expanduser().resolve(strict=True)
    source_hash = hashlib.sha256(source.read_bytes()).hexdigest()
    _, motion = parse_bvh(source)

    worker = RetargetWorker()
    try:
        worker.start()
        worker.load_catalog()
        catalog = _wait_for(worker, RetargetCatalog)
        if catalog.error or not catalog.targets:
            pytest.fail(catalog.error or "fork returned no configured SOMA robot targets")
        target = catalog.targets[0]
        worker.submit(
            RetargetRequest(
                request_id=1,
                config_revision=0,
                motion_path=str(source),
                clip_id="integration-fit-cpu",
                source_frame_indices=(0,),
                timeline_frame_indices=(0,),
                sample_rate=motion.fps,
                target=target.name,
                config={
                    "retargeter": target.retargeter_config,
                    "scaler": target.scaler_config,
                },
                operation="fit_frame",
            )
        )
        result = _wait_for(worker, RetargetResult)
        assert result.joint_values.shape[0] == 1
        assert result.joint_positions.shape[0] == 1
        assert result.sample_rate == pytest.approx(motion.fps)
        assert hashlib.sha256(source.read_bytes()).hexdigest() == source_hash
    finally:
        worker.stop()


def test_optional_service_refreshes_robot_catalog() -> None:
    service = RetargetService(dependency_available=lambda: True)
    try:
        service.refresh_targets()
        deadline = time.monotonic() + 15
        while service.catalogLoading and time.monotonic() < deadline:
            QTest.qWait(50)

        assert not service.catalogLoading, service.error or "catalog refresh timed out"
        assert {"unitree_g1", "unitree_h2", "booster_t1"}.issubset(service.targetNames), (
            service.error
        )
    finally:
        service.shutdown()
