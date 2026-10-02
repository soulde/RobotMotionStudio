from __future__ import annotations

from PySide6.QtCore import QSettings

from robot_motion_studio.app.retarget_preferences import RetargetPreferences


def _settings(tmp_path) -> QSettings:
    return QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)


def _defaults(iterations: int = 24, scale: float = 1.0) -> dict[str, object]:
    return {
        "retargeter": {
            "ik_iterations": iterations,
            "joint_limit_weight": 10.0,
            "smooth_joint_filter_weight": 40.0,
            "ik_match_table": {
                "Hips": {
                    "t_body": "pelvis",
                    "r_body": "pelvis",
                    "t_weight": 15.0,
                    "r_weight": 10.0,
                }
            },
        },
        "scaler": {
            "human_scale_ratio": scale,
            "human_joint_offsets": {"Hips": [[0.0, 0.0, 0.0], [0.0, 0.0, 0.0, 1.0]]},
        },
    }


def test_preferences_use_fork_defaults_when_no_overrides_exist(tmp_path) -> None:
    preferences = RetargetPreferences(_settings(tmp_path))

    assert preferences.target_name == ""
    assert preferences.effective_config("unitree_g1", _defaults()) == _defaults()


def test_preferences_round_trip_target_and_supported_config_overrides(tmp_path) -> None:
    settings = _settings(tmp_path)
    preferences = RetargetPreferences(settings)
    preferences.set_target_name("unitree_g1")
    assert preferences.set_override("unitree_g1", "retargeter.ik_iterations", 32, _defaults())
    assert preferences.set_override("unitree_g1", "scaler.human_scale_ratio", 0.92, _defaults())
    settings.sync()

    restored = RetargetPreferences(_settings(tmp_path))

    assert restored.target_name == "unitree_g1"
    assert restored.effective_config("unitree_g1", _defaults()) == {
        **_defaults(),
        "retargeter": {**_defaults()["retargeter"], "ik_iterations": 32},
        "scaler": {
            "human_scale_ratio": 0.92,
            "human_joint_offsets": _defaults()["scaler"]["human_joint_offsets"],
        },
    }


def test_overrides_are_isolated_per_target_and_new_fork_defaults_flow_through(tmp_path) -> None:
    preferences = RetargetPreferences(_settings(tmp_path))
    preferences.set_override("unitree_g1", "retargeter.ik_iterations", 30, _defaults())
    preferences.set_override("unitree_h1", "retargeter.ik_iterations", 20, _defaults())

    assert (
        preferences.effective_config("unitree_g1", _defaults(iterations=28))["retargeter"][
            "ik_iterations"
        ]
        == 30
    )
    assert (
        preferences.effective_config("unitree_h1", _defaults(iterations=28))["retargeter"][
            "ik_iterations"
        ]
        == 20
    )
    assert (
        preferences.effective_config("unitree_g1", _defaults(iterations=28))["retargeter"][
            "joint_limit_weight"
        ]
        == 10.0
    )


def test_invalid_or_unknown_saved_overrides_fall_back_to_current_fork_defaults(tmp_path) -> None:
    settings = _settings(tmp_path)
    settings.setValue(
        "retarget/targets/unitree_g1/overrides",
        {
            "retargeter": {
                "ik_iterations": 0,
                "joint_limit_weight": "not-a-number",
                "unknown_key": 5,
                "ik_match_table": {"Hips": {"t_body": ""}},
            },
            "scaler": {"human_scale_ratio": -2.0},
        },
    )
    settings.sync()
    preferences = RetargetPreferences(_settings(tmp_path))

    assert preferences.effective_config(
        "unitree_g1", _defaults(iterations=40, scale=1.1)
    ) == _defaults(iterations=40, scale=1.1)


def test_joint_local_transform_override_round_trips_and_normalizes_quaternion(tmp_path) -> None:
    preferences = RetargetPreferences(_settings(tmp_path))
    offset = [[0.1, -0.2, 0.3], [0.0, 0.0, 2.0, 2.0]]

    assert preferences.set_override(
        "unitree_g1", "scaler.human_joint_offsets.Hips", offset, _defaults()
    )

    restored = RetargetPreferences(_settings(tmp_path))
    actual = restored.effective_config("unitree_g1", _defaults())
    assert actual["scaler"]["human_joint_offsets"]["Hips"] == [
        [0.1, -0.2, 0.3],
        [0.0, 0.0, 2**-0.5, 2**-0.5],
    ]


def test_joint_local_transform_override_rejects_zero_quaternion_and_unknown_joint(tmp_path) -> None:
    preferences = RetargetPreferences(_settings(tmp_path))

    assert not preferences.set_override(
        "unitree_g1", "scaler.human_joint_offsets.Hips", [[0, 0, 0], [0, 0, 0, 0]], _defaults()
    )
    assert not preferences.set_override(
        "unitree_g1", "scaler.human_joint_offsets.Unknown", [[0, 0, 0], [0, 0, 0, 1]], _defaults()
    )
