from __future__ import annotations

import os
import subprocess
import sys

import numpy as np
import pytest

from robot_motion_studio.core.models import SkeletonDefinition, SkeletonMotion
from robot_motion_studio.core.retarget import RetargetResult
from robot_motion_studio.viewport.controller import ViewportController


def _source_motion() -> tuple[SkeletonDefinition, SkeletonMotion]:
    skeleton = SkeletonDefinition(
        joint_names=["root", "hand"],
        parents=np.array([-1, 0]),
        rest_offsets=np.array([[0.0, 0.0, 0.0], [0.0, 1.0, 0.0]]),
    )
    positions = np.array(
        [
            [[0.0, 0.0, 0.0], [0.0, 1.0, 0.0]],
            [[1.0, 0.0, 0.0], [1.0, 2.0, 0.0]],
        ]
    )
    rotations = np.zeros((2, 2, 4))
    rotations[..., 3] = 1.0
    return skeleton, SkeletonMotion(30.0, positions, rotations, positions, rotations)


def _result(offset: float = 0.0) -> RetargetResult:
    robot = np.array(
        [
            [[offset, 0.0, 0.0], [offset, 1.0, 0.0]],
            [[offset + 2.0, 0.0, 0.0], [offset + 2.0, 2.0, 0.0]],
        ]
    )
    scaled = np.array(
        [
            [[offset, 0.0, 0.0], [offset, 0.5, 0.0]],
            [[offset + 1.0, 0.0, 0.0], [offset + 1.0, 1.0, 0.0]],
        ]
    )
    return RetargetResult(
        request_id=1,
        config_revision=0,
        motion_path="/data/walk.bvh",
        clip_id="clip-a",
        source_frame_indices=(4, 5),
        timeline_frame_indices=(10, 11),
        joint_names=("base", "knee"),
        parent_indices=(-1, 0),
        joint_values=np.zeros((2, 2, 7)),
        joint_positions=robot,
        sample_rate=30.0,
        scaled_joint_names=("root", "hand"),
        scaled_parent_indices=(-1, 0),
        scaled_joint_positions=scaled,
    )


def test_robot_and_scaled_layers_follow_the_shared_timeline_frame() -> None:
    skeleton, motion = _source_motion()
    viewport = ViewportController()
    viewport.set_motion(skeleton, motion)
    viewport.set_retarget_result(_result())
    viewport.set_frame(1)
    viewport.set_timeline_frame(11)

    assert viewport.frameIndex == 1
    assert viewport.jointPositions == [[1.0, 0.0, 0.0], [1.0, 2.0, 0.0]]
    assert viewport.robotLayer.jointPositions == [[2.0, 0.0, 0.0], [2.0, 2.0, 0.0]]
    assert viewport.scaledLayer.jointNames == ["root", "hand"]
    assert viewport.scaledLayer.jointPositions == [[1.0, 0.0, 0.0], [1.0, 1.0, 0.0]]


def test_replacing_and_clearing_retarget_result_replaces_both_layers() -> None:
    viewport = ViewportController()
    viewport.set_retarget_result(_result())
    viewport.set_retarget_result(_result(offset=5.0))
    viewport.set_timeline_frame(10)

    assert viewport.robotLayer.jointPositions[0] == [5.0, 0.0, 0.0]
    assert viewport.scaledLayer.jointPositions[0] == [5.0, 0.0, 0.0]
    viewport.set_retarget_result(None)
    assert viewport.robotLayer.jointPositions == []
    assert viewport.scaledLayer.jointPositions == []


def test_missing_robot_result_falls_back_to_source_view() -> None:
    viewport = ViewportController()

    for mode in ("scaled", "robot", "overlay", "side_by_side"):
        viewport.set_view_mode(mode)
        assert viewport.visibleLayers == ["source"]


@pytest.mark.parametrize(
    ("mode", "expected"),
    [
        ("source", ["source"]),
        ("scaled", ["scaled"]),
        ("robot", ["robot"]),
        ("overlay", ["source", "robot"]),
        ("side_by_side", ["source", "robot"]),
    ],
)
def test_view_mode_selects_expected_skeleton_layers(mode: str, expected: list[str]) -> None:
    viewport = ViewportController()
    viewport.set_retarget_result(_result())
    viewport.set_timeline_frame(10)

    viewport.set_view_mode(mode)

    assert viewport.visibleLayers == expected


def test_viewport_clamps_source_frame_and_robot_frames_use_exact_timeline_mapping() -> None:
    skeleton, motion = _source_motion()
    viewport = ViewportController()
    viewport.set_motion(skeleton, motion)
    viewport.set_retarget_result(_result())
    viewport.set_frame(999)
    viewport.set_timeline_frame(99)

    assert viewport.frameIndex == 1
    assert viewport.robotLayer.jointPositions == []
    assert viewport.scaledLayer.jointPositions == []


def test_qml_loaders_reuse_the_native_canvas_for_overlay_and_side_by_side() -> None:
    environment = os.environ.copy()
    environment["QT_QPA_PLATFORM"] = "offscreen"
    script = r"""
import json
import numpy as np
from PySide6.QtCore import QObject
from PySide6.QtWidgets import QApplication
from robot_motion_studio.app.bootstrap import create_engine
from robot_motion_studio.core.retarget import RetargetResult

app = QApplication([])
engine = create_engine()
controller = engine._app_controller
window = engine.rootObjects()[0]
window.show()
app.processEvents()
viewport = controller.viewport
viewport.set_retarget_result(RetargetResult(
    request_id=1, config_revision=0, motion_path="/tmp/a.bvh", clip_id="clip-a",
    source_frame_indices=(1,), timeline_frame_indices=(5,), joint_names=("root",),
    parent_indices=(-1,), joint_values=np.zeros((1, 1, 7)),
    joint_positions=np.zeros((1, 1, 3)), sample_rate=30.0,
    scaled_joint_names=("root",), scaled_parent_indices=(-1,),
    scaled_joint_positions=np.ones((1, 1, 3))))
viewport.set_timeline_frame(5)
viewport.set_view_mode("side_by_side")
app.processEvents()
names = ("sourceSkeletonCanvasLoader", "robotSkeletonCanvasLoader", "scaledSkeletonCanvasLoader")
loaders = {name: window.findChild(QObject, name) for name in names}
assert all(loaders.values())
assert loaders[names[0]].property("active")
assert loaders[names[1]].property("active"), (
    controller.viewport.visibleLayers,
    controller.viewport.robotLayer.available,
    loaders[names[1]].property("layerModel"),
    loaders[names[1]].property("active"),
)
assert not loaders[names[2]].property("active")
source = window.findChild(QObject, "skeletonCanvas")
robot = window.findChild(QObject, "robotSkeletonCanvas")
assert source is not None and robot is not None
assert abs(source.property("width") - robot.property("width")) < 1
widths = [source.property("width"), robot.property("width")]
viewport.set_view_mode("scaled")
app.processEvents()
assert loaders[names[2]].property("active")
assert not loaders[names[0]].property("active")
print(json.dumps({"sourceWidth": widths[0], "robotWidth": widths[1]}))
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
    assert result.stderr.strip() == "", result.stderr
