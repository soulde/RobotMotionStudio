from __future__ import annotations

import json
import os
import subprocess
import sys


def test_qml_unified_timeline_clip_tags_and_shortcuts() -> None:
    environment = os.environ.copy()
    environment["QT_QPA_PLATFORM"] = "offscreen"
    script = r"""
import json
import tempfile
from pathlib import Path
from PySide6.QtCore import QObject, QPoint, Qt
from PySide6.QtTest import QSignalSpy
from PySide6.QtTest import QTest
from PySide6.QtQuick import QQuickItem
from PySide6.QtWidgets import QApplication
from robot_motion_studio.app.bootstrap import create_engine

app = QApplication([])
engine = create_engine()
controller = engine._app_controller
window = engine.rootObjects()[0]
window.show()
app.processEvents()
with tempfile.TemporaryDirectory() as temporary_directory:
    dataset = Path(temporary_directory)
    (dataset / "walk.bvh").write_text(
        "HIERARCHY\nROOT Hips {\n OFFSET 0 0 0\n CHANNELS 1 Xposition\n}\n"
        "MOTION\nFrames: 3\nFrame Time: 0.1\n0\n1\n2\n", encoding="utf-8")
    scanned = QSignalSpy(controller.datasetScanned)
    controller.set_dataset_root(str(dataset))
    assert scanned.wait(5000)
    loaded = QSignalSpy(controller.motionLoaded)
    controller.load_motion(0)
    assert loaded.wait(5000)

names = ["addTagButton", "previousTagButton", "nextTagButton", "splitButton",
         "deleteClipButton", "exportClipButton", "fitTimelineButton", "fitClipButton",
         "timelineTrack", "trimLeftShortcut", "trimRightShortcut",
         "trimToSelectionShortcut", "deleteRangeShortcut"]
items = {name: window.findChild(QObject, name) for name in names}
assert not [name for name, item in items.items() if item is None]
assert window.findChild(QObject, "segmentSelector") is None
assert window.findChild(QObject, "clipLane") is None
assert window.findChild(QObject, "activeTagRange") is None
assert window.findChild(QObject, "trimLeftButton") is None
assert window.findChild(QObject, "deleteRangeButton") is None
assert not [item for item in window.findChildren(QObject)
            if str(item.property("text")).startswith("Selected:")]
assert controller.projectName == "New Project"
close_button = window.findChild(QObject, "closeWindowButton")
assert close_button is not None
speed_combo_box = window.findChild(QObject, "speedComboBox")
assert speed_combo_box is not None
choose_dataset_button = window.findChild(QObject, "chooseDatasetButton")
play_button = window.findChild(QObject, "playButton")
assert choose_dataset_button is not None and play_button is not None
close_icon = window.findChild(QQuickItem, "closeIcon")
assert close_icon is not None
close_icon_size = [close_icon.width(), close_icon.height()]
close_icon_slash = window.findChild(QQuickItem, "closeIconSlashA")
assert close_icon_slash is not None
close_icon_slash_size = [close_icon_slash.width(), close_icon_slash.height()]
minimize_icon = window.findChild(QQuickItem, "minimizeIcon")
minimize_stroke = window.findChild(QQuickItem, "minimizeStroke")
maximize_icon = window.findChild(QQuickItem, "maximizeIcon")
maximize_outline = window.findChild(QQuickItem, "maximizeOutline")
restore_icon = window.findChild(QQuickItem, "restoreIcon")
restore_back = window.findChild(QQuickItem, "restoreBack")
restore_front = window.findChild(QQuickItem, "restoreFront")
assert all((minimize_icon, minimize_stroke, maximize_icon, maximize_outline,
            restore_icon, restore_back, restore_front))
window_button_icons = (minimize_icon, maximize_icon, restore_icon, close_icon)
window_button_icon_sizes = [[icon.width(), icon.height()] for icon in window_button_icons]
window_button_texts = [
    str(window.findChild(QObject, object_name).property("text"))
    for object_name in (
        "minimizeWindowButton", "maximizeWindowButton", "closeWindowButton"
    )
]
maximize_button = window.findChild(QObject, "maximizeWindowButton")
minimize_button = window.findChild(QObject, "minimizeWindowButton")
close_button_size = [close_button.property("width"), close_button.property("height")]
peer_button_sizes = [
    [button.property("width"), button.property("height")]
    for button in (maximize_button, minimize_button)
]
window_button_sizes = [close_button_size, *peer_button_sizes]
maximize_icon_states = [
    [maximize_icon.property("visible"), restore_icon.property("visible")]
]
window.showMaximized()
app.processEvents()
maximize_icon_states.append(
    [maximize_icon.property("visible"), restore_icon.property("visible")]
)
window.showNormal()
app.processEvents()

controller.seek_frame(1)
items["addTagButton"].click()
controller.seek_frame(0)
app.processEvents()
tag_added = controller._active_edit_state.clips[0].tags == (1,)
tag_marker_canvas = window.findChild(QQuickItem, "tagMarkerCanvas")
assert tag_marker_canvas is not None
tag_marker_count = tag_marker_canvas.property("markerCount")
next_tag_enabled = items["nextTagButton"].property("enabled")
items["nextTagButton"].click()
next_tag_seek = controller.currentFrame == 1
controller.seek_frame(1)
controller.split_at_playhead()
app.processEvents()
clip_count = len(controller.clips)
shortcut_enabled_without_text = items["deleteRangeShortcut"].property("enabled")
items["trimLeftShortcut"].setProperty("enabled", True)
QMetaObject = __import__("PySide6.QtCore", fromlist=["QMetaObject"]).QMetaObject
QMetaObject.invokeMethod(window.findChild(QObject, "frameEntry"), "forceActiveFocus")
app.processEvents()
shortcut_disabled_for_text = not items["trimLeftShortcut"].property("enabled")

export_dialog = window.findChild(QObject, "exportClipDialog")
assert export_dialog is not None
items["exportClipButton"].click()
app.processEvents()
export_folder = export_dialog.property("currentFolder").toLocalFile()
export_file = export_dialog.property("selectedFile").toLocalFile()
export_dialog.close()
items["fitTimelineButton"].click()
app.processEvents()
track = window.findChild(QQuickItem, "timelineTrack")
assert track is not None and track.width() > 0
assert track.property("clipBlockCount") == 2
first_clip_center = track.mapToScene(__import__("PySide6.QtCore", fromlist=["QPointF"]).QPointF(track.width() * 0.1, 32))
QTest.mouseClick(window, Qt.LeftButton, pos=QPoint(round(first_clip_center.x()), round(first_clip_center.y())))
app.processEvents()
clicked_clip_id = controller.selectedClipId
items["fitClipButton"].click()
app.processEvents()
fit_clip_start = controller.timelineView.visibleStart

print(json.dumps({
    "title": window.property("title"),
    "closeIconSize": close_icon_size,
    "closeIconSlashSize": close_icon_slash_size,
    "minimizeStrokeSize": [minimize_stroke.width(), minimize_stroke.height()],
    "maximizeOutlineSize": [maximize_outline.width(), maximize_outline.height()],
    "restoreBackSize": [restore_back.width(), restore_back.height()],
    "restoreFrontSize": [restore_front.width(), restore_front.height()],
    "windowButtonIconSizes": window_button_icon_sizes,
    "windowButtonTexts": window_button_texts,
    "windowButtonSizes": window_button_sizes,
    "maximizeIconStates": maximize_icon_states,
    "closeButtonSize": close_button_size,
    "peerButtonSizes": peer_button_sizes,
    "inputHeights": [window.findChild(QObject, name).property("height")
                     for name in ("searchEntry", "timeEntry", "frameEntry")]
                    + [speed_combo_box.property("height")],
    "actionButtonHeights": [choose_dataset_button.property("height"),
                            play_button.property("height")],
    "tagAdded": tag_added,
    "tagMarkerCount": tag_marker_count,
    "nextTagEnabled": next_tag_enabled,
    "nextTagSeek": next_tag_seek,
    "clipCount": clip_count,
    "exportFolder": export_folder,
    "exportFile": export_file,
    "expectedDataset": str(dataset),
    "clickedClipId": clicked_clip_id,
    "fitClipStart": fit_clip_start,
    "shortcutDisabledForText": shortcut_disabled_for_text,
    "shortcutsEnabledWithoutText": shortcut_enabled_without_text,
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
    values = json.loads(result.stdout)
    assert values["title"] == "Robot Motion Studio"
    assert values["closeIconSize"] == [12, 14]
    assert values["closeIconSlashSize"] == [2, 18]
    assert values["minimizeStrokeSize"] == [12, 2]
    assert values["maximizeOutlineSize"] == [12, 12]
    assert values["restoreBackSize"] == [11, 10]
    assert values["restoreFrontSize"] == [11, 10]
    assert values["windowButtonIconSizes"] == [[12, 14]] * 4
    assert values["windowButtonTexts"] == ["", "", ""]
    assert values["windowButtonSizes"][0] == values["windowButtonSizes"][1]
    assert values["windowButtonSizes"][1] == values["windowButtonSizes"][2]
    assert values["maximizeIconStates"] == [[True, False], [False, True]]
    assert all(
        values["closeButtonSize"][dimension]
        <= max(button[dimension] for button in values["peerButtonSizes"])
        for dimension in (0, 1)
    ), values
    assert values["inputHeights"] == [34, 34, 34, 34]
    assert values["actionButtonHeights"] == [38, 38]
    assert values["tagAdded"]
    assert values["tagMarkerCount"] == 1
    assert values["nextTagEnabled"]
    assert values["nextTagSeek"]
    assert values["clipCount"] == 2
    assert values["exportFolder"] == values["expectedDataset"]
    assert values["exportFile"] == values["expectedDataset"] + "/walk_clip_2.bvh"
    assert values["clickedClipId"] == "clip-1"
    assert values["fitClipStart"] == 0.0
    assert values["shortcutDisabledForText"]
    assert values["shortcutsEnabledWithoutText"]


def test_retarget_workspace_tabs_controls_feedback_and_project_isolation() -> None:
    environment = os.environ.copy()
    environment["QT_QPA_PLATFORM"] = "offscreen"
    script = r"""
import json
import tempfile
from pathlib import Path
from PySide6.QtCore import QObject, QSettings
from PySide6.QtWidgets import QApplication
import robot_motion_studio.app.retarget_service as retarget_service
from robot_motion_studio.app.bootstrap import create_engine
from robot_motion_studio.app.retarget_preferences import RetargetPreferences

app = QApplication([])
retarget_service.find_spec = lambda _name: None
engine = create_engine()
controller = engine._app_controller
service = controller.retargetService
settings = QSettings(
    str(Path(tempfile.gettempdir()) / "rms-retarget-qml-test.ini"),
    QSettings.Format.IniFormat,
)
settings.clear()
service._preferences = RetargetPreferences(settings)
window = engine.rootObjects()[0]
window.show()
app.processEvents()
before_dirty = controller.projectDirty
tabs = window.findChild(QObject, "centerWorkspaceTabs")
retarget_tab = window.findChild(QObject, "retargetWorkspaceTab")
assert tabs is not None and retarget_tab is not None
retarget_tab.click()
app.processEvents()
assert controller.retargetWorkspaceActive
assert window.findChild(QObject, "retargetInspectorDrawer") is None
objects = {name: window.findChild(QObject, name) for name in (
    "retargetInspector", "retargetTargetCombo", "retargetInspectorTabs",
    "importRobotPackageButton", "robotPackageFolderDialog",
    "saveRetargetConfigButton", "retargetScaleRatioField", "retargetCorrespondenceCombo",
    "retargetIterationsSpinBox", "fitCurrentRetargetButton",
    "retargetClipButton", "retargetStatusLabel", "retargetStalePreviewLabel",
    "retargetUnavailableLabel",
    "retargetSkeletonViewport", "retargetManipulatorCanvas", "retargetManipulatorMouseArea",
    "nextFrameButton",
)}
assert not [name for name, item in objects.items() if item is None]
assert objects["retargetUnavailableLabel"].property("visible")
assert not objects["retargetStalePreviewLabel"].property("visible")
assert "uv sync --extra retarget" in objects["retargetUnavailableLabel"].property("text")
assert not objects["fitCurrentRetargetButton"].property("enabled")
assert not objects["retargetClipButton"].property("enabled")
assert objects["nextFrameButton"].property("enabled")

# Config preferences belong to the user settings, not the current RMS project.
service._target_defaults[service.target] = {
    "retargeter": {"ik_iterations": 24},
    "scaler": {"human_scale_ratio": 1.0},
}
service._config = service._target_defaults[service.target].copy()
controller.set_retarget_config_value("retargeter.ik_iterations", 32)
assert controller.projectDirty == before_dirty

service._available = True
service._busy = True
service._status = "running"
service.stateChanged.emit()
app.processEvents()
assert objects["retargetStatusLabel"].property("text") == "Retargeting current frame…", (
    service.busy, service.status, objects["retargetStatusLabel"].property("text"))
assert not objects["fitCurrentRetargetButton"].property("enabled")
service._busy = False
service._error = "solver configuration failed"
service._status = "failed"
service.errorChanged.emit()
service.stateChanged.emit()
app.processEvents()
error_label = window.findChild(QObject, "retargetErrorLabel")
assert error_label is not None and error_label.property("visible")
assert error_label.property("text") == "solver configuration failed"
assert controller.projectDirty == before_dirty
print(json.dumps({"projectDirty": controller.projectDirty, "viewMode": controller.retargetViewport.viewMode}))
settings.clear()
controller.shutdown()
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
    values = json.loads(result.stdout)
    assert values["viewMode"] == "retarget"


def test_project_dialog_converts_qml_file_urls_to_local_paths() -> None:
    environment = os.environ.copy()
    environment["QT_QPA_PLATFORM"] = "offscreen"
    script = r"""
from PySide6.QtCore import Q_ARG, QMetaObject, Q_RETURN_ARG, Qt, QObject
from PySide6.QtWidgets import QApplication
from robot_motion_studio.app.bootstrap import create_engine

app = QApplication([])
engine = create_engine()
window = engine.rootObjects()[0]
title_bar = window.findChild(QObject, "projectTitleBar")
assert title_bar is not None
converted = QMetaObject.invokeMethod(
    title_bar,
    "localFilePath",
    Qt.DirectConnection,
    Q_RETURN_ARG("QVariant"),
    Q_ARG("QVariant", "file:///home/jvwei/motion%20测试.bvh"),
)
assert converted == "/home/jvwei/motion 测试.bvh", converted
"""
    result = subprocess.run(
        [sys.executable, "-c", script],
        capture_output=True,
        check=False,
        env=environment,
        text=True,
        timeout=15,
    )

    assert result.returncode == 0, result.stderr
