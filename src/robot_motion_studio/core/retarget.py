"""Dependency-free request and result models for optional motion retargeting."""

from __future__ import annotations

import copy
from dataclasses import dataclass
from math import isfinite
from typing import Literal

import numpy as np


def _frame_indices(values: tuple[int, ...], name: str) -> tuple[int, ...]:
    result = tuple(values)
    if not result:
        raise ValueError(f"{name} must not be empty")
    if any(isinstance(frame, bool) or not isinstance(frame, int) or frame < 0 for frame in result):
        raise ValueError(f"{name} must contain non-negative integers")
    return result


@dataclass(frozen=True, slots=True)
class RetargetRequest:
    """Immutable description of one skeleton preview, frame fit, or Clip retarget request."""

    request_id: int
    config_revision: int
    motion_path: str
    clip_id: str
    source_frame_indices: tuple[int, ...]
    timeline_frame_indices: tuple[int, ...]
    sample_rate: float
    target: str
    config: dict[str, object]
    operation: Literal["preview", "fit_frame", "retarget_clip"]

    def __post_init__(self) -> None:
        if self.request_id <= 0 or self.config_revision < 0:
            raise ValueError("request_id must be positive and config_revision non-negative")
        if not self.motion_path.strip() or not self.clip_id.strip():
            raise ValueError("motion_path and clip_id must not be empty")
        if not self.target.strip():
            raise ValueError("target must not be empty")
        if not isfinite(self.sample_rate) or self.sample_rate <= 0.0:
            raise ValueError("sample_rate must be finite and positive")
        if self.operation not in ("preview", "fit_frame", "retarget_clip"):
            raise ValueError("operation must be preview, fit_frame, or retarget_clip")
        source_frames = _frame_indices(self.source_frame_indices, "source_frame_indices")
        timeline_frames = _frame_indices(self.timeline_frame_indices, "timeline_frame_indices")
        if len(source_frames) != len(timeline_frames):
            raise ValueError("source and timeline frame indices must be aligned")
        object.__setattr__(self, "source_frame_indices", source_frames)
        object.__setattr__(self, "timeline_frame_indices", timeline_frames)
        object.__setattr__(self, "config", dict(self.config))


@dataclass(frozen=True, slots=True)
class RetargetResult:
    """RMS-owned numeric robot animation and hierarchy returned by a worker."""

    request_id: int
    config_revision: int
    motion_path: str
    clip_id: str
    source_frame_indices: tuple[int, ...]
    timeline_frame_indices: tuple[int, ...]
    joint_names: tuple[str, ...]
    parent_indices: tuple[int, ...]
    joint_values: np.ndarray
    joint_positions: np.ndarray
    sample_rate: float
    scaled_joint_names: tuple[str, ...] | None = None
    scaled_parent_indices: tuple[int, ...] | None = None
    scaled_joint_positions: np.ndarray | None = None
    scaled_joint_orientations: np.ndarray | None = None

    def __post_init__(self) -> None:
        if self.request_id <= 0 or self.config_revision < 0:
            raise ValueError("request_id must be positive and config_revision non-negative")
        if not self.motion_path.strip() or not self.clip_id.strip():
            raise ValueError("motion_path and clip_id must not be empty")
        if not isfinite(self.sample_rate) or self.sample_rate <= 0.0:
            raise ValueError("sample_rate must be finite and positive")

        source_frames = _frame_indices(self.source_frame_indices, "source_frame_indices")
        timeline_frames = _frame_indices(self.timeline_frame_indices, "timeline_frame_indices")
        if len(source_frames) != len(timeline_frames):
            raise ValueError("source and timeline frame indices must be aligned")
        joint_names = tuple(self.joint_names)
        parent_indices = tuple(self.parent_indices)
        joint_count = len(joint_names)
        if joint_count == 0 or any(not name for name in joint_names):
            raise ValueError("joint_names must contain named joints")
        if len(set(joint_names)) != joint_count:
            raise ValueError("joint_names must be unique")
        if len(parent_indices) != joint_count:
            raise ValueError("parent_indices must match joint_names")
        if any(
            isinstance(parent, bool) or not isinstance(parent, int) for parent in parent_indices
        ):
            raise ValueError("parent indices must be integers")
        if parent_indices[0] != -1 or any(
            parent < 0 or parent >= index for index, parent in enumerate(parent_indices[1:], 1)
        ):
            raise ValueError("parents must be parent-first with root parent -1")

        joint_values = np.array(self.joint_values, dtype=np.float64, copy=True)
        joint_positions = np.array(self.joint_positions, dtype=np.float64, copy=True)
        frame_count = len(source_frames)
        if joint_values.ndim != 3 or joint_values.shape[:2] != (frame_count, joint_count):
            raise ValueError("joint_values must have shape [frames, joints, channels]")
        if joint_values.shape[2] == 0:
            raise ValueError("joint_values must contain at least one channel")
        if joint_positions.shape != (frame_count, joint_count, 3):
            raise ValueError("joint_positions must have shape [frames, joints, 3]")
        if not np.isfinite(joint_values).all() or not np.isfinite(joint_positions).all():
            raise ValueError("joint arrays must contain only finite values")
        joint_values.setflags(write=False)
        joint_positions.setflags(write=False)

        scaled_fields = (
            self.scaled_joint_names,
            self.scaled_parent_indices,
            self.scaled_joint_positions,
            self.scaled_joint_orientations,
        )
        scaled_names: tuple[str, ...] | None = None
        scaled_parents: tuple[int, ...] | None = None
        scaled_positions: np.ndarray | None = None
        scaled_orientations: np.ndarray | None = None
        if any(value is not None for value in scaled_fields):
            if any(value is None for value in scaled_fields):
                raise ValueError("scaled skeleton fields must be provided together")
            scaled_names = tuple(self.scaled_joint_names or ())
            scaled_parents = tuple(self.scaled_parent_indices or ())
            scaled_count = len(scaled_names)
            if scaled_count == 0 or any(not name for name in scaled_names):
                raise ValueError("scaled_joint_names must contain named joints")
            if len(set(scaled_names)) != scaled_count or len(scaled_parents) != scaled_count:
                raise ValueError("scaled joint hierarchy dimensions do not match")
            if any(
                isinstance(parent, bool) or not isinstance(parent, int) for parent in scaled_parents
            ):
                raise ValueError("scaled parent indices must be integers")
            if scaled_parents[0] != -1 or any(
                parent < 0 or parent >= index for index, parent in enumerate(scaled_parents[1:], 1)
            ):
                raise ValueError("scaled parents must be parent-first with root parent -1")
            scaled_positions = np.array(self.scaled_joint_positions, dtype=np.float64, copy=True)
            if scaled_positions.shape != (frame_count, scaled_count, 3):
                raise ValueError(
                    "scaled_joint_positions must have shape [frames, scaled_joints, 3]"
                )
            if not np.isfinite(scaled_positions).all():
                raise ValueError("scaled_joint_positions must contain only finite values")
            scaled_orientations = np.array(
                self.scaled_joint_orientations, dtype=np.float64, copy=True
            )
            if scaled_orientations.shape != (frame_count, scaled_count, 4):
                raise ValueError(
                    "scaled_joint_orientations must have shape [frames, scaled_joints, 4]"
                )
            if not np.isfinite(scaled_orientations).all():
                raise ValueError("scaled_joint_orientations must contain only finite values")
            norms = np.linalg.norm(scaled_orientations, axis=-1, keepdims=True)
            if np.any(norms <= np.finfo(np.float64).eps):
                raise ValueError("scaled_joint_orientations must contain non-zero quaternions")
            scaled_orientations /= norms
            scaled_positions.setflags(write=False)
            scaled_orientations.setflags(write=False)

        object.__setattr__(self, "source_frame_indices", source_frames)
        object.__setattr__(self, "timeline_frame_indices", timeline_frames)
        object.__setattr__(self, "joint_names", joint_names)
        object.__setattr__(self, "parent_indices", parent_indices)
        object.__setattr__(self, "joint_values", joint_values)
        object.__setattr__(self, "joint_positions", joint_positions)
        object.__setattr__(self, "scaled_joint_names", scaled_names)
        object.__setattr__(self, "scaled_parent_indices", scaled_parents)
        object.__setattr__(self, "scaled_joint_positions", scaled_positions)
        object.__setattr__(self, "scaled_joint_orientations", scaled_orientations)


@dataclass(frozen=True, slots=True)
class RetargetFailure:
    """Safe-to-display worker failure without internal traceback details."""

    request_id: int
    config_revision: int
    message: str

    def __post_init__(self) -> None:
        if self.request_id <= 0 or self.config_revision < 0:
            raise ValueError("request_id must be positive and config_revision non-negative")
        if not self.message.strip():
            raise ValueError("message must not be empty")


@dataclass(frozen=True, slots=True)
class RetargetTargetConfig:
    """Fork-owned defaults for one configured robot target."""

    name: str
    retargeter_config: dict[str, object]
    scaler_config: dict[str, object]

    def __post_init__(self) -> None:
        if not self.name.strip():
            raise ValueError("target name must not be empty")
        object.__setattr__(self, "retargeter_config", copy.deepcopy(self.retargeter_config))
        object.__setattr__(self, "scaler_config", copy.deepcopy(self.scaler_config))


@dataclass(frozen=True, slots=True)
class RetargetCatalog:
    """Spawn-worker response containing supported SOMA targets and their defaults."""

    targets: tuple[RetargetTargetConfig, ...]
    error: str = ""

    def __post_init__(self) -> None:
        targets = tuple(self.targets)
        if any(not isinstance(target, RetargetTargetConfig) for target in targets):
            raise ValueError("targets must contain RetargetTargetConfig values")
        if len({target.name for target in targets}) != len(targets):
            raise ValueError("target names must be unique")
        object.__setattr__(self, "targets", targets)


__all__ = [
    "RetargetCatalog",
    "RetargetFailure",
    "RetargetRequest",
    "RetargetResult",
    "RetargetTargetConfig",
]
