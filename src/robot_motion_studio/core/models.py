"""Validated data models shared by the application layers."""

from __future__ import annotations

from dataclasses import dataclass
from math import isfinite
from pathlib import Path

import numpy as np
from numpy.typing import NDArray

FloatArray = NDArray[np.float64]
IntArray = NDArray[np.int64]


@dataclass(frozen=True, slots=True)
class MotionInfo:
    """Lightweight information about one indexed motion file."""

    path: Path
    name: str
    relative_path: Path
    frame_count: int
    fps: float
    duration: float

    def __post_init__(self) -> None:
        if not self.name.strip():
            raise ValueError("motion name must not be empty")
        if self.frame_count <= 0:
            raise ValueError("frame_count must be positive")
        if not isfinite(self.fps) or self.fps <= 0.0:
            raise ValueError("fps must be finite and positive")
        if not isfinite(self.duration) or self.duration <= 0.0:
            raise ValueError("duration must be finite and positive")


@dataclass(frozen=True, slots=True)
class SkeletonDefinition:
    """Parent-first skeleton topology and rest offsets."""

    joint_names: list[str]
    parents: IntArray
    rest_offsets: FloatArray

    def __post_init__(self) -> None:
        joint_count = len(self.joint_names)
        parents = np.asarray(self.parents, dtype=np.int64)
        offsets = np.asarray(self.rest_offsets, dtype=np.float64)
        if joint_count == 0 or any(not name for name in self.joint_names):
            raise ValueError("skeleton must contain named joints")
        if len(set(self.joint_names)) != joint_count:
            raise ValueError("joint names must be unique")
        if parents.shape != (joint_count,) or offsets.shape != (joint_count, 3):
            raise ValueError("skeleton array shape does not match joint count")
        if parents[0] != -1 or np.any(parents[1:] < 0) or np.any(parents >= np.arange(joint_count)):
            raise ValueError("parents must be parent-first with root parent -1")
        if not np.isfinite(offsets).all():
            raise ValueError("rest offsets must be finite")
        object.__setattr__(self, "parents", parents)
        object.__setattr__(self, "rest_offsets", offsets)


@dataclass(frozen=True, slots=True)
class SkeletonMotion:
    """Sampled local and global skeleton poses for a motion clip."""

    fps: float
    local_positions: FloatArray
    local_rotations: FloatArray
    global_positions: FloatArray
    global_rotations: FloatArray

    def __post_init__(self) -> None:
        if not isfinite(self.fps) or self.fps <= 0.0:
            raise ValueError("fps must be finite and positive")
        arrays = {
            "local_positions": np.asarray(self.local_positions, dtype=np.float64),
            "local_rotations": np.asarray(self.local_rotations, dtype=np.float64),
            "global_positions": np.asarray(self.global_positions, dtype=np.float64),
            "global_rotations": np.asarray(self.global_rotations, dtype=np.float64),
        }
        local_positions = arrays["local_positions"]
        if local_positions.ndim != 3 or local_positions.shape[-1] != 3:
            raise ValueError("pose arrays must have shape [frames, joints, 3 or 4]")
        frames, joints, _ = local_positions.shape
        expected = {
            "local_positions": (frames, joints, 3),
            "local_rotations": (frames, joints, 4),
            "global_positions": (frames, joints, 3),
            "global_rotations": (frames, joints, 4),
        }
        for name, array in arrays.items():
            if array.shape != expected[name]:
                raise ValueError(f"{name} shape must be {expected[name]}, got {array.shape}")
            if not np.isfinite(array).all():
                raise ValueError(f"{name} must contain only finite values")
            object.__setattr__(self, name, array)
        if frames <= 0 or joints <= 0:
            raise ValueError("motion must contain at least one frame and one joint")

    @property
    def frame_count(self) -> int:
        return int(self.local_positions.shape[0])

    @property
    def joint_count(self) -> int:
        return int(self.local_positions.shape[1])

    @property
    def duration(self) -> float:
        return self.frame_count / self.fps


@dataclass(frozen=True, slots=True)
class PlaybackState:
    """A consistent immutable snapshot of the master playback clock."""

    current_time: float
    current_frame: int
    duration: float
    total_frames: int
    fps: float
    speed: float
    playing: bool
    direction: int

    def __post_init__(self) -> None:
        if self.total_frames <= 0:
            raise ValueError("total_frames must be positive")
        if not 0 <= self.current_frame < self.total_frames:
            raise ValueError("current_frame is outside the clip")
        if not isfinite(self.current_time) or self.current_time < 0.0:
            raise ValueError("current_time must be finite and non-negative")
        if not isfinite(self.duration) or self.duration <= 0.0:
            raise ValueError("duration must be finite and positive")
        if not isfinite(self.fps) or self.fps <= 0.0:
            raise ValueError("fps must be finite and positive")
        if not isfinite(self.speed) or self.speed <= 0.0:
            raise ValueError("speed must be finite and positive")
        if self.direction not in (-1, 1):
            raise ValueError("direction must be -1 or 1")
