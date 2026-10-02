"""Adapter between RMS-owned frame requests and the optional SOMA pipeline."""

from __future__ import annotations

from collections.abc import Callable
from math import isclose

import numpy as np

from robot_motion_studio.core.retarget import RetargetRequest, RetargetResult


class SomaRetargetError(RuntimeError):
    """Actionable retargeting error with backend traceback kept out of UI data."""


class SomaRetargetAdapter:
    """Run one RMS frame selection through the installed SOMA pipeline."""

    def __init__(
        self,
        load_bvh: Callable[[str], tuple[object, object]],
        pipeline_factory: Callable[..., object],
        robot_fk: Callable[..., tuple[object, ...]],
    ) -> None:
        self._load_bvh = load_bvh
        self._pipeline_factory = pipeline_factory
        self._robot_fk = robot_fk

    def run(self, request: RetargetRequest) -> RetargetResult:
        """Retarget exactly the requested source poses and convert them to FK data."""
        try:
            skeleton, source_buffer = self._load_bvh(request.motion_path)
            source_frames = np.asarray(request.source_frame_indices, dtype=np.int64)
            if source_frames.max() >= source_buffer.num_frames:
                raise SomaRetargetError("selected source frame is outside the BVH motion")
            if not isclose(float(source_buffer.sample_rate), request.sample_rate, rel_tol=1e-6):
                raise SomaRetargetError("request sample rate does not match the BVH motion")

            selected_transforms = np.array(source_buffer.local_transforms[source_frames], copy=True)
            selected_buffer = type(source_buffer)(
                skeleton,
                len(source_frames),
                source_buffer.sample_rate,
                local_transforms=selected_transforms,
            )
            pipeline = self._pipeline_factory(
                skeleton,
                "soma",
                request.target,
                dict(request.config) or None,
            )
            # An empty offsets list deliberately asks the fork to use its documented identity offsets.
            pipeline.add_input_motions([selected_buffer], [], True)
            output_buffers = pipeline.execute()
            if not output_buffers or len(output_buffers) != 1:
                raise SomaRetargetError("SOMA pipeline did not return exactly one animation")
            output = output_buffers[0]
            if output.num_frames != len(source_frames):
                raise SomaRetargetError(
                    f"SOMA pipeline returned {output.num_frames} frames; "
                    f"expected {len(source_frames)}"
                )
            if not isclose(float(output.sample_rate), request.sample_rate, rel_tol=1e-6):
                raise SomaRetargetError("SOMA pipeline changed the source sample rate")

            fk_data = self._robot_fk(output_buffers, pipeline, selected_buffer)
            if len(fk_data) != 7:
                raise SomaRetargetError("robot FK conversion did not return both skeleton layers")
            (
                names,
                parents,
                joint_values,
                joint_positions,
                scaled_names,
                scaled_parents,
                scaled_positions,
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
                sample_rate=float(output.sample_rate),
                scaled_joint_names=tuple(scaled_names),
                scaled_parent_indices=tuple(scaled_parents),
                scaled_joint_positions=scaled_positions,
            )
        except SomaRetargetError:
            raise
        except Exception as error:
            raise SomaRetargetError(str(error) or "SOMA retargeting failed") from error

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
            from soma_retargeter.pipelines.utils import get_retargeter_config
            from soma_retargeter.utils.newton_utils import get_name_from_label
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
                config.update(overrides)
            return SomaRetargetingPipeline(skeleton, source_type, target, config)

        def robot_fk(
            output_buffers: list[object], pipeline: object, source_buffer: object
        ) -> tuple[object, ...]:
            from soma_retargeter.animation.skeleton import SkeletonInstance

            builder = newton.ModelBuilder()
            builder.add_world(pipeline.robot_builder, xform=wp.transform_identity())
            model = builder.finalize()
            state = model.state()
            joint_names = tuple(get_name_from_label(label) for label in builder.body_label)
            parent_indices = tuple(int(parent) for parent in builder.body_parent)
            body_values: list[np.ndarray] = []
            body_positions: list[np.ndarray] = []
            scaler = pipeline.human_robot_scaler
            scaled_names: tuple[str, ...] | None = None
            scaled_parents: tuple[int, ...] | None = None
            scaled_positions: list[np.ndarray] = []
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
                scaled_positions.append(
                    np.asarray([tuple(transform.p) for transform in global_transforms])
                )
            return (
                joint_names,
                parent_indices,
                np.stack(body_values),
                np.stack(body_positions),
                scaled_names or (),
                scaled_parents or (),
                np.stack(scaled_positions),
            )

        return cls(load_bvh, pipeline_factory, robot_fk)


__all__ = ["SomaRetargetAdapter", "SomaRetargetError"]
