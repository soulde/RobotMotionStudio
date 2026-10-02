from __future__ import annotations

import numpy as np

from robot_motion_studio.core.models import SkeletonDefinition, SkeletonMotion
from robot_motion_studio.viewport.controller import ViewportController


def test_viewport_controller_maps_clamped_frame_to_skeleton_data() -> None:
    skeleton = SkeletonDefinition(
        joint_names=["root", "hand"],
        parents=np.array([-1, 0]),
        rest_offsets=np.array([[0.0, 0.0, 0.0], [0.0, 1.0, 0.0]]),
    )
    positions = np.array(
        [
            [[0.0, 0.0, 0.0], [0.0, 1.0, 0.0]],
            [[2.0, 0.0, 0.0], [2.0, 3.0, 0.0]],
        ]
    )
    rotations = np.zeros((2, 2, 4))
    rotations[..., 3] = 1.0
    motion = SkeletonMotion(30.0, positions, rotations, positions, rotations)
    viewport = ViewportController()

    viewport.set_motion(skeleton, motion)
    scene_span = viewport.sceneSpan
    viewport.set_frame(100)

    assert viewport.frameIndex == 1
    assert viewport.jointNames == ["root", "hand"]
    assert viewport.jointParents == [-1, 0]
    assert viewport.jointPositions == [[2.0, 0.0, 0.0], [2.0, 3.0, 0.0]]
    assert viewport.sceneSpan == scene_span == 3.0
    assert viewport.viewMode == "source"
    assert viewport.visibleLayers == ["source"]
    assert viewport.robotLayer.jointPositions == []
