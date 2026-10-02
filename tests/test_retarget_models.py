from __future__ import annotations

import numpy as np
import pytest

from robot_motion_studio.core.retarget import RetargetFailure, RetargetRequest, RetargetResult


def _request(**overrides: object) -> RetargetRequest:
    values: dict[str, object] = {
        "request_id": 1,
        "config_revision": 2,
        "motion_path": "/data/walk.bvh",
        "clip_id": "clip-1",
        "source_frame_indices": (10, 11),
        "timeline_frame_indices": (0, 1),
        "sample_rate": 30.0,
        "target": "unitree_g1",
        "config": {"solver": "test"},
        "operation": "retarget_clip",
    }
    values.update(overrides)
    return RetargetRequest(**values)  # type: ignore[arg-type]


def _result(**overrides: object) -> RetargetResult:
    values: dict[str, object] = {
        "request_id": 1,
        "config_revision": 2,
        "motion_path": "/data/walk.bvh",
        "clip_id": "clip-1",
        "source_frame_indices": (10, 11),
        "timeline_frame_indices": (0, 1),
        "joint_names": ("root", "hip"),
        "parent_indices": (-1, 0),
        "joint_values": np.zeros((2, 2, 7)),
        "joint_positions": np.zeros((2, 2, 3)),
        "sample_rate": 30.0,
    }
    values.update(overrides)
    return RetargetResult(**values)  # type: ignore[arg-type]


def test_request_and_result_preserve_aligned_clip_frames() -> None:
    request = _request()
    result = _result()

    assert request.source_frame_indices == (10, 11)
    assert result.timeline_frame_indices == (0, 1)
    assert result.joint_positions.shape == (2, 2, 3)
    assert RetargetFailure(1, 2, "worker failed").message == "worker failed"


@pytest.mark.parametrize(
    "overrides",
    [
        {"source_frame_indices": ()},
        {"sample_rate": 0.0},
        {"sample_rate": float("nan")},
        {"target": ""},
        {"timeline_frame_indices": (0,)},
    ],
)
def test_request_rejects_invalid_frame_mapping_or_metadata(overrides: dict[str, object]) -> None:
    with pytest.raises(ValueError):
        _request(**overrides)


@pytest.mark.parametrize(
    "overrides",
    [
        {"joint_positions": np.zeros((1, 2, 3))},
        {"parent_indices": (-1,)},
        {"parent_indices": (0, 0)},
        {"parent_indices": (-1, 2)},
        {"joint_names": ("root", "root")},
        {"timeline_frame_indices": (0,)},
    ],
)
def test_result_rejects_invalid_dimensions_or_hierarchy(overrides: dict[str, object]) -> None:
    with pytest.raises(ValueError):
        _result(**overrides)


def test_result_owns_read_only_copies_of_numeric_arrays() -> None:
    joint_values = np.zeros((2, 2, 7))
    joint_positions = np.zeros((2, 2, 3))

    result = _result(joint_values=joint_values, joint_positions=joint_positions)
    joint_positions[0, 0, 0] = 10.0

    assert result.joint_positions[0, 0, 0] == 0.0
    assert not result.joint_positions.flags.writeable


def test_result_preserves_optional_scaled_skeleton_layer() -> None:
    positions = np.ones((2, 2, 3))
    result = _result(
        scaled_joint_names=("root", "hand"),
        scaled_parent_indices=(-1, 0),
        scaled_joint_positions=positions,
        scaled_joint_orientations=np.tile([0.0, 0.0, 0.0, 1.0], (2, 2, 1)),
    )
    positions[0, 0, 0] = 5.0

    assert result.scaled_joint_names == ("root", "hand")
    assert result.scaled_joint_positions[0, 0, 0] == 1.0
    assert not result.scaled_joint_positions.flags.writeable


def test_result_rejects_partial_or_misaligned_scaled_skeleton_layer() -> None:
    with pytest.raises(ValueError, match="provided together"):
        _result(scaled_joint_names=("root", "hand"))
    with pytest.raises(ValueError, match="scaled_joint_positions"):
        _result(
            scaled_joint_names=("root", "hand"),
            scaled_parent_indices=(-1, 0),
            scaled_joint_positions=np.zeros((1, 2, 3)),
            scaled_joint_orientations=np.tile([0.0, 0.0, 0.0, 1.0], (2, 2, 1)),
        )


def test_result_preserves_scaled_world_orientations_as_read_only_xyzw_quaternions() -> None:
    orientations = np.zeros((2, 2, 4))
    orientations[..., 3] = 1.0
    result = _result(
        scaled_joint_names=("root", "hand"),
        scaled_parent_indices=(-1, 0),
        scaled_joint_positions=np.zeros((2, 2, 3)),
        scaled_joint_orientations=orientations,
    )

    assert result.scaled_joint_orientations.shape == (2, 2, 4)
    assert result.scaled_joint_orientations[0, 0].tolist() == [0.0, 0.0, 0.0, 1.0]
    assert not result.scaled_joint_orientations.flags.writeable


@pytest.mark.parametrize(
    "orientations",
    [np.zeros((1, 2, 4)), np.full((2, 2, 4), np.nan)],
)
def test_result_rejects_invalid_scaled_orientation_array(orientations: np.ndarray) -> None:
    with pytest.raises(ValueError, match="scaled_joint_orientations"):
        _result(
            scaled_joint_names=("root", "hand"),
            scaled_parent_indices=(-1, 0),
            scaled_joint_positions=np.zeros((2, 2, 3)),
            scaled_joint_orientations=orientations,
        )
