from __future__ import annotations

import numpy as np
import pytest

from robot_motion_studio.core.editing import SourceFrameRange
from robot_motion_studio.dataset.adapters.soma_bvh import (
    BVHParseError,
    compute_global_transforms,
    export_bvh_clip,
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


def test_export_preserves_raw_channel_rows_and_declared_rotation_order(tmp_path) -> None:
    source = tmp_path / "source.bvh"
    destination = tmp_path / "selected.bvh"
    source_text = """HIERARCHY
ROOT Hips {
    OFFSET 0 0 0
    CHANNELS 6 Xposition Yposition Zposition Zrotation Xrotation Yrotation
}
MOTION
Frames: 5
Frame Time: 0.0333333333333333
0 0 0 10 20 30
1 2 3 11 21 31
2 4 6 12 22 32
3 6 9 13 23 33
4 8 12 14 24 34
"""
    source.write_text(source_text, encoding="utf-8")
    original_bytes = source.read_bytes()

    frame_count = export_bvh_clip(
        source,
        (SourceFrameRange(0, 2), SourceFrameRange(4, 5)),
        destination,
    )

    exported_text = destination.read_text(encoding="utf-8")
    assert frame_count == 3
    assert "CHANNELS 6 Xposition Yposition Zposition Zrotation Xrotation Yrotation" in exported_text
    assert "Frames: 3" in exported_text
    assert "Frame Time: 0.0333333333333333" in exported_text
    assert exported_text.split("Frame Time: 0.0333333333333333\n", 1)[1].splitlines() == [
        "0 0 0 10 20 30",
        "1 2 3 11 21 31",
        "4 8 12 14 24 34",
    ]
    _, parsed_motion = parse_bvh_text(exported_text)
    assert parsed_motion.frame_count == 3
    assert parsed_motion.fps == pytest.approx(30.0)
    assert source.read_bytes() == original_bytes


def test_export_keeps_adjacent_ranges_in_source_order(tmp_path) -> None:
    source = tmp_path / "source.bvh"
    destination = tmp_path / "adjacent.bvh"
    source.write_text(SAMPLE_BVH, encoding="utf-8")

    count = export_bvh_clip(
        source,
        (SourceFrameRange(0, 1), SourceFrameRange(1, 2)),
        destination,
    )

    assert count == 2
    assert destination.read_text(encoding="utf-8").endswith("0 0 0 0 0 0 0\n1 0 0 90 90 0 0\n")


def test_export_preserves_utf8_bom_from_source_file(tmp_path) -> None:
    source = tmp_path / "bom_source.bvh"
    destination = tmp_path / "bom_export.bvh"
    source.write_bytes(b"\xef\xbb\xbf" + SAMPLE_BVH.encode("utf-8"))

    export_bvh_clip(source, (SourceFrameRange(0, 1),), destination)

    assert destination.read_bytes().startswith(b"\xef\xbb\xbfHIERARCHY")


def test_export_rejects_source_overwrite_and_invalid_ranges(tmp_path) -> None:
    source = tmp_path / "source.bvh"
    source.write_text(SAMPLE_BVH, encoding="utf-8")
    original_bytes = source.read_bytes()

    with pytest.raises(BVHParseError, match="source"):
        export_bvh_clip(source, (SourceFrameRange(0, 1),), source)
    with pytest.raises(BVHParseError, match="outside"):
        export_bvh_clip(source, (SourceFrameRange(1, 3),), tmp_path / "bad.bvh")

    assert source.read_bytes() == original_bytes


@pytest.mark.parametrize(
    "motion_rows",
    ["0 0 0 0 0 0 0BAD\n1 0 0 0 0 0 0", "0 0 0 0 0 0\n1 0 0 0 0 0 0 0"],
)
def test_parser_rejects_invalid_or_mispartitioned_motion_rows(motion_rows: str) -> None:
    malformed = SAMPLE_BVH.split("0 0 0 0 0 0 0\n", 1)[0] + motion_rows + "\n"
    with pytest.raises(BVHParseError, match="frame 1"):
        parse_bvh_text(malformed)
