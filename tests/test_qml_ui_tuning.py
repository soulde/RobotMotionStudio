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
from PySide6.QtCore import QObject
from PySide6.QtWidgets import QApplication
from robot_motion_studio.app.bootstrap import create_engine

app = QApplication([])
engine = create_engine()
app.processEvents()
window = engine.rootObjects()[0]
names = ["studioTitle", "searchEntry", "timeEntry", "frameEntry", "playButton", "skeletonCanvas"]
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
    assert re.sub(r"<[^>]+>", "", values["title"]) == "Robot Motion Studio"
    assert "<b>R</b>" in values["title"]
    assert all(32 <= height <= 40 for height in values["inputHeights"])
    assert 32 <= values["playButtonHeight"] <= 40
    assert 0.44 <= values["cameraFill"] <= 0.5
    assert values["axisCellCount"] == 2
    assert values["jointRadii"][0] < 4.5 and values["jointRadii"][1] < 3.2
