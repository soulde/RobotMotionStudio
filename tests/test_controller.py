from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QCoreApplication
from PySide6.QtTest import QSignalSpy

from robot_motion_studio.app.controller import AppController
from robot_motion_studio.core.models import PlaybackState

_APP = QCoreApplication.instance() or QCoreApplication([])


def _write_motion(path: Path, *, malformed_hierarchy: bool = False) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if malformed_hierarchy:
        hierarchy = "HIERARCHY\nROOT Hips { OFFSET 0 0 0 CHANNELS 0\n"
    else:
        hierarchy = "HIERARCHY\nROOT Hips {\n OFFSET 0 0 0\n CHANNELS 6 Xposition Yposition Zposition Zrotation Xrotation Yrotation\n}\n"
    path.write_text(
        f"{hierarchy}MOTION\nFrames: 3\nFrame Time: 0.1\n0 0 0 0 0 0\n1 0 0 0 0 0\n2 0 0 0 0 0\n",
        encoding="utf-8",
    )


def test_controller_scans_searches_and_navigates_motion_list(tmp_path) -> None:
    root = tmp_path / "dataset"
    _write_motion(root / "walk" / "forward.bvh")
    _write_motion(root / "run" / "sprint.bvh")
    controller = AppController()

    scanned = QSignalSpy(controller.datasetScanned)
    controller.set_dataset_root(str(root))
    assert scanned.wait(5000)
    assert controller.totalMotions == 2
    assert controller.groupedMotions[0]["directory"] == "run"

    controller.set_search_query("WALK")
    assert len(controller.motions) == 1
    assert controller.motions[0]["name"] == "forward"

    loaded = QSignalSpy(controller.motionLoaded)
    controller.load_motion(0)
    assert loaded.wait(5000)
    assert controller.activeMotion["name"] == "forward"
    assert controller.totalFrames == 3
    assert controller.currentFrame == 0

    controller.set_search_query("")
    previous_loaded = QSignalSpy(controller.motionLoaded)
    controller.previous_motion()
    assert previous_loaded.wait(5000)
    assert controller.activeMotion["name"] == "sprint"

    next_loaded = QSignalSpy(controller.motionLoaded)
    controller.next_motion()
    assert next_loaded.wait(5000)
    assert controller.activeMotion["name"] == "forward"


def test_controller_reports_parse_errors_without_crashing(tmp_path) -> None:
    root = tmp_path / "dataset"
    _write_motion(root / "bad.bvh", malformed_hierarchy=True)
    controller = AppController()
    scanned = QSignalSpy(controller.datasetScanned)
    controller.set_dataset_root(str(root))
    assert scanned.wait(5000)

    failed = QSignalSpy(controller.motionLoadFailed)
    controller.load_motion(0)
    assert failed.wait(5000)
    assert "hierarchy" in controller.statusMessage.lower()
    assert not controller.activeMotion


def test_controller_seeks_updates_viewport_and_validates_time_entry(tmp_path) -> None:
    root = tmp_path / "dataset"
    _write_motion(root / "walk" / "forward.bvh")
    controller = AppController()
    scanned = QSignalSpy(controller.datasetScanned)
    controller.set_dataset_root(str(root))
    assert scanned.wait(5000)
    loaded = QSignalSpy(controller.motionLoaded)
    controller.load_motion(0)
    assert loaded.wait(5000)

    controller.seek_frame(2)
    assert controller.currentFrame == 2
    assert controller.currentTime == 0.2
    assert controller.jointPositions[0] == [2.0, 0.0, 0.0]

    assert not controller.seek_time_text("not-a-time")
    assert controller.currentFrame == 2
    assert not controller.seek_frame_text("last")
    assert controller.currentFrame == 2
    assert controller.seek_time_text("00:00.1")
    assert controller.currentFrame == 1

    controller.set_speed(2.0)
    assert controller.speed == 2.0
    controller.step_frame(-10)
    assert controller.currentFrame == 0
    controller.jump_seconds(5.0)
    assert controller.currentFrame == 2


def test_switching_dataset_discards_a_motion_load_from_the_old_root(tmp_path) -> None:
    old_root = tmp_path / "old"
    new_root = tmp_path / "new"
    _write_motion(old_root / "old_motion.bvh")
    _write_motion(new_root / "new_motion.bvh")
    controller = AppController()

    first_scan = QSignalSpy(controller.datasetScanned)
    controller.set_dataset_root(str(old_root))
    assert first_scan.wait(5000)
    controller.load_motion(0)

    second_scan = QSignalSpy(controller.datasetScanned)
    controller.set_dataset_root(str(new_root))
    assert second_scan.wait(5000)

    assert not controller.activeMotion
    assert controller.motions[0]["name"] == "new_motion"


def test_playback_properties_share_one_sampled_state() -> None:
    controller = AppController()

    class AdvancingClock:
        samples = 0

        @property
        def state(self) -> PlaybackState:
            self.samples += 1
            return PlaybackState(0.1 * self.samples, self.samples, 0.3, 3, 10.0, 1.0, True, 1)

    clock = AdvancingClock()
    controller._clock = clock  # type: ignore[assignment]
    controller._emit_playback()

    assert controller.currentTime == 0.1
    assert controller.currentFrame == 1
    assert controller.playbackState == {
        "currentTime": 0.1,
        "currentFrame": 1,
        "duration": 0.3,
        "totalFrames": 3,
        "fps": 10.0,
        "speed": 1.0,
        "playing": True,
        "direction": 1,
    }
    assert clock.samples == 1
