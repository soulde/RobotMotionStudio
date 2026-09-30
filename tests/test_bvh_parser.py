from __future__ import annotations

import numpy as np
import pytest

from robot_motion_studio.dataset.adapters.soma_bvh import (
    BVHParseError,
    compute_global_transforms,
    parse_bvh_text,
)

SAMPLE_BVH = """HIERARCHY
ROOT Hips {
    OFFSET 0 0 0
    CHANNELS 6 Xposition Yposition Zposition Zrotation Xrotation Yrotation
    JOINT Knee {
        OFFSET 0 1 0
        CHANNELS 1 Zrotation
        End Site {
            OFFSET 0 1 0
        }
    }
}
MOTION
Frames: 2
Frame Time: 0.5
0 0 0 0 0 0 0
1 0 0 90 90 0 0
"""


def test_parser_reads_frames_fps_hierarchy_and_root_translation() -> None:
    skeleton, motion = parse_bvh_text(SAMPLE_BVH)

    assert motion.frame_count == 2
    assert motion.fps == 2.0
    assert skeleton.joint_names == ["Hips", "Knee", "Knee_EndSite"]
    assert skeleton.parents.tolist() == [-1, 0, 1]
    np.testing.assert_allclose(motion.local_positions[1, 0], [1.0, 0.0, 0.0])


def test_parser_applies_declared_rotation_order_and_forward_kinematics() -> None:
    skeleton, motion = parse_bvh_text(SAMPLE_BVH)
    np.testing.assert_allclose(motion.local_rotations[1, 0], [0.5, 0.5, 0.5, 0.5], atol=1e-7)
    np.testing.assert_allclose(motion.global_positions[1, 1], [1.0, 0.0, 1.0], atol=1e-7)
    np.testing.assert_allclose(motion.global_positions[1, 2], [1.0, 0.0, 2.0], atol=1e-7)

    positions, rotations = compute_global_transforms(
        skeleton, motion.local_positions, motion.local_rotations
    )
    assert positions.shape == (2, 3, 3)
    assert rotations.shape == (2, 3, 4)
    np.testing.assert_allclose(positions, motion.global_positions)


def test_parser_rejects_truncated_motion_rows() -> None:
    truncated = SAMPLE_BVH.rsplit("\n", 2)[0] + "\n1 0 0\n"
    with pytest.raises(BVHParseError, match="frame 2 expected 7 channel values"):
        parse_bvh_text(truncated)


def test_parser_rejects_missing_frame_time() -> None:
    malformed = SAMPLE_BVH.replace("Frame Time: 0.5\n", "")
    with pytest.raises(BVHParseError, match="Frame Time"):
        parse_bvh_text(malformed)


@pytest.mark.parametrize(
    "motion_rows",
    ["0 0 0 0 0 0 0BAD\n1 0 0 0 0 0 0", "0 0 0 0 0 0\n1 0 0 0 0 0 0 0"],
)
def test_parser_rejects_invalid_or_mispartitioned_motion_rows(motion_rows: str) -> None:
    malformed = SAMPLE_BVH.split("0 0 0 0 0 0 0\n", 1)[0] + motion_rows + "\n"
    with pytest.raises(BVHParseError, match="frame 1"):
        parse_bvh_text(malformed)
