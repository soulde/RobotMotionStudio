from __future__ import annotations

import pytest

from robot_motion_studio.app.retarget_config_export import build_target_config_export


def test_export_contains_complete_copied_fork_sections() -> None:
    config = {
        "retargeter": {"ik_match_table": {"Hips": {"t_body": "pelvis"}}},
        "scaler": {
            "human_scale_ratio": 0.9,
            "human_joint_offsets": {"Hips": [[0, 0, 0], [0, 0, 0, 1]]},
        },
    }

    exported = build_target_config_export("robot_a", config)
    config["scaler"]["human_scale_ratio"] = 2.0

    assert exported == {
        "target": "robot_a",
        "retargeter": {"ik_match_table": {"Hips": {"t_body": "pelvis"}}},
        "scaler": {
            "human_scale_ratio": 0.9,
            "human_joint_offsets": {"Hips": [[0, 0, 0], [0, 0, 0, 1]]},
        },
    }


@pytest.mark.parametrize(
    "config",
    [
        {"retargeter": {}},
        {"retargeter": {"x": object()}, "scaler": {}},
    ],
)
def test_export_rejects_missing_or_non_json_fork_config(config: dict[str, object]) -> None:
    with pytest.raises((TypeError, ValueError)):
        build_target_config_export("robot_a", config)


def test_export_rejects_empty_target() -> None:
    with pytest.raises(ValueError, match="target"):
        build_target_config_export("", {"retargeter": {}, "scaler": {}})
