from __future__ import annotations

import importlib
import importlib.util
import os
import subprocess
import sys

import numpy as np

from robot_motion_studio.core.models import SkeletonDefinition, SkeletonMotion
from robot_motion_studio.core.retarget import RetargetResult
from robot_motion_studio.viewport.controller import ViewportController
from robot_motion_studio.viewport.retarget_controller import RetargetViewportController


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
        scaled_joint_orientations=np.tile([0.0, 0.0, 0.0, 1.0], (2, 2, 1)),
    )


def test_source_viewport_controller_does_not_publish_retarget_state() -> None:
    viewport = ViewportController()

    assert not hasattr(viewport, "scaledLayer")
    assert not hasattr(viewport, "robotLayer")
    assert not hasattr(viewport, "visibleLayers")
    assert not hasattr(viewport, "viewMode")
    assert not hasattr(viewport, "correspondences")


def test_dedicated_retarget_viewport_samples_only_its_result_layers() -> None:
    module_name = "robot_motion_studio.viewport.retarget_controller"
    assert importlib.util.find_spec(module_name) is not None
    module = importlib.import_module(module_name)
    retarget_view = module.RetargetViewportController()
    source_view = ViewportController()
    skeleton, motion = _source_motion()
    source_view.set_motion(skeleton, motion)

    retarget_view.set_comparison(
        _result(),
        {
            "retargeter": {"ik_match_table": {"root": {"t_body": "knee", "r_body": "base"}}},
            "scaler": {"human_joint_offsets": {"root": [[0.1, 0.2, 0.3], [0, 0, 0, 1]]}},
        },
    )
    retarget_view.set_timeline_frame(11)

    assert retarget_view.visibleLayers == ["scaled", "robot"]
    assert retarget_view.viewMode == "retarget"
    assert retarget_view.timelineFrame == 11
    assert retarget_view.scaledLayer.jointPositions == [[1.0, 0.0, 0.0], [1.0, 1.0, 0.0]]
    assert retarget_view.robotLayer.jointPositions == [[2.0, 0.0, 0.0], [2.0, 0.0, -2.0]]
    assert source_view.jointPositions == [[0.0, 0.0, 0.0], [0.0, 1.0, 0.0]]
    assert retarget_view.correspondences == [
        {
            "humanJoint": "root",
            "sourceIndex": 0,
            "translationRobotIndex": 1,
            "rotationRobotIndex": 0,
        }
    ]
    retarget_view.select_correspondence("root")
    assert retarget_view.selectedHumanJoint == "root"
    assert retarget_view.selectedTransform == [[0.1, 0.2, 0.3], [0, 0, 0, 1]]


def test_robot_and_scaled_layers_follow_the_shared_timeline_frame() -> None:
    skeleton, motion = _source_motion()
    source_view = ViewportController()
    source_view.set_motion(skeleton, motion)
    retarget_view = RetargetViewportController()
    retarget_view.set_comparison(_result(), {})
    retarget_view.set_timeline_frame(11)

    assert source_view.frameIndex == 0
    assert source_view.jointPositions == [[0.0, 0.0, 0.0], [0.0, 1.0, 0.0]]
    assert retarget_view.robotLayer.jointPositions == [[2.0, 0.0, 0.0], [2.0, 0.0, -2.0]]
    assert retarget_view.scaledLayer.jointNames == ["root", "hand"]
    assert retarget_view.scaledLayer.jointPositions == [[1.0, 0.0, 0.0], [1.0, 1.0, 0.0]]
    assert retarget_view.scaledLayer.jointOrientations[0] == [0.0, 0.0, 0.0, 1.0]


def test_retarget_layers_remain_visible_while_next_clip_preview_is_loading() -> None:
    viewport = RetargetViewportController()
    viewport.set_comparison(_result(), {})
    viewport.set_timeline_frame(11)
    previous_robot_pose = viewport.robotLayer.jointPositions
    previous_scaled_pose = viewport.scaledLayer.jointPositions

    viewport.set_timeline_frame(42)

    assert viewport.timelineFrame == 42
    assert viewport.robotLayer.available
    assert viewport.scaledLayer.available
    assert viewport.robotLayer.jointPositions == previous_robot_pose
    assert viewport.scaledLayer.jointPositions == previous_scaled_pose


def test_unchanged_comparison_does_not_rebuild_clip_layers_on_each_playhead_tick() -> None:
    viewport = RetargetViewportController()
    result = _result()
    viewport.set_comparison(result, {})
    previous_motion = viewport.robotLayer._motion
    emitted = []
    viewport.frameChanged.connect(lambda: emitted.append(True))

    viewport.set_comparison(result, {})

    assert viewport.robotLayer._motion is previous_motion
    assert emitted == []


def test_robot_fk_positions_are_converted_from_newton_z_up_to_view_y_up() -> None:
    retarget_view = RetargetViewportController()
    retarget_view.set_comparison(_result(), {})
    retarget_view.set_timeline_frame(11)

    assert retarget_view.robotLayer.jointPositions == [[2.0, 0.0, 0.0], [2.0, 0.0, -2.0]]
    assert retarget_view.scaledLayer.jointPositions == [[1.0, 0.0, 0.0], [1.0, 1.0, 0.0]]


def test_replacing_and_clearing_retarget_result_replaces_both_layers() -> None:
    viewport = RetargetViewportController()
    viewport.set_comparison(_result(), {})
    viewport.set_comparison(_result(offset=5.0), {})
    viewport.set_timeline_frame(10)

    assert viewport.robotLayer.jointPositions[0] == [5.0, 0.0, 0.0]
    assert viewport.scaledLayer.jointPositions[0] == [5.0, 0.0, 0.0]
    viewport.set_comparison(None, {})
    assert viewport.robotLayer.jointPositions == []
    assert viewport.scaledLayer.jointPositions == []


def test_missing_robot_result_falls_back_to_source_view() -> None:
    source_view = ViewportController()
    retarget_view = RetargetViewportController()
    skeleton, motion = _source_motion()
    source_view.set_motion(skeleton, motion)

    assert source_view.jointNames == ["root", "hand"]
    assert retarget_view.visibleLayers == []


def test_retarget_comparison_exposes_scaled_robot_layers_and_valid_correspondence() -> None:
    viewport = RetargetViewportController()
    transform = [[0.1, 0.2, 0.3], [0.0, 0.0, 0.0, 1.0]]

    viewport.set_comparison(
        _result(),
        {
            "retargeter": {
                "ik_match_table": {
                    "root": {
                        "t_body": "knee",
                        "r_body": "base",
                        "t_weight": 4.0,
                        "r_weight": 2.0,
                    }
                }
            },
            "scaler": {"human_joint_offsets": {"root": transform}},
        },
    )
    viewport.set_timeline_frame(10)

    assert viewport.viewMode == "retarget"
    assert viewport.visibleLayers == ["scaled", "robot"]
    assert viewport.correspondences == [
        {
            "humanJoint": "root",
            "sourceIndex": 0,
            "translationRobotIndex": 1,
            "rotationRobotIndex": 0,
        }
    ]
    viewport.select_correspondence("root")
    assert viewport.selectedHumanJoint == "root"
    assert viewport.selectedTransform == transform


def test_retarget_comparison_reports_invalid_mapped_robot_body() -> None:
    viewport = RetargetViewportController()
    viewport.set_comparison(
        _result(),
        {
            "retargeter": {"ik_match_table": {"root": {"t_body": "missing"}}},
            "scaler": {"human_joint_offsets": {"root": [[0, 0, 0], [0, 0, 0, 1]]}},
        },
    )
    viewport.set_timeline_frame(10)

    assert viewport.correspondences == []
    assert "missing" in viewport.correspondenceError


def test_viewport_clamps_source_frame_and_robot_frames_use_exact_timeline_mapping() -> None:
    skeleton, motion = _source_motion()
    viewport = ViewportController()
    viewport.set_motion(skeleton, motion)
    viewport.set_frame(999)

    assert viewport.frameIndex == 1


def test_retarget_viewport_keeps_nearest_pose_outside_loaded_clip() -> None:
    viewport = RetargetViewportController()
    viewport.set_comparison(_result(), {})
    viewport.set_timeline_frame(99)

    assert viewport.timelineFrame == 99
    assert viewport.robotLayer.jointPositions == [[2.0, 0.0, 0.0], [2.0, 0.0, -2.0]]
    assert viewport.scaledLayer.jointPositions == [[1.0, 0.0, 0.0], [1.0, 1.0, 0.0]]


def test_qml_workspace_viewports_bind_to_independent_models() -> None:
    environment = os.environ.copy()
    environment["QT_QPA_PLATFORM"] = "offscreen"
    script = r"""
import os
import numpy as np
from PySide6.QtCore import QObject
from PySide6.QtWidgets import QApplication
from PySide6.QtQuick import QQuickItem
import robot_motion_studio.app.retarget_service as retarget_service
from robot_motion_studio.app.bootstrap import create_engine
from robot_motion_studio.core.retarget import RetargetResult

app = QApplication([])
retarget_service.find_spec = lambda _name: None
engine = create_engine()
controller = engine._app_controller
window = engine.rootObjects()[0]
window.show()
app.processEvents()
window.findChild(QObject, "retargetWorkspaceTab").click()
app.processEvents()
source_view = window.findChild(QQuickItem, "skeletonViewport")
retarget_view = window.findChild(QQuickItem, "retargetSkeletonViewport")
assert source_view is not None and retarget_view is not None
assert source_view.property("viewportModel") == controller.viewport
assert retarget_view.property("viewportModel") == controller.retargetViewport
assert source_view.property("viewportModel") != retarget_view.property("viewportModel")
result = RetargetResult(
    request_id=1, config_revision=0, motion_path="/tmp/walk.bvh", clip_id="clip-1",
    source_frame_indices=(0,), timeline_frame_indices=(0,), joint_names=("base", "link"),
    parent_indices=(-1, 0), joint_values=np.zeros((1, 2, 7)),
    joint_positions=np.array([[[0.0, 0.0, 1.0], [1.0, 0.0, 1.0]]]), sample_rate=30.0,
    scaled_joint_names=("root", "link"), scaled_parent_indices=(-1, 0),
    scaled_joint_positions=np.array([[[0.0, 1.0, 0.0], [1.0, 1.0, 0.0]]]),
    scaled_joint_orientations=np.tile([0.0, 0.0, 0.0, 1.0], (1, 2, 1)),
)
controller.retargetViewport.set_comparison(result, {
    "retargeter": {"ik_match_table": {"root": {"t_body": "base", "r_body": "base"}}},
    "scaler": {"human_joint_offsets": {"root": [[0, 0, 0], [0, 0, 0, 1]]}},
})
controller.retargetViewport.set_timeline_frame(0)
controller.retargetViewport.select_correspondence("root")
app.processEvents()
inspector = window.findChild(QObject, "retargetInspector")
source_layers = source_view.property("visibleLayers")
retarget_layers = retarget_view.property("visibleLayers")
source_layers = source_layers.toVariant() if hasattr(source_layers, "toVariant") else source_layers
retarget_layers = retarget_layers.toVariant() if hasattr(retarget_layers, "toVariant") else retarget_layers
assert source_layers == ["source"]
assert retarget_layers == ["scaled", "robot"]
assert inspector.property("selectedJoint") == "root"
assert retarget_view.findChild(QObject, "scaledSkeletonCanvasLoader").property("active")
assert retarget_view.findChild(QObject, "robotSkeletonCanvasLoader").property("active")
scaled_canvas = retarget_view.findChild(QObject, "scaledSkeletonCanvas")
robot_canvas = retarget_view.findChild(QObject, "robotSkeletonCanvas")
source_canvas = source_view.findChild(QObject, "skeletonCanvas")
assert scaled_canvas.property("boneColor").name() == "#d99a43"
assert scaled_canvas.property("jointColor").name() == "#f3c77e"
assert robot_canvas.property("boneColor").name() == "#9578bd"
assert robot_canvas.property("jointColor").name() == "#cab8e4"
assert source_canvas.property("boneColor").name() == "#73c7ae"
to_variant = lambda value: value.toVariant() if hasattr(value, "toVariant") else value
scaled_tether_start = to_variant(scaled_canvas.property("rootTetherStart"))
scaled_tether_end = to_variant(scaled_canvas.property("rootTetherEnd"))
robot_tether_start = to_variant(robot_canvas.property("rootTetherStart"))
robot_tether_end = to_variant(robot_canvas.property("rootTetherEnd"))
scaled_solid_bones = to_variant(scaled_canvas.property("solidBoneEdges"))
robot_solid_bones = to_variant(robot_canvas.property("solidBoneEdges"))
assert scaled_tether_start == [0.0, 0.0, 0.0]
assert scaled_tether_end == [0.0, 1.0, 0.0]
assert robot_tether_start == [0.0, 0.0, 0.0]
assert robot_tether_end == [0.0, 1.0, 0.0]
assert scaled_solid_bones == [[0, 1]]
assert robot_solid_bones == [[0, 1]]
overlay = retarget_view.findChild(QObject, "retargetManipulatorCanvas")
assert overlay.property("sourceMarkerColor").name() == "#f1b75a"
assert overlay.property("robotMarkerColor").name() == "#aa8bcf"

source_view.setProperty("cameraZoom", 1.4)
retarget_view.setProperty("cameraZoom", 1.8)
controller.viewport.reset_camera()
app.processEvents()
assert source_view.property("cameraZoom") == 1.0
assert retarget_view.property("cameraZoom") == 1.8
controller.retargetViewport.reset_camera()
app.processEvents()
assert source_view.property("cameraZoom") == 1.0
assert retarget_view.property("cameraZoom") == 1.0
controller.shutdown()
print("independent workspace view models")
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
    assert result.stdout.strip() == "independent workspace view models"


def test_qml_retarget_gizmo_uses_the_independent_comparison_viewport() -> None:
    environment = os.environ.copy()
    environment["QT_QPA_PLATFORM"] = "offscreen"
    script = r"""
import json
import math
import numpy as np
from PySide6.QtCore import QObject, QPoint, QPointF, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from PySide6.QtQuick import QQuickItem
import robot_motion_studio.app.retarget_service as retarget_service
from robot_motion_studio.app.bootstrap import create_engine
from robot_motion_studio.core.models import SkeletonDefinition, SkeletonMotion
from robot_motion_studio.core.retarget import RetargetResult

app = QApplication([])
retarget_service.find_spec = lambda _name: None
engine = create_engine()
controller = engine._app_controller
window = engine.rootObjects()[0]
window.show()
app.processEvents()
source_view = controller.viewport
viewport = controller.retargetViewport
viewport.set_comparison(RetargetResult(
    request_id=1, config_revision=0, motion_path="/tmp/a.bvh", clip_id="clip-a",
    source_frame_indices=(1,), timeline_frame_indices=(5,), joint_names=("root",),
    parent_indices=(-1,), joint_values=np.zeros((1, 1, 7)),
    joint_positions=np.zeros((1, 1, 3)), sample_rate=30.0,
    scaled_joint_names=("root",), scaled_parent_indices=(-1,),
        scaled_joint_positions=np.zeros((1, 1, 3)),
    scaled_joint_orientations=np.array([[[0.0, 0.0, 0.0, 1.0]]])), {})
viewport.set_timeline_frame(5)
app.processEvents()
source_viewport = window.findChild(QQuickItem, "skeletonViewport")
assert source_viewport is not None
source_loader = source_viewport.findChild(QObject, "sourceSkeletonCanvasLoader")
assert source_loader is not None and source_loader.property("active")
assert source_viewport.findChild(QObject, "scaledSkeletonCanvasLoader").property("active") is False
assert source_viewport.findChild(QObject, "robotSkeletonCanvasLoader").property("active") is False
retarget_tab = window.findChild(QObject, "retargetWorkspaceTab")
retarget_tab.click()
app.processEvents()
assert controller.retargetWorkspaceActive
source_positions = np.array([[[0.0, 0.0, 0.0], [0.0, 581.0, 0.0]]])
source_rotations = np.zeros((1, 2, 4))
source_rotations[..., 3] = 1.0
source_view.set_motion(
    SkeletonDefinition(["root", "hand"], np.array([-1, 0]), source_positions[0]),
    SkeletonMotion(30.0, source_positions, source_rotations, source_positions, source_rotations))
comparison_result = RetargetResult(
    request_id=2, config_revision=0, motion_path="/tmp/a.bvh", clip_id="clip-a",
    source_frame_indices=(1,), timeline_frame_indices=(5,), joint_names=("root", "knee"),
    parent_indices=(-1, 0), joint_values=np.zeros((1, 2, 7)),
    joint_positions=np.array([[[0.0, 0.0, 0.0], [0.0, 1.0, 0.0]]]), sample_rate=30.0,
    scaled_joint_names=("root", "knee"), scaled_parent_indices=(-1, 0),
    scaled_joint_positions=np.array([[[0.0, 0.0, 0.0], [0.0, 1.0, 0.0]]]),
    scaled_joint_orientations=np.tile([0.0, 0.0, math.sqrt(0.5), math.sqrt(0.5)], (1, 2, 1)))
viewport.set_comparison(comparison_result, {
    "retargeter": {"ik_match_table": {"root": {"t_body": "root", "r_body": "root"}}},
    "scaler": {"human_joint_offsets": {"root": [[0, 0, 0], [0, 0, math.sqrt(0.5), math.sqrt(0.5)]]}}
})
viewport.set_timeline_frame(5)
viewport.select_correspondence("root")
app.processEvents()
retarget_view = window.findChild(QQuickItem, "retargetSkeletonViewport")
assert abs(retarget_view.property("overlaySceneSpan") - 1.0) < 1e-6, (
    retarget_view.property("overlaySceneSpan"), viewport.sceneSpan)
manipulator = retarget_view.findChild(QObject, "retargetManipulatorCanvas")
mouse_area = retarget_view.findChild(QObject, "retargetManipulatorMouseArea")
assert manipulator is not None and manipulator.property("visible"), (
    controller.retargetWorkspaceActive, viewport.viewMode,
    window.findChild(QObject, "centerWorkspaceTabs").property("currentIndex"),
    window.findChild(QObject, "retargetSkeletonViewport").property("visible"))
assert mouse_area is not None and mouse_area.property("enabled")
assert controller.retargetViewport.selectedHumanJoint == "root"
local_center = retarget_view.projectRetargetPoint([0.0, 0.0, 0.0]).toVariant()
scene_center = retarget_view.mapToScene(QPointF(local_center[0], local_center[1]))
QTest.mouseClick(window, Qt.LeftButton, Qt.NoModifier,
                 QPoint(round(scene_center.x()), round(scene_center.y())))
app.processEvents()
assert controller.retargetViewport.selectedHumanJoint == "root"
axis = retarget_view.gizmoWorldAxis(0).toVariant()
assert abs(axis[0]) < 1e-6 and abs(axis[1] - 1.0) < 1e-6, axis
ring_point = retarget_view.gizmoRingPoint(0, [0.0, 0.0, 0.0], 0.0, 0.1).toVariant()
assert abs(ring_point[0] + 0.1) < 1e-6 and abs(ring_point[1]) < 1e-6, ring_point
initial_transform = viewport.selectedTransform
preview_transform = [initial_transform[0], [0.0, 0.0, 1.0, 0.0]]
retarget_view.setProperty("gizmoTransform", preview_transform)
rotated_axis = retarget_view.gizmoWorldAxis(0).toVariant()
assert abs(rotated_axis[1] - axis[1]) > 0.1, rotated_axis
viewport.set_comparison(comparison_result, {
    "retargeter": {"ik_match_table": {"root": {"t_body": "root", "r_body": "root"}}},
    "scaler": {"human_joint_offsets": {"root": [[0, 0, 0], [0, 0, math.sqrt(0.5), math.sqrt(0.5)]]}}
})
app.processEvents()
assert retarget_view.property("gizmoTransform")[1][2] == 1.0
retarget_view.setProperty("gizmoTransform", initial_transform)
axis_length = max(0.15, retarget_view.property("overlaySceneSpan") * 0.14)
tip_local = retarget_view.projectRetargetPoint([axis[i] * axis_length for i in range(3)]).toVariant()
tip_scene = retarget_view.mapToScene(QPointF(tip_local[0], tip_local[1]))
tip = QPoint(round(tip_scene.x()), round(tip_scene.y()))
pivot_local = retarget_view.projectRetargetPoint([0.0, 0.0, 0.0]).toVariant()
pivot_scene = retarget_view.mapToScene(QPointF(pivot_local[0], pivot_local[1]))
delta = QPoint(round((tip_scene.x() - pivot_scene.x()) * 0.3),
               round((tip_scene.y() - pivot_scene.y()) * 0.3))
QTest.mousePress(window, Qt.LeftButton, Qt.NoModifier, tip)
QTest.mouseMove(window, tip + delta, 20)
QTest.mouseRelease(window, Qt.LeftButton, Qt.NoModifier, tip + delta)
app.processEvents()
offset = controller.retargetService.config["scaler"]["human_joint_offsets"]["root"]
assert abs(offset[0][0]) > 0.01 and abs(offset[0][1]) < 1e-6, offset
rotation_before = offset[1]
print(json.dumps({"retargetLayers": viewport.visibleLayers}))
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


def test_retarget_overlay_repaints_when_camera_resets() -> None:
    environment = os.environ.copy()
    environment["QT_QPA_PLATFORM"] = "offscreen"
    script = r"""
from PySide6.QtCore import QObject
from PySide6.QtWidgets import QApplication
from PySide6.QtQuick import QQuickItem
from PySide6.QtTest import QSignalSpy, QTest
import robot_motion_studio.app.retarget_service as retarget_service
from robot_motion_studio.app.bootstrap import create_engine

app = QApplication([])
retarget_service.find_spec = lambda _name: None
engine = create_engine()
window = engine.rootObjects()[0]
window.show()
app.processEvents()
window.findChild(QObject, "retargetWorkspaceTab").click()
app.processEvents()
view = window.findChild(QQuickItem, "retargetSkeletonViewport")
overlay = view.findChild(QObject, "retargetManipulatorCanvas")
assert overlay is not None and overlay.property("available")
spy = QSignalSpy(overlay.painted)
view.setProperty("cameraZoom", 1.5)
view.resetCamera()
QTest.qWait(50)
assert spy.count() > 0, "camera reset did not repaint the retarget overlay"
engine._app_controller.shutdown()
print("retarget overlay repainted")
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
    assert result.stdout.strip() == "retarget overlay repainted"
