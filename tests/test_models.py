from __future__ import annotations

import numpy as np
import pytest

from robot_motion_studio.core.models import (
    MotionInfo,
    PlaybackState,
    SkeletonDefinition,
    SkeletonMotion,
)


def test_motion_info_rejects_non_positive_fps(tmp_path) -> None:
    with pytest.raises(ValueError, match="fps"):
        MotionInfo(tmp_path / "walk.bvh", "walk", "walk.bvh", 10, 0.0, 10.0)


def test_skeleton_definition_rejects_parent_after_child() -> None:
    with pytest.raises(ValueError, match="parent"):
        SkeletonDefinition(
            ["root", "child"],
            np.array([-1, 2]),
            np.zeros((2, 3)),
        )


def test_skeleton_motion_rejects_inconsistent_pose_shapes() -> None:
    with pytest.raises(ValueError, match="shape"):
        SkeletonMotion(
            fps=30.0,
            local_positions=np.zeros((2, 1, 3)),
            local_rotations=np.zeros((2, 1, 4)),
            global_positions=np.zeros((2, 2, 3)),
            global_rotations=np.zeros((2, 1, 4)),
        )


def test_playback_state_rejects_invalid_direction() -> None:
    with pytest.raises(ValueError, match="direction"):
        PlaybackState(0.0, 0, 1.0, 30, 30.0, 1.0, False, 0)
