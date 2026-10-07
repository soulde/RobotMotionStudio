from __future__ import annotations

from pathlib import Path

import numpy as np
from PySide6.QtCore import QCoreApplication
from PySide6.QtTest import QSignalSpy
from PySide6.QtWidgets import QFileDialog

from robot_motion_studio.app.controller import AppController
from robot_motion_studio.core.editing import (
    Clip,
    MotionEditState,
    SourceFrameRange,
)
from robot_motion_studio.core.models import PlaybackState
from robot_motion_studio.core.project import RMSProject, load_project, save_project
from robot_motion_studio.core.retarget import RetargetResult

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


def test_controller_keeps_playback_speed_when_loading_next_motion(tmp_path) -> None:
    root = tmp_path / "dataset"
    _write_motion(root / "01_walk.bvh")
    _write_motion(root / "02_run.bvh")
    controller = AppController()
    scanned = QSignalSpy(controller.datasetScanned)
    controller.set_dataset_root(str(root))
    assert scanned.wait(5000)
    loaded = QSignalSpy(controller.motionLoaded)
    controller.load_motion(0)
    assert loaded.wait(5000)

    controller.set_speed(2.0)
    next_loaded = QSignalSpy(controller.motionLoaded)
    controller.next_motion()
    assert next_loaded.wait(5000)

    assert controller.speed == 2.0
    controller.shutdown()


def test_opening_dataset_creates_a_new_project_automatically(tmp_path) -> None:
    root = tmp_path / "dataset"
    _write_motion(root / "walk.bvh")
    controller = AppController()

    scanned = QSignalSpy(controller.datasetScanned)
    controller.set_dataset_root(str(root))

    assert scanned.wait(5000)
    assert controller.projectName == "New Project"
    assert controller.projectDirty


def test_controller_exposes_retarget_service_without_dirtying_project(monkeypatch) -> None:
    from robot_motion_studio.app import retarget_service

    monkeypatch.setattr(retarget_service, "find_spec", lambda _name: None)
    controller = AppController()

    assert controller.retargetService.available is False
    assert controller.retargetService.currentResult is None
    assert not controller.projectDirty


def test_retarget_submission_does_not_mutate_project_or_source_motion(tmp_path) -> None:
    root = tmp_path / "dataset"
    source_path = root / "walk.bvh"
    _write_motion(source_path)
    controller = AppController()
    scanned = QSignalSpy(controller.datasetScanned)
    controller.new_project(str(root))
    assert scanned.wait(5000)
    loaded = QSignalSpy(controller.motionLoaded)
    controller.load_motion(0)
    assert loaded.wait(5000)
    source_before = source_path.read_bytes()
    project_before = controller._project

    class FakeWorker:
        def start(self) -> None:
            pass

        def submit(self, request) -> None:
            self.request = request

        def poll(self):
            return []

        def stop(self, timeout_seconds: float = 2.0) -> None:
            pass

    worker = FakeWorker()
    controller.retargetService._available = True
    controller.retargetService._worker_factory = lambda: worker
    controller.retarget_selected_clip()

    assert worker.request.motion_path == str(source_path)
    assert controller._project is project_before
    assert source_path.read_bytes() == source_before
    controller.shutdown()


def test_retarget_workspace_pauses_playback_but_keeps_frame_seeking(tmp_path, monkeypatch) -> None:
    from robot_motion_studio.app import retarget_service

    monkeypatch.setattr(retarget_service, "find_spec", lambda _name: None)
    root = tmp_path / "dataset"
    _write_motion(root / "walk.bvh")
    controller = AppController()
    scanned = QSignalSpy(controller.datasetScanned)
    controller.set_dataset_root(str(root))
    assert scanned.wait(5000)
    loaded = QSignalSpy(controller.motionLoaded)
    controller.load_motion(0)
    assert loaded.wait(5000)

    controller.play()
    assert controller.playing
    controller.set_retarget_workspace_active(True)

    assert not controller.playing
    assert controller.retargetService._workspace_active
    controller.seek_frame(1)
    assert controller.currentFrame == 1
    controller.play()
    assert not controller.playing
    controller.set_retarget_workspace_active(False)
    controller.play()
    assert controller.playing
    controller.shutdown()


def test_app_controller_exposes_distinct_source_and_retarget_view_models() -> None:
    controller = AppController()

    assert controller.viewport is not controller.retargetViewport
    assert not hasattr(controller.viewport, "robotLayer")
    assert hasattr(controller.retargetViewport, "robotLayer")
    controller.shutdown()


def test_retarget_view_model_tracks_shared_timeline_seeks_without_playback(
    tmp_path, monkeypatch
) -> None:
    from robot_motion_studio.app import retarget_service

    monkeypatch.setattr(retarget_service, "find_spec", lambda _name: None)
    root = tmp_path / "dataset"
    _write_motion(root / "walk.bvh")
    controller = AppController()
    scanned = QSignalSpy(controller.datasetScanned)
    controller.set_dataset_root(str(root))
    assert scanned.wait(5000)
    loaded = QSignalSpy(controller.motionLoaded)
    controller.load_motion(0)
    assert loaded.wait(5000)
    controller.set_retarget_workspace_active(True)
    controller.retargetViewport.set_comparison(
        RetargetResult(
            request_id=1,
            config_revision=0,
            motion_path=str(root / "walk.bvh"),
            clip_id="clip-1",
            source_frame_indices=(0, 1, 2),
            timeline_frame_indices=(0, 1, 2),
            joint_names=("base",),
            parent_indices=(-1,),
            joint_values=np.zeros((3, 1, 7)),
            joint_positions=np.array([[[0, 0, 0]], [[1, 0, 0]], [[2, 0, 0]]], dtype=float),
            sample_rate=10.0,
        ),
        {},
    )
    controller.seek_frame(2)

    assert not controller.playing
    assert controller.viewport.frameIndex == 2
    assert controller.retargetViewport.timelineFrame == 2
    assert controller.retargetViewport.robotLayer.jointPositions == [[2.0, 0.0, 0.0]]
    controller.shutdown()


def test_controller_exports_retarget_config_without_dirtying_project(tmp_path, monkeypatch) -> None:
    from robot_motion_studio.app import retarget_service

    monkeypatch.setattr(retarget_service, "find_spec", lambda _name: None)
    controller = AppController()
    service = controller.retargetService
    service._config = {"retargeter": {"ik_iterations": 24}, "scaler": {"human_scale_ratio": 1.0}}

    destination = tmp_path / "robot.json"
    assert controller.save_retarget_config(str(destination))
    assert destination.exists()
    assert not controller.projectDirty


def test_choose_dataset_folder_starts_in_home_directory(monkeypatch) -> None:
    requested_directories: list[str] = []
    monkeypatch.setattr(
        QFileDialog,
        "getExistingDirectory",
        lambda parent, title, directory: requested_directories.append(directory) or "",
    )

    AppController().choose_dataset_root()

    assert requested_directories == [str(Path.home())]


def test_sequence_playback_maps_across_clips_without_changing_selection(tmp_path) -> None:
    root = tmp_path / "dataset"
    _write_motion(root / "walk.bvh")
    controller = AppController()
    scanned = QSignalSpy(controller.datasetScanned)
    controller.new_project(str(root))
    assert scanned.wait(5000)
    loaded = QSignalSpy(controller.motionLoaded)
    controller.load_motion(0)
    assert loaded.wait(5000)

    controller._active_edit_state = MotionEditState(
        source_frame_count=3,
        fps=10,
        clips=(
            Clip("first", (SourceFrameRange(0, 1),)),
            Clip("second", (SourceFrameRange(2, 3),)),
        ),
        selected_clip_id="first",
    )
    controller._install_timeline()
    controller.seek_frame(1)

    assert controller.totalFrames == 2
    assert controller.currentFrame == 1
    assert controller.jointPositions[0] == [2.0, 0.0, 0.0]
    assert controller.selectedClipId == "first"
    assert controller.playheadClipId == "second"
    assert controller.playheadClipFrame == 0
    assert controller._motion is controller._source_motion
    clock = controller._clock
    assert controller.select_clip("second")
    assert controller.currentFrame == 1
    assert controller._clock is clock
    destination = tmp_path / "selected.bvh"
    assert controller.export_clip(str(destination))
    exported_text = destination.read_text(encoding="utf-8")
    assert "Frames: 1" in exported_text
    assert exported_text.endswith("2 0 0 0 0 0\n")


def test_retarget_view_tracks_frame_across_clip_boundary_and_keeps_source_view_independent(
    tmp_path, monkeypatch
) -> None:
    from robot_motion_studio.app import retarget_service

    monkeypatch.setattr(retarget_service, "find_spec", lambda _name: None)
    root = tmp_path / "dataset"
    _write_motion(root / "walk.bvh")
    controller = AppController()
    scanned = QSignalSpy(controller.datasetScanned)
    controller.new_project(str(root))
    assert scanned.wait(5000)
    loaded = QSignalSpy(controller.motionLoaded)
    controller.load_motion(0)
    assert loaded.wait(5000)
    controller._active_edit_state = MotionEditState(
        source_frame_count=3,
        fps=10,
        clips=(
            Clip("first", (SourceFrameRange(0, 2),)),
            Clip("second", (SourceFrameRange(2, 3),)),
        ),
        selected_clip_id="first",
    )
    controller._install_timeline()
    controller.set_retarget_workspace_active(True)
    result = RetargetResult(
        request_id=2,
        config_revision=0,
        motion_path=str(root / "walk.bvh"),
        clip_id="comparison",
        source_frame_indices=(0, 1, 2),
        timeline_frame_indices=(0, 1, 2),
        joint_names=("base",),
        parent_indices=(-1,),
        joint_values=np.zeros((3, 1, 7)),
        joint_positions=np.array([[[100, 0, 0]], [[101, 0, 0]], [[102, 0, 0]]], dtype=float),
        sample_rate=10.0,
    )
    controller._retarget_service._current_result = result
    controller._refresh_retarget_viewport()

    controller.seek_frame(1)
    assert controller.playheadClipId == "first"
    assert controller.retargetViewport.robotLayer.jointPositions == [[101.0, 0.0, 0.0]]
    controller.seek_frame(2)
    assert controller.playheadClipId == "second"
    assert controller.viewport.jointPositions[0] == [2.0, 0.0, 0.0]
    assert controller.retargetViewport.robotLayer.jointPositions == [[102.0, 0.0, 0.0]]

    controller.set_retarget_workspace_active(False)
    assert controller.viewport.jointPositions[0] == [2.0, 0.0, 0.0]
    assert controller.retargetViewport.robotLayer.jointPositions == [[102.0, 0.0, 0.0]]
    controller.shutdown()


def test_tag_navigation_and_range_follow_the_playhead_clip(tmp_path) -> None:
    root = tmp_path / "dataset"
    _write_motion(root / "walk.bvh")
    controller = AppController()
    scanned = QSignalSpy(controller.datasetScanned)
    controller.new_project(str(root))
    assert scanned.wait(5000)
    loaded = QSignalSpy(controller.motionLoaded)
    controller.load_motion(0)
    assert loaded.wait(5000)

    controller.seek_frame(1)
    controller.add_tag()
    controller.seek_frame(2)
    controller.add_tag()
    controller.seek_frame(0)
    assert (controller.activeRangeStart, controller.activeRangeEnd) == (0, 1)
    assert controller.canGoToNextTag
    controller.next_tag()
    assert controller.currentFrame == 1
    assert (controller.activeRangeStart, controller.activeRangeEnd) == (1, 2)
    assert controller.canGoToNextTag
    controller.next_tag()
    assert controller.currentFrame == 2
    assert controller.canGoToPreviousTag
    controller.previous_tag()
    assert controller.currentFrame == 1


def test_ripple_delete_relocates_playhead_and_fit_clip_preserves_offset(tmp_path) -> None:
    root = tmp_path / "dataset"
    _write_motion(root / "walk.bvh")
    controller = AppController()
    scanned = QSignalSpy(controller.datasetScanned)
    controller.new_project(str(root))
    assert scanned.wait(5000)
    loaded = QSignalSpy(controller.motionLoaded)
    controller.load_motion(0)
    assert loaded.wait(5000)
    controller._active_edit_state = MotionEditState(
        source_frame_count=3,
        fps=10,
        clips=(
            Clip("first", (SourceFrameRange(0, 1),)),
            Clip("second", (SourceFrameRange(1, 3),)),
        ),
        selected_clip_id="second",
    )
    controller._install_timeline()
    controller.fit_selected_clip()
    assert controller.timelineView.visibleStart == 0.1
    assert controller.timelineView.visibleEnd == 0.3

    controller.seek_frame(1)
    controller._active_edit_state = MotionEditState(
        source_frame_count=3,
        fps=10,
        clips=(Clip("whole", (SourceFrameRange(0, 3),), (1, 2)),),
        selected_clip_id="whole",
    )
    controller._install_timeline()
    controller.seek_frame(1)
    controller.delete_range()
    assert controller.totalFrames == 2
    assert controller.currentFrame == 1
    assert controller.jointPositions[0] == [2.0, 0.0, 0.0]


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
    controller.new_project(str(new_root))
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


def test_controller_restores_saved_segment_as_playback_source(tmp_path) -> None:
    dataset = tmp_path / "dataset"
    _write_motion(dataset / "walk" / "forward.bvh")
    project_path = tmp_path / "session.rmsproj"
    state = MotionEditState(
        source_frame_count=3,
        fps=10.0,
        clips=(
            Clip("first", (SourceFrameRange(0, 1),)),
            Clip("second", (SourceFrameRange(2, 3),)),
        ),
        selected_clip_id="second",
    )
    save_project(
        RMSProject(
            dataset_root=dataset,
            motions={"walk/forward.bvh": state},
            active_motion="walk/forward.bvh",
            active_clip="second",
        ),
        project_path,
    )
    controller = AppController()

    assert controller.open_project(str(project_path))
    assert QSignalSpy(controller.motionLoaded).wait(5000)

    assert controller.activeMotion["name"] == "forward"
    assert controller.totalFrames == 2
    assert controller.currentFrame == 0
    assert controller.jointPositions[0] == [0.0, 0.0, 0.0]
    assert controller.selectedClipId == "second"
    controller.seek_frame(1)
    assert controller.jointPositions[0] == [2.0, 0.0, 0.0]


def test_controller_edits_one_motion_and_preserves_it_across_motion_switches(tmp_path) -> None:
    dataset = tmp_path / "dataset"
    _write_motion(dataset / "walk" / "forward.bvh")
    _write_motion(dataset / "run" / "sprint.bvh")
    controller = AppController()
    scanned = QSignalSpy(controller.datasetScanned)
    controller.new_project(str(dataset))
    assert scanned.wait(5000)
    controller.set_search_query("forward")
    loaded = QSignalSpy(controller.motionLoaded)
    controller.load_motion(0)
    assert loaded.wait(5000)

    controller.seek_frame(1)
    controller.add_tag()
    controller.seek_frame(0)
    controller.delete_range()

    assert controller.projectDirty
    assert controller.totalFrames == 2
    assert controller.canUndo
    assert controller.undo_edit()
    assert controller.totalFrames == 3
    assert controller.canRedo
    assert controller.redo_edit()
    assert controller.totalFrames == 2
    assert controller._project.motions["walk/forward.bvh"].clips[0].source_ranges == (
        SourceFrameRange(1, 3),
    )

    controller.set_search_query("sprint")
    sprint_loaded = QSignalSpy(controller.motionLoaded)
    controller.load_motion(0)
    assert sprint_loaded.wait(5000)
    assert controller.totalFrames == 3
    controller.set_search_query("forward")
    forward_loaded = QSignalSpy(controller.motionLoaded)
    controller.load_motion(0)
    assert forward_loaded.wait(5000)
    assert controller.totalFrames == 2


def test_controller_save_as_clears_dirty_state_after_project_write(tmp_path) -> None:
    dataset = tmp_path / "dataset"
    _write_motion(dataset / "walk.bvh")
    controller = AppController()
    scanned = QSignalSpy(controller.datasetScanned)
    controller.new_project(str(dataset))
    assert scanned.wait(5000)

    project_path = tmp_path / "saved.rmsproj"
    assert controller.save_project_as(str(project_path))

    assert not controller.projectDirty
    assert controller.projectPath == str(project_path)
    assert project_path.is_file()


def test_import_robot_subpackage_is_project_scoped_and_persisted(tmp_path) -> None:
    dataset = tmp_path / "dataset"
    _write_motion(dataset / "walk.bvh")
    package = tmp_path / "soma-chocolate"
    package.mkdir()
    (package / "pyproject.toml").write_text("[project]\nname='soma-chocolate'\n", encoding="utf-8")
    controller = AppController()
    scanned = QSignalSpy(controller.datasetScanned)
    assert controller.new_project(str(dataset))
    assert scanned.wait(5000)
    project_path = tmp_path / "robot.rmsproj"
    assert controller.save_project_as(str(project_path))

    assert controller.import_robot_package(str(package))
    assert controller.projectDirty
    assert controller.robotPackagePaths == [str(package.resolve())]
    assert not controller.import_robot_package(str(package))
    assert controller.save_project()

    assert load_project(project_path).robot_package_paths == (package.resolve(),)
    reopened = AppController()
    assert reopened.open_project(str(project_path))
    assert reopened.robotPackagePaths == [str(package.resolve())]
    assert reopened._retarget_service._robot_package_paths == (str(package.resolve()),)


def test_failed_project_open_preserves_current_project(tmp_path) -> None:
    dataset = tmp_path / "dataset"
    _write_motion(dataset / "walk.bvh")
    controller = AppController()
    scanned = QSignalSpy(controller.datasetScanned)
    controller.new_project(str(dataset))
    assert scanned.wait(5000)
    current_project = controller._project
    invalid_project = tmp_path / "invalid.rmsproj"
    invalid_project.write_text('{"format_version": 77}', encoding="utf-8")

    assert not controller.open_project(str(invalid_project))

    assert controller._project is current_project
    assert controller.datasetRoot == str(dataset)


def test_controller_relinks_a_project_to_a_moved_dataset(tmp_path) -> None:
    original_dataset = tmp_path / "old_dataset"
    moved_dataset = tmp_path / "new_dataset"
    _write_motion(moved_dataset / "walk.bvh")
    project_path = tmp_path / "session.rmsproj"
    save_project(
        RMSProject(dataset_root=original_dataset, active_motion="walk.bvh"),
        project_path,
    )
    controller = AppController()
    relinked = QSignalSpy(controller.projectRelinkRequired)

    assert not controller.open_project(str(project_path))
    assert relinked.count() == 1
    scanned = QSignalSpy(controller.datasetScanned)
    assert controller.open_project(str(project_path), str(moved_dataset))
    assert scanned.wait(5000)

    assert controller.datasetRoot == str(moved_dataset)
    assert controller.projectDirty


def test_controller_ignores_saved_edits_when_source_timing_changes(tmp_path) -> None:
    dataset = tmp_path / "dataset"
    _write_motion(dataset / "walk.bvh")
    project_path = tmp_path / "session.rmsproj"
    stale_state = MotionEditState(
        source_frame_count=4,
        fps=10.0,
        clips=(Clip("old-clip", (SourceFrameRange(0, 2),)),),
        selected_clip_id="old-clip",
    )
    save_project(
        RMSProject(
            dataset_root=dataset,
            motions={"walk.bvh": stale_state},
            active_motion="walk.bvh",
            active_clip="old-clip",
        ),
        project_path,
    )
    controller = AppController()
    loaded = QSignalSpy(controller.motionLoaded)

    assert controller.open_project(str(project_path))
    assert loaded.wait(5000)

    assert controller.totalFrames == 3
    assert controller.selectedClipId == "clip-1"
    assert "source timing changed" in controller.statusMessage
    assert controller._project.motions["walk.bvh"].source_frame_count == 4
    assert controller.save_project()
    assert controller._project.motions["walk.bvh"].source_frame_count == 4
    controller.seek_frame(1)
    controller.add_tag()
    assert controller.save_project()
    assert controller._project.motions["walk.bvh"].source_frame_count == 3


def test_controller_split_selects_and_previews_both_segments(tmp_path) -> None:
    dataset = tmp_path / "dataset"
    _write_motion(dataset / "walk.bvh")
    controller = AppController()
    scanned = QSignalSpy(controller.datasetScanned)
    controller.new_project(str(dataset))
    assert scanned.wait(5000)
    loaded = QSignalSpy(controller.motionLoaded)
    controller.load_motion(0)
    assert loaded.wait(5000)

    controller.seek_frame(1)
    controller.split_at_playhead()

    segments = controller.clips
    assert len(segments) == 2
    assert segments[0]["frameCount"] == 1
    assert segments[1]["frameCount"] == 2
    assert controller.selectedClipId == segments[1]["id"]
    assert controller.totalFrames == 3
    assert controller.canUndo
    selected_id = controller.selectedClipId
    controller.delete_clip()
    assert len(controller.clips) == 1
    assert controller.selectedClipId != selected_id
    assert controller.totalFrames == 1
    assert controller.canUndo
    assert controller.undo_edit()
    assert controller.totalFrames == 3
    assert len(controller.clips) == 2
    assert controller.undo_edit()
    assert controller.totalFrames == 3


def test_controller_in_and_out_points_define_a_valid_half_open_selection(tmp_path) -> None:
    dataset = tmp_path / "dataset"
    _write_motion(dataset / "walk.bvh")
    controller = AppController()
    scanned = QSignalSpy(controller.datasetScanned)
    controller.new_project(str(dataset))
    assert scanned.wait(5000)
    loaded = QSignalSpy(controller.motionLoaded)
    controller.load_motion(0)
    assert loaded.wait(5000)

    controller.seek_frame(1)
    controller.add_tag()
    controller.trim_to_selection()
    assert controller.totalFrames == 2
