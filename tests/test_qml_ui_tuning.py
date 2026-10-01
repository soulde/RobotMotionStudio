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
from PySide6.QtCore import QObject
from PySide6.QtTest import QSignalSpy
from PySide6.QtWidgets import QApplication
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
names = ["studioTitle", "searchEntry", "timeEntry", "frameEntry", "playButton", "skeletonCanvas", "datasetStats"]
items = {name: window.findChild(QObject, name) for name in names}
missing = [name for name, item in items.items() if item is None]
assert not missing, f"missing QML controls: {missing}"
print(json.dumps({
    "title": items["studioTitle"].property("text"),
    "inputHeights": [items[name].property("height") for name in ("searchEntry", "timeEntry", "frameEntry")],
    "playButtonHeight": items["playButton"].property("height"),
    "cameraFill": items["skeletonCanvas"].property("cameraFill"),
    "axisCellCount": items["skeletonCanvas"].property("axisCellCount"),
    "jointRadii": [items["skeletonCanvas"].property("rootJointRadius"), items["skeletonCanvas"].property("jointRadius")],
    "rootTetherWidth": items["skeletonCanvas"].property("rootTetherWidth"),
    "rootTetherDashLength": items["skeletonCanvas"].property("rootTetherDashLength"),
    "rootTetherBoneIndex": items["skeletonCanvas"].property("rootTetherBoneIndex"),
    "datasetStats": items["datasetStats"].property("text"),
    "visibleMotions": controller.property("totalMotions"),
    "datasetDurationHours": controller.property("datasetDurationHours"),
    "datasetFrameCount": controller.property("datasetFrameCount"),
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
