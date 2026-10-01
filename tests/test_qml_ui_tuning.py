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
         "clipLane", "timelineTrack", "trimLeftShortcut", "trimRightShortcut",
         "trimToSelectionShortcut", "deleteRangeShortcut"]
items = {name: window.findChild(QObject, name) for name in names}
assert not [name for name, item in items.items() if item is None]
assert window.findChild(QObject, "segmentSelector") is None
assert window.findChild(QObject, "trimLeftButton") is None
assert window.findChild(QObject, "deleteRangeButton") is None
assert controller.projectName == "New Project"

controller.seek_frame(1)
items["addTagButton"].click()
controller.seek_frame(0)
app.processEvents()
tag_added = controller._active_edit_state.clips[0].tags == (1,)
next_tag_enabled = items["nextTagButton"].property("enabled")
items["nextTagButton"].click()
next_tag_seek = controller.currentFrame == 1
controller.seek_frame(1)
controller.split_at_playhead()
app.processEvents()
clip_count = len(controller.clips)
items["fitTimelineButton"].click()
app.processEvents()
lane = window.findChild(QQuickItem, "clipLane")
assert lane is not None and lane.width() > 0
first_clip_center = lane.mapToScene(__import__("PySide6.QtCore", fromlist=["QPointF"]).QPointF(lane.width() * 0.1, lane.height() / 2))
QTest.mouseClick(window, Qt.LeftButton, pos=QPoint(round(first_clip_center.x()), round(first_clip_center.y())))
app.processEvents()
clicked_clip_id = controller.selectedClipId
items["fitClipButton"].click()
app.processEvents()
fit_clip_start = controller.timelineView.visibleStart
shortcut_enabled_without_text = items["deleteRangeShortcut"].property("enabled")

items["trimLeftShortcut"].setProperty("enabled", True)
QMetaObject = __import__("PySide6.QtCore", fromlist=["QMetaObject"]).QMetaObject
QMetaObject.invokeMethod(window.findChild(QObject, "frameEntry"), "forceActiveFocus")
app.processEvents()
shortcut_disabled_for_text = not items["trimLeftShortcut"].property("enabled")

print(json.dumps({
    "title": window.property("title"),
    "inputHeights": [window.findChild(QObject, name).property("height")
                     for name in ("searchEntry", "timeEntry", "frameEntry")],
    "tagAdded": tag_added,
    "nextTagEnabled": next_tag_enabled,
    "nextTagSeek": next_tag_seek,
    "clipCount": clip_count,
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
    assert all(32 <= height <= 40 for height in values["inputHeights"])
    assert values["tagAdded"]
    assert values["nextTagEnabled"]
    assert values["nextTagSeek"]
    assert values["clipCount"] == 2
    assert values["clickedClipId"] == "clip-1"
    assert values["fitClipStart"] == 0.0
    assert values["shortcutDisabledForText"]
    assert values["shortcutsEnabledWithoutText"]
