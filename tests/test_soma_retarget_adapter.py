from __future__ import annotations

import sys
import types
from contextlib import contextmanager

import numpy as np
import pytest

from robot_motion_studio.core.retarget import RetargetRequest
from robot_motion_studio.retarget.soma_adapter import (
    SomaRetargetAdapter,
    SomaRetargetError,
    _align_preview_robot_root,
    _align_robot_motion_to_source_roots,
    _newton_body_parent_indices,
    _scaled_joint_orientations,
    _scaled_joint_positions,
)


class FakeAnimationBuffer:
    def __init__(
        self,
        skeleton: object,
        num_frames: int,
        sample_rate: float,
        local_transforms: np.ndarray,
    ) -> None:
        self.skeleton = skeleton
        self.num_frames = num_frames
        self.sample_rate = sample_rate
        self.local_transforms = np.array(local_transforms, copy=True)


class FakeCSVBuffer:
    def __init__(self, data: np.ndarray, sample_rate: float) -> None:
        self.data = data
        self.num_frames = len(data)
        self.sample_rate = sample_rate


def _request(
    *,
    operation: str = "retarget_clip",
    source_frames: tuple[int, ...] = (1, 3, 4),
    timeline_frames: tuple[int, ...] = (0, 1, 2),
    config: dict[str, object] | None = None,
    sample_rate: float = 60.0,
) -> RetargetRequest:
    return RetargetRequest(
        request_id=8,
        config_revision=3,
        motion_path="/mocap/walk.bvh",
        clip_id="clip-a",
        source_frame_indices=source_frames,
        timeline_frame_indices=timeline_frames,
        sample_rate=sample_rate,
        target="unitree_g1",
        config=config or {"ik_iterations": 7},
        operation=operation,  # type: ignore[arg-type]
    )


def _fakes(*, sample_rate: float = 60.0):
    skeleton = object()
    original = FakeAnimationBuffer(
        skeleton,
        5,
        sample_rate,
        np.arange(5 * 2, dtype=np.float32).reshape(5, 2),
    )
    calls: dict[str, object] = {}

    def load_bvh(path: str):
        calls.setdefault("events", []).append("load")
        calls["path"] = path
        return skeleton, original

    class Pipeline:
        def __init__(self, source_skeleton, source_type, target, config):
            calls.setdefault("events", []).append("pipeline")
            calls["pipeline_args"] = (source_skeleton, source_type, target, config)

        def add_input_motions(self, buffers, offsets, scale_animation):
            calls["input"] = (buffers, offsets, scale_animation)

        def execute(self):
            input_buffer = calls["input"][0][0]  # type: ignore[index]
            calls["executed_frames"] = input_buffer.local_transforms.copy()
            return [FakeCSVBuffer(np.ones((input_buffer.num_frames, 9)), sample_rate)]

    def pipeline_factory(*args):
        return Pipeline(*args)

    def robot_fk(outputs, pipeline, source_buffer):
        calls.setdefault("events", []).append("fk")
        calls["fk_output_count"] = len(outputs)
        calls["fk_input_frames"] = source_buffer.num_frames
        return (
            ("root", "hip"),
            (-1, 0),
            np.ones((outputs[0].num_frames, 2, 7)),
            np.ones((outputs[0].num_frames, 2, 3)),
            ("root", "foot"),
            (-1, 0),
            np.full((outputs[0].num_frames, 2, 3), 2.0),
            np.tile([0.0, 0.0, 0.0, 1.0], (outputs[0].num_frames, 2, 1)),
        )

    return calls, load_bvh, pipeline_factory, robot_fk


def test_adapter_preserves_selected_clip_frame_order_and_returns_fk_hierarchy() -> None:
    calls, load_bvh, pipeline_factory, robot_fk = _fakes()
    adapter = SomaRetargetAdapter(load_bvh, pipeline_factory, robot_fk)

    result = adapter.run(_request())

    assert result.source_frame_indices == (1, 3, 4)
    assert result.timeline_frame_indices == (0, 1, 2)
    assert calls["path"] == "/mocap/walk.bvh"
    assert calls["executed_frames"].tolist() == [[2.0, 3.0], [6.0, 7.0], [8.0, 9.0]]
    assert calls["pipeline_args"] == (
        calls["pipeline_args"][0],
        "soma",
        "unitree_g1",
        {"ik_iterations": 7},
    )
    assert calls["input"][2] is True  # type: ignore[index]
    assert result.sample_rate == 60.0
    assert result.joint_names == ("root", "hip")
    assert result.parent_indices == (-1, 0)
    assert result.joint_positions.shape == (3, 2, 3)
    assert result.scaled_joint_names == ("root", "foot")
    assert result.scaled_joint_positions.shape == (3, 2, 3)
    assert result.scaled_joint_orientations.shape == (3, 2, 4)
    assert result.scaled_joint_orientations[0, 0].tolist() == [0.0, 0.0, 0.0, 1.0]


def test_fit_current_frame_passes_a_single_original_pose() -> None:
    calls, load_bvh, pipeline_factory, robot_fk = _fakes()
    adapter = SomaRetargetAdapter(load_bvh, pipeline_factory, robot_fk)

    result = adapter.run(_request(operation="fit_frame", source_frames=(3,), timeline_frames=(19,)))

    assert result.joint_values.shape == (1, 2, 7)
    assert calls["executed_frames"].tolist() == [[6.0, 7.0]]


def test_preview_loads_scaled_and_default_robot_pose_without_running_pipeline() -> None:
    calls, load_bvh, _pipeline_factory, robot_fk = _fakes()

    def preview_runner(request, skeleton, source_buffer):
        calls["preview_args"] = (skeleton, source_buffer.num_frames, request.target)
        frame_count = source_buffer.num_frames
        return (
            ("root", "hip"),
            (-1, 0),
            np.zeros((frame_count, 2, 7)),
            np.zeros((frame_count, 2, 3)),
            ("root", "foot"),
            (-1, 0),
            np.ones((frame_count, 2, 3)),
            np.tile([0.0, 0.0, 0.0, 1.0], (frame_count, 2, 1)),
        )

    def unexpected_fit(*_args):
        raise AssertionError("preview must not construct or execute the IK pipeline")

    adapter = SomaRetargetAdapter(load_bvh, unexpected_fit, robot_fk, preview_runner=preview_runner)
    result = adapter.run(
        _request(operation="preview", source_frames=(2, 3, 4), timeline_frames=(19, 20, 21))
    )

    assert calls["preview_args"][1:] == (3, "unitree_g1")
    assert result.joint_positions.shape == (3, 2, 3)
    assert result.scaled_joint_positions.shape == (3, 2, 3)
    assert "executed_frames" not in calls


def test_preview_robot_root_is_aligned_to_source_root_in_view_coordinates() -> None:
    aligned, aligned_orientations = _align_preview_robot_root(
        np.array([[0.0, 0.0, 0.0], [0.0, 0.0, 1.0]]),
        np.array([[0.0, 0.0, 0.0, 1.0], [0.0, 0.0, 0.0, 1.0]]),
        np.array([1.0, 2.0, 3.0]),
        np.array([0.0, 0.0, 0.0, 1.0]),
    )
    robot_view = np.array([aligned[:, 0], aligned[:, 2], -aligned[:, 1]]).T

    assert robot_view[0].tolist() == [1.0, 2.0, 3.0]
    assert np.allclose(robot_view[1] - robot_view[0], [0.0, 1.0, 0.0])
    assert np.allclose(aligned_orientations[0], [0.0, 0.0, 0.0, 1.0])


def test_fitted_robot_motion_root_tracks_scaled_source_root() -> None:
    robot_positions = np.array([[[0.0, 0.0, 0.0], [0.0, 0.0, 1.0]]] * 2)
    robot_orientations = np.tile([0.0, 0.0, 0.0, 1.0], (2, 2, 1))
    scaled_source = np.array(
        [
            [[1.0, 2.0, 3.0, 0.0, 0.0, 0.0, 1.0]],
            [[4.0, 5.0, 6.0, 0.0, 0.0, 0.0, 1.0]],
        ]
    )

    aligned_positions, _ = _align_robot_motion_to_source_roots(
        robot_positions, robot_orientations, scaled_source
    )
    root_positions_in_view = aligned_positions[:, 0, :][:, [0, 2, 1]] * [1.0, 1.0, -1.0]

    assert np.allclose(root_positions_in_view, [[1.0, 2.0, 3.0], [4.0, 5.0, 6.0]])


def test_soma_source_is_converted_to_newton_coordinates_before_fitting() -> None:
    calls, load_bvh, pipeline_factory, robot_fk = _fakes()
    source_root_offset = object()
    adapter = SomaRetargetAdapter(
        load_bvh,
        pipeline_factory,
        robot_fk,
        source_root_offset_factory=lambda: source_root_offset,
    )

    adapter.run(_request(operation="fit_frame", source_frames=(3,), timeline_frames=(19,)))

    assert calls["input"][1] == [source_root_offset]  # type: ignore[index]


def test_fit_current_frame_scopes_entire_adapter_to_cpu_but_clip_does_not() -> None:
    calls, load_bvh, pipeline_factory, robot_fk = _fakes()
    calls["events"] = []

    @contextmanager
    def device_scope(device: str):
        calls["events"].append(f"enter:{device}")  # type: ignore[union-attr]
        yield
        calls["events"].append(f"exit:{device}")  # type: ignore[union-attr]

    adapter = SomaRetargetAdapter(load_bvh, pipeline_factory, robot_fk, device_scope=device_scope)

    adapter.run(_request(operation="fit_frame", source_frames=(3,), timeline_frames=(19,)))

    assert calls["events"] == ["enter:cpu", "load", "pipeline", "fk", "exit:cpu"]

    calls["events"] = []
    adapter.run(_request())

    assert calls["events"] == ["load", "pipeline", "fk"]


def test_adapter_accepts_fork_rate_rounded_to_hundredths_and_preserves_source_rate() -> None:
    _, load_bvh, pipeline_factory, robot_fk = _fakes(sample_rate=120.0)
    adapter = SomaRetargetAdapter(load_bvh, pipeline_factory, robot_fk)
    source_rate = 120.00480019200768  # 1 / the BVH's rounded Frame Time value 0.008333.

    result = adapter.run(
        _request(
            operation="fit_frame",
            source_frames=(0,),
            timeline_frames=(0,),
            sample_rate=source_rate,
        )
    )

    assert result.sample_rate == source_rate


def test_adapter_rejects_rates_that_differ_after_fork_rounding() -> None:
    _, load_bvh, pipeline_factory, robot_fk = _fakes(sample_rate=30.0)
    adapter = SomaRetargetAdapter(load_bvh, pipeline_factory, robot_fk)

    with pytest.raises(SomaRetargetError, match="sample rate does not match"):
        adapter.run(
            _request(
                operation="fit_frame",
                source_frames=(0,),
                timeline_frames=(0,),
                sample_rate=60.0,
            )
        )


def test_newton_joint_edges_produce_parent_indices_in_body_order() -> None:
    assert _newton_body_parent_indices(4, (-1, 0, 1, 1), (0, 1, 2, 3)) == (-1, 0, 1, 1)


def test_scaled_skeleton_global_transform_arrays_return_xyz_positions() -> None:
    global_transforms = np.asarray(
        [[1.0, 2.0, 3.0, 0.0, 0.0, 0.0, 1.0], [4.0, 5.0, 6.0, 0.0, 0.0, 0.0, 1.0]]
    )

    assert _scaled_joint_positions(global_transforms).tolist() == [[1.0, 2.0, 3.0], [4.0, 5.0, 6.0]]


def test_scaled_skeleton_global_transform_arrays_return_xyzw_orientations() -> None:
    global_transforms = np.asarray(
        [[1.0, 2.0, 3.0, 0.1, 0.2, 0.3, 0.9], [4.0, 5.0, 6.0, 0.0, 0.0, 0.0, 1.0]]
    )

    assert _scaled_joint_orientations(global_transforms).tolist() == [
        [0.1, 0.2, 0.3, 0.9],
        [0.0, 0.0, 0.0, 1.0],
    ]


def test_adapter_passes_fork_native_joint_offset_config_through_to_pipeline() -> None:
    calls, load_bvh, pipeline_factory, robot_fk = _fakes()
    adapter = SomaRetargetAdapter(load_bvh, pipeline_factory, robot_fk)
    offset = [[0.1, 0.2, 0.3], [0.0, 0.0, 0.0, 1.0]]

    adapter.run(_request(config={"scaler": {"human_joint_offsets": {"Hips": offset}}}))

    assert calls["pipeline_args"][3] == {"scaler": {"human_joint_offsets": {"Hips": offset}}}


@pytest.mark.parametrize("failure", ["missing target", "missing config"])
def test_pipeline_configuration_errors_are_reported_as_typed_adapter_errors(failure: str) -> None:
    _, load_bvh, _, robot_fk = _fakes()

    def failing_factory(*args):
        raise ValueError(failure)

    adapter = SomaRetargetAdapter(load_bvh, failing_factory, robot_fk)

    with pytest.raises(SomaRetargetError, match=failure):
        adapter.run(_request())


def test_adapter_module_does_not_import_optional_backend_in_parent_process() -> None:
    assert "soma_retargeter" not in sys.modules
    assert not any(name == "newton" or name.startswith("warp") for name in sys.modules)


def test_adapter_rejects_pipeline_output_with_wrong_frame_count() -> None:
    _, load_bvh, _, _ = _fakes()

    class ShortPipeline:
        def __init__(self, *args):
            pass

        def add_input_motions(self, *args):
            pass

        def execute(self):
            return [FakeCSVBuffer(np.ones((1, 9)), 60.0)]

    adapter = SomaRetargetAdapter(load_bvh, ShortPipeline, lambda *_: ((), (), None, None))

    with pytest.raises(SomaRetargetError, match="returned 1 frames"):
        adapter.run(_request())


def test_project_robot_subpackage_loads_its_soma_chocolate_entry_point(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.setattr(sys, "path", sys.path.copy())
    package = tmp_path / "robot-package"
    package.mkdir()
    (package / "pyproject.toml").write_text(
        '[project.entry-points."soma_retargeter.targets"]\n'
        'test_robot = "rms_test_robot_plugin:register"\n',
        encoding="utf-8",
    )
    (package / "rms_test_robot_plugin.py").write_text(
        "def register(register_target, TargetRobot):\n"
        "    register_target(('registered', TargetRobot.__name__))\n",
        encoding="utf-8",
    )

    registered = []
    registry = types.ModuleType("soma_retargeter.robotics.robot_registry")
    registry.TargetRobot = type("TargetRobot", (), {})
    registry.registry = types.SimpleNamespace(register=registered.append)
    robotics = types.ModuleType("soma_retargeter.robotics")
    monkeypatch.setitem(sys.modules, "soma_retargeter.robotics", robotics)
    monkeypatch.setitem(sys.modules, "soma_retargeter.robotics.robot_registry", registry)

    adapter = SomaRetargetAdapter(lambda _: (None, None), lambda *args: None, lambda *args: ())
    adapter.configure_robot_packages((str(package),))
    adapter._load_project_robot_packages()

    assert registered == [("registered", "TargetRobot")]
