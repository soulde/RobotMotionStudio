"""Adapter between RMS-owned frame requests and the optional SOMA pipeline."""

from __future__ import annotations

import importlib
import json
import sys
import tempfile
import tomllib
from collections.abc import Callable
from contextlib import AbstractContextManager, nullcontext
from math import isclose
from pathlib import Path

import numpy as np

from robot_motion_studio.core.retarget import (
    RetargetCatalog,
    RetargetRequest,
    RetargetResult,
    RetargetTargetConfig,
)


class SomaRetargetError(RuntimeError):
    """Actionable retargeting error with backend traceback kept out of UI data."""


def _newton_body_parent_indices(
    body_count: int, joint_parents: tuple[int, ...], joint_children: tuple[int, ...]
) -> tuple[int, ...]:
    """Convert Newton's joint-edge arrays into the parent-first body hierarchy RMS uses."""
    if len(joint_parents) != len(joint_children):
        raise SomaRetargetError("Newton returned misaligned joint parent and child arrays")

    parents = [-1] * body_count
    for parent, child in zip(joint_parents, joint_children, strict=True):
        if not 0 <= child < body_count or not -1 <= parent < body_count or parent == child:
            raise SomaRetargetError("Newton returned an invalid body hierarchy")
        if parent >= child:
            raise SomaRetargetError("Newton body order is not parent-first")
        if parents[child] != -1 and parents[child] != parent:
            raise SomaRetargetError("Newton returned multiple parents for one body")
        parents[child] = parent

    roots = [index for index, parent in enumerate(parents) if parent == -1]
    if roots != [0]:
        raise SomaRetargetError("Newton body hierarchy must contain one root at index zero")
    return tuple(parents)


def _sample_rates_match(actual: float, expected: float) -> bool:
    """Accept precise BVH rates and the fork's documented two-decimal rate normalization."""
    return isclose(actual, expected, rel_tol=1e-6) or round(actual, 2) == round(expected, 2)


def _scaled_joint_positions(global_transforms: np.ndarray) -> np.ndarray:
    """Extract translation columns from the fork's [x, y, z, qx, qy, qz, qw] arrays."""
    transforms = np.asarray(global_transforms, dtype=np.float64)
    if transforms.ndim != 2 or transforms.shape[1] < 3:
        raise SomaRetargetError("scaled skeleton returned invalid global transforms")
    return np.array(transforms[:, :3], copy=True)


def _scaled_joint_orientations(global_transforms: np.ndarray) -> np.ndarray:
    """Extract XYZW world rotations from the fork's [x, y, z, qx, qy, qz, qw] arrays."""
    transforms = np.asarray(global_transforms, dtype=np.float64)
    if transforms.ndim != 2 or transforms.shape[1] < 7:
        raise SomaRetargetError("scaled skeleton returned invalid global orientations")
    return np.array(transforms[:, 3:7], copy=True)


def _quat_multiply(left: np.ndarray, right: np.ndarray) -> np.ndarray:
    """Multiply XYZW quaternions."""
    lx, ly, lz, lw = left
    rx, ry, rz, rw = right
    return np.array(
        [
            lw * rx + lx * rw + ly * rz - lz * ry,
            lw * ry - lx * rz + ly * rw + lz * rx,
            lw * rz + lx * ry - ly * rx + lz * rw,
            lw * rw - lx * rx - ly * ry - lz * rz,
        ],
        dtype=np.float64,
    )


def _quat_rotate(vector: np.ndarray, quaternion: np.ndarray) -> np.ndarray:
    """Rotate one vector by an XYZW quaternion."""
    qv = quaternion[:3]
    twice_cross = 2.0 * np.cross(qv, vector)
    return vector + quaternion[3] * twice_cross + np.cross(qv, twice_cross)


def _align_preview_robot_root(
    robot_positions: np.ndarray,
    robot_orientations: np.ndarray,
    source_root_position: np.ndarray,
    source_root_orientation: np.ndarray,
) -> tuple[np.ndarray, np.ndarray]:
    """Rigidly align a robot pose to the scaled source root in the Y-up view."""
    robot_view = robot_positions[:, [0, 2, 1]].copy()
    robot_view[:, 2] *= -1.0
    quarter_turn_x = np.array([-np.sqrt(0.5), 0.0, 0.0, np.sqrt(0.5)])
    inverse_quarter_turn_x = -quarter_turn_x
    inverse_quarter_turn_x[3] *= -1.0
    robot_view_orientations = np.stack(
        [
            _quat_multiply(_quat_multiply(quarter_turn_x, orientation), inverse_quarter_turn_x)
            for orientation in robot_orientations
        ]
    )
    root_rotation = _quat_multiply(
        source_root_orientation,
        np.array(
            [
                -robot_view_orientations[0, 0],
                -robot_view_orientations[0, 1],
                -robot_view_orientations[0, 2],
                robot_view_orientations[0, 3],
            ]
        ),
    )
    root_rotation /= np.linalg.norm(root_rotation)
    relative_positions = robot_view - robot_view[:1]
    aligned_view = np.stack(
        [_quat_rotate(position, root_rotation) for position in relative_positions]
    )
    aligned_view += source_root_position
    aligned_view_orientations = np.stack(
        [_quat_multiply(root_rotation, orientation) for orientation in robot_view_orientations]
    )
    aligned_newton_positions = aligned_view[:, [0, 2, 1]] * np.array([1.0, -1.0, 1.0])
    aligned_newton_orientations = np.stack(
        [
            _quat_multiply(_quat_multiply(inverse_quarter_turn_x, orientation), quarter_turn_x)
            for orientation in aligned_view_orientations
        ]
    )
    return aligned_newton_positions, aligned_newton_orientations


def _align_robot_motion_to_source_roots(
    robot_positions: np.ndarray,
    robot_orientations: np.ndarray,
    scaled_source_transforms: np.ndarray,
) -> tuple[np.ndarray, np.ndarray]:
    """Align each fitted robot pose to the matching scaled source root pose."""
    positions = np.asarray(robot_positions, dtype=np.float64)
    orientations = np.asarray(robot_orientations, dtype=np.float64)
    source = np.asarray(scaled_source_transforms, dtype=np.float64)
    if (
        positions.ndim != 3
        or positions.shape[-1] != 3
        or orientations.shape != (*positions.shape[:2], 4)
        or source.ndim != 3
        or source.shape[0] != positions.shape[0]
        or source.shape[1] == 0
        or source.shape[2] < 7
    ):
        raise SomaRetargetError("robot and scaled source root poses have incompatible shapes")
    aligned = [
        _align_preview_robot_root(
            frame_positions,
            frame_orientations,
            source_frame[0, :3],
            source_frame[0, 3:7],
        )
        for frame_positions, frame_orientations, source_frame in zip(
            positions, orientations, source, strict=True
        )
    ]
    return np.stack([frame[0] for frame in aligned]), np.stack([frame[1] for frame in aligned])


class SomaRetargetAdapter:
    """Run one RMS frame selection through the installed SOMA pipeline."""

    def __init__(
        self,
        load_bvh: Callable[[str], tuple[object, object]],
        pipeline_factory: Callable[..., object],
        robot_fk: Callable[..., tuple[object, ...]],
        catalog_loader: Callable[[], RetargetCatalog] | None = None,
        device_scope: Callable[[str], AbstractContextManager[object]] | None = None,
        source_root_offset_factory: Callable[[], object] | None = None,
        preview_runner: Callable[[RetargetRequest, object, object], tuple[object, ...]]
        | None = None,
    ) -> None:
        self._load_bvh = load_bvh
        self._pipeline_factory = pipeline_factory
        self._robot_fk = robot_fk
        self._catalog_loader = catalog_loader
        self._device_scope = device_scope
        self._source_root_offset_factory = source_root_offset_factory
        self._preview_runner = preview_runner
        self._robot_package_paths: tuple[str, ...] = ()

    def configure_robot_packages(self, package_paths: tuple[str, ...]) -> None:
        """Load project-local robot subpackages using the soma-chocolate entry-point contract."""
        self._robot_package_paths = tuple(package_paths)

    def list_targets(self) -> RetargetCatalog:
        """Return the fork registry's SOMA targets and their current defaults."""
        if self._catalog_loader is None:
            raise SomaRetargetError("robot target catalog is unavailable")
        package_errors = self._load_project_robot_packages()
        catalog = self._catalog_loader()
        if package_errors:
            return RetargetCatalog(catalog.targets, "; ".join(package_errors))
        return catalog

    def _load_project_robot_packages(self) -> list[str]:
        if not self._robot_package_paths:
            return []
        try:
            from soma_retargeter.robotics import robot_registry
            from soma_retargeter.robotics.robot_registry import TargetRobot
        except ImportError as error:
            raise SomaRetargetError("SOMA robot package registry is unavailable") from error

        errors: list[str] = []
        for package_path in self._robot_package_paths:
            root = Path(package_path).expanduser().resolve(strict=False)
            metadata_path = root / "pyproject.toml"
            if not root.is_dir() or not metadata_path.is_file():
                errors.append(f"{root.name}: folder or pyproject.toml not found at {root}")
                continue
            try:
                metadata = tomllib.loads(metadata_path.read_text(encoding="utf-8"))
                entries = metadata["project"]["entry-points"]["soma_retargeter.targets"]
                if not isinstance(entries, dict) or not entries:
                    raise ValueError("no soma_retargeter.targets entry points")
                sys.path.insert(0, str(root))
                importlib.invalidate_caches()
                for module_attribute in entries.values():
                    module_name, separator, attribute_name = str(module_attribute).partition(":")
                    if not separator or not module_name or not attribute_name:
                        raise ValueError(f"invalid entry point: {module_attribute}")
                    register = getattr(importlib.import_module(module_name), attribute_name)
                    register(robot_registry.registry.register, TargetRobot)
            except Exception as error:  # noqa: BLE001 - present package load errors in target UI.
                errors.append(
                    f"{root.name}: {str(error).splitlines()[0] or 'could not load package'}"
                )
        return errors

    def run(self, request: RetargetRequest) -> RetargetResult:
        """Retarget exactly the requested source poses and convert them to FK data."""
        try:
            scope = (
                self._device_scope("cpu")
                if request.operation in ("preview", "fit_frame") and self._device_scope is not None
                else nullcontext()
            )
            with scope:
                return self._run_in_current_device(request)
        except SomaRetargetError:
            raise
        except Exception as error:
            raise SomaRetargetError(str(error) or "SOMA retargeting failed") from error

    def _run_in_current_device(self, request: RetargetRequest) -> RetargetResult:
        skeleton, source_buffer = self._load_bvh(request.motion_path)
        source_frames = np.asarray(request.source_frame_indices, dtype=np.int64)
        if source_frames.max() >= source_buffer.num_frames:
            raise SomaRetargetError("selected source frame is outside the BVH motion")
        if not _sample_rates_match(float(source_buffer.sample_rate), request.sample_rate):
            raise SomaRetargetError("request sample rate does not match the BVH motion")

        selected_transforms = np.array(source_buffer.local_transforms[source_frames], copy=True)
        selected_buffer = type(source_buffer)(
            skeleton,
            len(source_frames),
            source_buffer.sample_rate,
            local_transforms=selected_transforms,
        )
        if request.operation == "preview":
            if self._preview_runner is None:
                raise SomaRetargetError("SOMA preview is unavailable for this target.")
            fk_data = self._preview_runner(request, skeleton, selected_buffer)
            return self._build_result(request, fk_data)

        pipeline = self._pipeline_factory(
            skeleton,
            "soma",
            request.target,
            dict(request.config) or None,
        )
        # An empty offsets list deliberately asks the fork to use its documented identity offsets.
        offsets = (
            [self._source_root_offset_factory()]
            if self._source_root_offset_factory is not None
            else []
        )
        pipeline.add_input_motions([selected_buffer], offsets, True)
        output_buffers = pipeline.execute()
        if not output_buffers or len(output_buffers) != 1:
            raise SomaRetargetError("SOMA pipeline did not return exactly one animation")
        output = output_buffers[0]
        if output.num_frames != len(source_frames):
            raise SomaRetargetError(
                f"SOMA pipeline returned {output.num_frames} frames; expected {len(source_frames)}"
            )
        if not _sample_rates_match(float(output.sample_rate), request.sample_rate):
            raise SomaRetargetError("SOMA pipeline changed the source sample rate")

        fk_data = self._robot_fk(output_buffers, pipeline, selected_buffer)
        return self._build_result(request, fk_data)

    @staticmethod
    def _build_result(
        request: RetargetRequest, fk_data: tuple[object, ...]
    ) -> RetargetResult:
        if len(fk_data) != 8:
            raise SomaRetargetError("robot FK conversion did not return both skeleton layers")
        (
            names,
            parents,
            joint_values,
            joint_positions,
            scaled_names,
            scaled_parents,
            scaled_positions,
            scaled_orientations,
        ) = fk_data
        return RetargetResult(
            request_id=request.request_id,
            config_revision=request.config_revision,
            motion_path=request.motion_path,
            clip_id=request.clip_id,
            source_frame_indices=request.source_frame_indices,
            timeline_frame_indices=request.timeline_frame_indices,
            joint_names=tuple(names),
            parent_indices=tuple(parents),
            joint_values=joint_values,
            joint_positions=joint_positions,
            # The fork rounds rates to two decimals; RMS retains the source BVH's precise timing.
            sample_rate=request.sample_rate,
            scaled_joint_names=tuple(scaled_names),
            scaled_parent_indices=tuple(scaled_parents),
            scaled_joint_positions=scaled_positions,
            scaled_joint_orientations=scaled_orientations,
        )

    @classmethod
    def from_installed_fork(cls) -> SomaRetargetAdapter:
        """Build the adapter, importing Newton/Warp/fork modules only on demand."""
        try:
            import newton
            import numpy as np
            import warp as wp
            from soma_retargeter.io.bvh import load_bvh
            from soma_retargeter.pipelines.soma_retargeting_pipeline import (
                SomaRetargetingPipeline,
            )
            from soma_retargeter.pipelines.utils import create_robot_builder, get_retargeter_config
            from soma_retargeter.robotics import robot_registry
            from soma_retargeter.utils.newton_utils import get_name_from_label
            from soma_retargeter.utils.space_conversion_utils import (
                SpaceConverter,
                get_facing_direction_type_from_str,
            )
        except ImportError as error:
            raise SomaRetargetError(
                "SOMA retargeting dependencies are unavailable; install with `uv sync --extra retarget`."
            ) from error

        def pipeline_factory(
            skeleton: object, source_type: str, target: str, overrides: dict[str, object] | None
        ) -> object:
            config = None
            if overrides:
                config = get_retargeter_config(source_type, target)
                retargeter_overrides = overrides.get("retargeter")
                if isinstance(retargeter_overrides, dict):
                    config.update(retargeter_overrides)
                else:
                    config.update(
                        {
                            key: value
                            for key, value in overrides.items()
                            if key != "scaler" and key != "_scaler_overrides"
                        }
                    )
                scaler_overrides = overrides.get("scaler", overrides.get("_scaler_overrides", {}))
                if isinstance(scaler_overrides, dict) and scaler_overrides:
                    scaler_path = Path(robot_registry.get_robot_asset_root(target)) / str(
                        config["human_robot_scaler_config"]
                    )
                    scaler_config = json.loads(scaler_path.read_text(encoding="utf-8"))
                    scaler_config.update(scaler_overrides)
                    with tempfile.TemporaryDirectory(prefix="rms-scaler-") as temporary_dir:
                        temporary_config = Path(temporary_dir) / "scaler.json"
                        temporary_config.write_text(json.dumps(scaler_config), encoding="utf-8")
                        config["human_robot_scaler_config"] = str(temporary_config)
                        return SomaRetargetingPipeline(skeleton, source_type, target, config)
            return SomaRetargetingPipeline(skeleton, source_type, target, config)

        def catalog_loader() -> RetargetCatalog:
            target_configs: list[RetargetTargetConfig] = []
            for target in robot_registry.list_available_soma_targets():
                retargeter_config = get_retargeter_config("soma", target)
                scaler_path = Path(robot_registry.get_robot_asset_root(target)) / str(
                    retargeter_config["human_robot_scaler_config"]
                )
                scaler_config = json.loads(scaler_path.read_text(encoding="utf-8"))
                target_configs.append(
                    RetargetTargetConfig(target, retargeter_config, scaler_config)
                )
            if not target_configs:
                return RetargetCatalog((), "No configured SOMA robot targets were found.")
            return RetargetCatalog(tuple(target_configs))

        def preview_fk(
            request: RetargetRequest, source_skeleton: object, source_buffer: object
        ) -> tuple[object, ...]:
            """Build a scaled source Clip and root-aligned default robot FK without IK."""
            from soma_retargeter.robotics.human_to_robot_scaler import HumanToRobotScaler

            target_config = get_retargeter_config("soma", request.target)
            retargeter_overrides = request.config.get("retargeter", {})
            if isinstance(retargeter_overrides, dict):
                target_config.update(retargeter_overrides)
            scaler_path = Path(robot_registry.get_robot_asset_root(request.target)) / str(
                target_config["human_robot_scaler_config"]
            )
            scaler_config = json.loads(scaler_path.read_text(encoding="utf-8"))
            scaler_overrides = request.config.get("scaler", {})
            if isinstance(scaler_overrides, dict):
                scaler_config.update(scaler_overrides)
            with tempfile.TemporaryDirectory(prefix="rms-preview-scaler-") as temporary_dir:
                temporary_config = Path(temporary_dir) / "scaler.json"
                temporary_config.write_text(json.dumps(scaler_config), encoding="utf-8")
                scaler = HumanToRobotScaler(source_skeleton, str(temporary_config))

            scaled_global = np.asarray(
                scaler.compute_effectors_from_buffer(source_buffer, scale_animation=True),
                dtype=np.float64,
            )
            if scaled_global.shape != (source_buffer.num_frames, len(scaler.mapped_joints), 7):
                raise SomaRetargetError("scaler returned an invalid multi-frame skeleton")

            builder = newton.ModelBuilder()
            builder.add_world(create_robot_builder(request.target), xform=wp.transform_identity())
            model = builder.finalize()
            state = model.state()
            newton.eval_fk(model, model.joint_q, model.joint_qd, state)
            body_transforms = np.asarray(state.body_q.numpy(), dtype=np.float64).copy()
            robot_positions = []
            robot_orientations = []
            for source_pose in scaled_global:
                positions, orientations = _align_preview_robot_root(
                    body_transforms[:, :3],
                    body_transforms[:, 3:7],
                    source_pose[0, :3],
                    source_pose[0, 3:7],
                )
                robot_positions.append(positions)
                robot_orientations.append(orientations)
            robot_positions_array = np.asarray(robot_positions, dtype=np.float64)
            robot_orientations_array = np.asarray(robot_orientations, dtype=np.float64)
            names = tuple(get_name_from_label(label) for label in builder.body_label)
            parents = _newton_body_parent_indices(
                builder.body_count,
                tuple(int(parent) for parent in builder.joint_parent),
                tuple(int(child) for child in builder.joint_child),
            )
            return (
                names,
                parents,
                np.concatenate((robot_positions_array, robot_orientations_array), axis=-1),
                robot_positions_array,
                tuple(scaler.mapped_joints),
                tuple(int(parent) for parent in scaler.mapped_joint_parents),
                np.stack([_scaled_joint_positions(frame) for frame in scaled_global]),
                np.stack([_scaled_joint_orientations(frame) for frame in scaled_global]),
            )

        def robot_fk(
            output_buffers: list[object], pipeline: object, source_buffer: object
        ) -> tuple[object, ...]:
            from soma_retargeter.animation.skeleton import SkeletonInstance

            builder = newton.ModelBuilder()
            builder.add_world(pipeline.robot_builder, xform=wp.transform_identity())
            model = builder.finalize()
            state = model.state()
            joint_names = tuple(get_name_from_label(label) for label in builder.body_label)
            parent_indices = _newton_body_parent_indices(
                builder.body_count,
                tuple(int(parent) for parent in builder.joint_parent),
                tuple(int(child) for child in builder.joint_child),
            )
            body_values: list[np.ndarray] = []
            body_positions: list[np.ndarray] = []
            scaler = pipeline.human_robot_scaler
            scaled_names: tuple[str, ...] | None = None
            scaled_parents: tuple[int, ...] | None = None
            scaled_positions: list[np.ndarray] = []
            scaled_orientations: list[np.ndarray] = []
            for frame in output_buffers[0].data:
                wp.copy(model.joint_q, wp.array(frame, dtype=wp.float32))
                newton.eval_fk(model, model.joint_q, model.joint_qd, state)
                body_transforms = np.array(state.body_q.numpy(), dtype=np.float64, copy=True)
                body_values.append(body_transforms)
                body_positions.append(body_transforms[:, :3])
            for local_pose in source_buffer.local_transforms:
                instance = SkeletonInstance(
                    source_buffer.skeleton,
                    wp.vec3(0.0, 0.0, 0.0),
                    wp.transform_identity(),
                )
                instance.set_local_transforms(local_pose)
                scaled_skeleton = scaler.create_scaled_skeleton(instance)
                scaled_names = tuple(scaled_skeleton.joint_names)
                scaled_parents = tuple(int(parent) for parent in scaled_skeleton.parent_indices)
                global_transforms = scaled_skeleton.compute_global_transforms(
                    scaled_skeleton.reference_local_transforms
                )
                scaled_positions.append(_scaled_joint_positions(global_transforms))
                scaled_orientations.append(_scaled_joint_orientations(global_transforms))
            scaled_global_transforms = np.concatenate(
                (np.stack(scaled_positions), np.stack(scaled_orientations)), axis=-1
            )
            aligned_positions, aligned_orientations = _align_robot_motion_to_source_roots(
                np.stack(body_positions),
                np.stack(body_values)[:, :, 3:7],
                scaled_global_transforms,
            )
            body_positions = list(aligned_positions)
            body_values = list(np.concatenate((aligned_positions, aligned_orientations), axis=-1))
            return (
                joint_names,
                parent_indices,
                np.stack(body_values),
                np.stack(body_positions),
                scaled_names or (),
                scaled_parents or (),
                np.stack(scaled_positions),
                np.stack(scaled_orientations),
            )

        return cls(
            load_bvh,
            pipeline_factory,
            robot_fk,
            catalog_loader,
            device_scope=lambda device: wp.ScopedDevice(device),
            source_root_offset_factory=lambda: SpaceConverter(
                get_facing_direction_type_from_str("Mujoco")
            ).transform(wp.transform_identity()),
            preview_runner=preview_fk,
        )


__all__ = ["SomaRetargetAdapter", "SomaRetargetError"]
