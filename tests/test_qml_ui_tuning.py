from __future__ import annotations

import json
import os
import re
import subprocess
import sys


def test_main_window_exposes_compact_brand_and_viewport_tuning() -> None:
    environment = os.environ.copy()
    environment["QT_QPA_PLATFORM"] = "offscreen"
    script = """
import json
import numpy as np
import tempfile
from pathlib import Path
from PySide6.QtCore import QMetaObject, QObject, QPoint, QPointF, Qt
from PySide6.QtTest import QSignalSpy, QTest
from PySide6.QtWidgets import QApplication
from PySide6.QtGui import QWindow
from PySide6.QtQuick import QQuickItem
from robot_motion_studio.app.bootstrap import create_engine
from robot_motion_studio.core.models import SkeletonDefinition, SkeletonMotion

app = QApplication([])
engine = create_engine()
controller = engine._app_controller
with tempfile.TemporaryDirectory() as temporary_directory:
    dataset = Path(temporary_directory)
    for name in ("clip_a", "clip_b"):
        (dataset / f"{name}.bvh").write_text(
            "Frames: 54000\\nFrame Time: 0.0333333333333333\\n",
            encoding="utf-8",
        )
    scan_spy = QSignalSpy(controller.datasetScanned)
    controller.set_dataset_root(str(dataset))
    assert scan_spy.wait(5000), "dataset scan did not complete"
    controller.set_search_query("clip_a")
skeleton = SkeletonDefinition(
    joint_names=["root", "child"],
    parents=np.array([-1, 0]),
    rest_offsets=np.array([[0.0, 0.0, 0.0], [0.0, 1.0, 0.0]]),
)
positions = np.array([[[0.0, 0.0, 0.0], [0.0, 1.0, 0.0]]])
rotations = np.zeros((1, 2, 4))
rotations[..., 3] = 1.0
motion = SkeletonMotion(30.0, positions, rotations, positions, rotations)
controller._viewport.set_motion(skeleton, motion)
app.processEvents()
window = engine.rootObjects()[0]
names = ["studioTitle", "searchEntry", "timeEntry", "frameEntry", "playButton", "skeletonCanvas", "datasetStats", "chooseDatasetButton"]
names += [
    "projectTitleBar", "projectNameLabel", "newProjectButton", "openProjectButton",
    "saveProjectButton", "saveAsProjectButton", "minimizeWindowButton",
    "maximizeWindowButton", "closeWindowButton", "segmentSelector",
    "selectionOverlay", "inPointHandle", "outPointHandle", "trimLeftButton",
    "trimRightButton", "trimSelectionButton", "deleteRangeButton", "splitButton",
    "undoButton", "redoButton", "exportClipButton",
    "segmentLane", "deleteSegmentButton", "fitSegmentButton", "timelineTrack",
    "leftResizeHandle", "rightResizeHandle", "topResizeHandle", "bottomResizeHandle",
    "topLeftResizeHandle", "topRightResizeHandle", "bottomLeftResizeHandle", "bottomRightResizeHandle",
    "setInPointShortcut", "setOutPointShortcut", "deleteSelectionShortcut",
    "undoEditShortcut", "redoEditShortcut",
    "unsavedProjectDialog",
]
items = {name: window.findChild(QObject, name) for name in names}
missing = [name for name, item in items.items() if item is None]
assert not missing, f"missing QML controls: {missing}"
dataset_stats_text = items["datasetStats"].property("text")
unbound_dataset_select_enabled = items["chooseDatasetButton"].property("enabled")
dataset_duration_hours = controller.property("datasetDurationHours")
dataset_frame_count = controller.property("datasetFrameCount")
frameless = bool(int(window.property("flags")) & int(Qt.FramelessWindowHint))
window.showNormal()
QMetaObject.invokeMethod(items["maximizeWindowButton"], "click")
app.processEvents()
maximize_toggled = window.visibility() == QWindow.Visibility.Maximized
QMetaObject.invokeMethod(items["maximizeWindowButton"], "click")
app.processEvents()
restore_toggled = window.visibility() == QWindow.Visibility.Windowed
QMetaObject.invokeMethod(items["minimizeWindowButton"], "click")
app.processEvents()
minimize_toggled = window.visibility() == QWindow.Visibility.Minimized
window.showNormal()
app.processEvents()
viewport_values = {
    "cameraFill": items["skeletonCanvas"].property("cameraFill"),
    "axisCellCount": items["skeletonCanvas"].property("axisCellCount"),
    "jointRadii": [items["skeletonCanvas"].property("rootJointRadius"), items["skeletonCanvas"].property("jointRadius")],
    "rootTetherWidth": items["skeletonCanvas"].property("rootTetherWidth"),
    "rootTetherDashLength": items["skeletonCanvas"].property("rootTetherDashLength"),
    "rootTetherBoneIndex": items["skeletonCanvas"].property("rootTetherBoneIndex"),
}

with tempfile.TemporaryDirectory() as motion_directory:
    motion_root = Path(motion_directory)
    (motion_root / "walk.bvh").write_text(
        "HIERARCHY\\nROOT Hips {\\n OFFSET 0 0 0\\n CHANNELS 1 Xposition\\n}\\n"
        "MOTION\\nFrames: 3\\nFrame Time: 0.1\\n0\\n1\\n2\\n",
        encoding="utf-8",
    )
    scan_spy = QSignalSpy(controller.datasetScanned)
    assert controller.new_project(str(motion_root))
    assert scan_spy.wait(5000), "editor dataset scan did not complete"
    dirty_title = items["projectNameLabel"].property("text")
    bound_dataset_select_disabled = not items["chooseDatasetButton"].property("enabled")
    in_shortcut_enabled = items["setInPointShortcut"].property("enabled")
    assert QMetaObject.invokeMethod(items["projectTitleBar"], "requestClose")
    app.processEvents()
    close_prompt_shown = items["unsavedProjectDialog"].property("visible")
    items["unsavedProjectDialog"].close()
    QMetaObject.invokeMethod(items["searchEntry"], "forceActiveFocus")
    app.processEvents()
    in_shortcut_disabled_for_text_focus = not items["setInPointShortcut"].property("enabled")
    load_spy = QSignalSpy(controller.motionLoaded)
    controller.load_motion(0)
    assert load_spy.wait(5000), "editor motion did not load"
    app.processEvents()
    no_selection_can_trim = items["trimSelectionButton"].property("enabled")
    controller.set_edit_selection(0, 2)
    app.processEvents()
    selection_can_trim = items["trimSelectionButton"].property("enabled")
    selection_overlay_visible = items["selectionOverlay"].property("visible")
    in_handle_visible = items["inPointHandle"].property("visible")
    out_handle_visible = items["outPointHandle"].property("visible")
    controller.timelineView.zoom(2.0, 0.5)
    app.processEvents()
    track_width = items["timelineTrack"].property("width")
    visible_start = controller.timelineView.property("visibleStart")
    visible_duration = controller.timelineView.property("visibleDuration")
    zoomed_out_handle_x = items["outPointHandle"].property("x")
    expected_zoomed_out_handle_x = (0.2 - visible_start) / visible_duration * track_width - 5
    controller.timelineView.fit_clip()
    controller.seek_frame(1)
    app.processEvents()
    interior_frame_can_split = items["splitButton"].property("enabled")
    controller.split_at_playhead()
    app.processEvents()
    QTest.qWait(50)
    split_segment_count = items["segmentLane"].property("segmentCount")
    delete_clip_enabled = items["deleteSegmentButton"].property("enabled")
    second_segment_id = controller.editSegments[1]["id"]
    segment_lane = window.findChild(QQuickItem, "segmentLane")
    second_segment_center = segment_lane.mapToScene(
        QPointF(segment_lane.width() * 0.8, segment_lane.height() / 2)
    )
    assert segment_lane.width() > 0 and segment_lane.height() > 0
    QTest.mouseClick(
        window,
        Qt.LeftButton,
        Qt.NoModifier,
        QPoint(round(second_segment_center.x()), round(second_segment_center.y())),
    )
    app.processEvents()
    clicked_segment_id = controller.activeSegmentId
    segment_lane_geometry = [segment_lane.width(), segment_lane.height(), second_segment_center.x(), second_segment_center.y()]
    assert clicked_segment_id == second_segment_id, segment_lane_geometry
    selected_segment_frame_count = controller.property("totalFrames")
    selected_segment_start_frame = controller.property("currentFrame")
    selected_segment_view_start = controller.timelineView.property("visibleStart")
    selected_segment_first_root_x = controller.property("jointPositions")[0][0]
    controller.delete_active_segment()
    app.processEvents()
    delete_clip_disabled_for_last = not items["deleteSegmentButton"].property("enabled")
print(json.dumps({
    "title": items["studioTitle"].property("text"),
    "inputHeights": [items[name].property("height") for name in ("searchEntry", "timeEntry", "frameEntry")],
    "playButtonHeight": items["playButton"].property("height"),
    **viewport_values,
    "datasetStats": dataset_stats_text,
    "visibleMotions": controller.property("totalMotions"),
    "datasetDurationHours": dataset_duration_hours,
    "datasetFrameCount": dataset_frame_count,
    "frameless": frameless,
    "maximizeToggled": maximize_toggled,
    "restoreToggled": restore_toggled,
    "minimizeToggled": minimize_toggled,
    "unboundDatasetSelectEnabled": unbound_dataset_select_enabled,
    "boundDatasetSelectDisabled": bound_dataset_select_disabled,
    "noSelectionCanTrim": no_selection_can_trim,
    "selectionCanTrim": selection_can_trim,
    "interiorFrameCanSplit": interior_frame_can_split,
    "dirtyTitle": dirty_title,
    "inShortcutEnabled": in_shortcut_enabled,
    "selectionOverlayVisible": selection_overlay_visible,
    "inHandleVisible": in_handle_visible,
    "outHandleVisible": out_handle_visible,
    "closePromptShown": close_prompt_shown,
    "inShortcutDisabledForTextFocus": in_shortcut_disabled_for_text_focus,
    "splitSegmentCount": split_segment_count,
    "deleteClipEnabled": delete_clip_enabled,
    "selectedSegmentFrameCount": selected_segment_frame_count,
    "selectedSegmentStartFrame": selected_segment_start_frame,
    "selectedSegmentViewStart": selected_segment_view_start,
    "selectedSegmentFirstRootX": selected_segment_first_root_x,
    "deleteClipDisabledForLast": delete_clip_disabled_for_last,
    "zoomedOutHandleX": zoomed_out_handle_x,
    "expectedZoomedOutHandleX": expected_zoomed_out_handle_x,
}))
"""
    result = subprocess.run(
        [sys.executable, "-c", script],
        check=False,
        capture_output=True,
        text=True,
        env=environment,
        timeout=15,
    )

    assert result.returncode == 0, result.stderr
    assert result.stderr.strip() == "", result.stderr
    values = json.loads(result.stdout)
    assert re.sub(r"<[^>]+>", "", values["title"]) == "Robot Motion Studio"
    assert "<b>R</b>" in values["title"]
    assert all(32 <= height <= 40 for height in values["inputHeights"])
    assert 32 <= values["playButtonHeight"] <= 40
    assert 0.80 <= values["cameraFill"] <= 0.84
    assert values["axisCellCount"] == 1
    assert values["jointRadii"] == [2.8, 1.8]
    assert values["rootTetherWidth"] == 2
    assert values["rootTetherDashLength"] == 4
    assert values["rootTetherBoneIndex"] == 1
    assert values["visibleMotions"] == 1
    assert abs(values["datasetDurationHours"] - 1.0) < 1e-9
    assert values["datasetFrameCount"] == 108000
    assert values["datasetStats"] == "Total: 1.00 h · 108,000 frames"
    assert values["frameless"]
    assert values["maximizeToggled"]
    assert values["restoreToggled"]
    assert values["minimizeToggled"]
    assert not values["unboundDatasetSelectEnabled"]
    assert values["boundDatasetSelectDisabled"]
    assert not values["noSelectionCanTrim"]
    assert values["selectionCanTrim"]
    assert values["interiorFrameCanSplit"]
    assert values["dirtyTitle"].endswith("•")
    assert values["inShortcutEnabled"]
    assert values["selectionOverlayVisible"]
    assert values["inHandleVisible"]
    assert values["outHandleVisible"]
    assert values["closePromptShown"]
    assert values["inShortcutDisabledForTextFocus"]
    assert values["splitSegmentCount"] == 2
    assert values["deleteClipEnabled"]
    assert values["selectedSegmentFrameCount"] == 3
    assert values["selectedSegmentStartFrame"] == 1
    assert values["selectedSegmentViewStart"] == 0
    assert values["selectedSegmentFirstRootX"] == 1.0
    assert values["deleteClipDisabledForLast"]
    assert abs(values["zoomedOutHandleX"] - values["expectedZoomedOutHandleX"]) < 0.1
