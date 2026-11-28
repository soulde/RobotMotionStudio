"""Frame data adapters for source, scaled-source, and target robot skeletons."""

from __future__ import annotations

from bisect import bisect_left

import numpy as np
from PySide6.QtCore import Property, QObject, Signal, Slot

from robot_motion_studio.core.models import SkeletonDefinition, SkeletonMotion


class SkeletonLayerView(QObject):
    """Expose one independently sampled skeleton layer to a Qt Quick Canvas."""

    frameChanged = Signal()

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._skeleton: SkeletonDefinition | None = None
        self._motion: SkeletonMotion | None = None
        self._frame_index = -1
        self._timeline_to_frame: dict[int, int] = {}
        self._timeline_frames: tuple[int, ...] = ()
        self._timeline_frame = -1
        self._scene_span = 1.0
        self._follow_root = False

    jointNames = Property(
        "QVariantList",
        lambda self: self._skeleton.joint_names if self._is_sampled() else [],
        notify=frameChanged,
    )
    jointParents = Property(
        "QVariantList",
        lambda self: self._skeleton.parents.tolist() if self._is_sampled() else [],
        notify=frameChanged,
    )
    jointPositions = Property("QVariantList", lambda self: self._positions(), notify=frameChanged)
    jointOrientations = Property(
        "QVariantList", lambda self: self._orientations(), notify=frameChanged
    )
    frameIndex = Property(int, lambda self: self._frame_index, notify=frameChanged)
    sceneSpan = Property(float, lambda self: self._scene_span, notify=frameChanged)
    followRoot = Property(bool, lambda self: self._follow_root, notify=frameChanged)
    available = Property(bool, lambda self: self._is_sampled(), notify=frameChanged)

    def set_motion(
        self,
        skeleton: SkeletonDefinition,
        motion: SkeletonMotion,
        timeline_frames: tuple[int, ...],
    ) -> None:
        if len(skeleton.joint_names) != motion.joint_count:
            raise ValueError("skeleton and motion joint counts differ")
        if len(timeline_frames) != motion.frame_count:
            raise ValueError("timeline frame mapping must match the motion frame count")
        self._skeleton = skeleton
        self._motion = motion
        self._timeline_to_frame = {frame: index for index, frame in enumerate(timeline_frames)}
        self._timeline_frames = tuple(timeline_frames)
        self._set_timeline_frame(self._timeline_frame)
        self._update_scene_span()
        self.frameChanged.emit()

    def clear(self) -> None:
        self._skeleton = None
        self._motion = None
        self._frame_index = -1
        self._timeline_to_frame = {}
        self._timeline_frames = ()
        self._scene_span = 1.0
        self.frameChanged.emit()

    def set_timeline_frame(self, frame: int) -> None:
        self._set_timeline_frame(int(frame))
        self.frameChanged.emit()

    def set_follow_root(self, enabled: bool) -> None:
        self._follow_root = enabled
        self.frameChanged.emit()

    def _set_timeline_frame(self, frame: int) -> None:
        self._timeline_frame = frame
        frame_index = self._timeline_to_frame.get(frame)
        if frame_index is None and self._timeline_frames:
            insertion = bisect_left(self._timeline_frames, frame)
            candidates = self._timeline_frames[
                max(0, insertion - 1) : min(len(self._timeline_frames), insertion + 1)
            ]
            nearest = min(candidates, key=lambda candidate: abs(candidate - frame))
            frame_index = self._timeline_to_frame[nearest]
        self._frame_index = frame_index if frame_index is not None else -1

    def _is_sampled(self) -> bool:
        return (
            self._skeleton is not None
            and self._motion is not None
            and 0 <= self._frame_index < self._motion.frame_count
        )

    def _positions(self) -> list[list[float]]:
        if not self._is_sampled():
            return []
        assert self._motion is not None
        return self._motion.global_positions[self._frame_index].tolist()

    def _orientations(self) -> list[list[float]]:
        if not self._is_sampled():
            return []
        assert self._motion is not None
        return self._motion.global_rotations[self._frame_index].tolist()

    def _update_scene_span(self) -> None:
        if self._motion is None:
            self._scene_span = 1.0
            return
        relative_positions = self._motion.global_positions - self._motion.global_positions[:, :1]
        self._scene_span = max(1.0, float(abs(relative_positions).max()))


class ViewportController(QObject):
    """Expose only the currently selected source motion to the source viewport."""

    frameChanged = Signal()
    cameraReset = Signal()
    followRootChanged = Signal()

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._skeleton: SkeletonDefinition | None = None
        self._motion: SkeletonMotion | None = None
        self._frame_index = 0
        self._follow_root = False
        self._scene_span = 1.0

    jointNames = Property(
        "QVariantList",
        lambda self: self._skeleton.joint_names if self._skeleton else [],
        notify=frameChanged,
    )
    jointParents = Property(
        "QVariantList",
        lambda self: self._skeleton.parents.tolist() if self._skeleton else [],
        notify=frameChanged,
    )
    jointPositions = Property("QVariantList", lambda self: self._positions(), notify=frameChanged)
    frameIndex = Property(int, lambda self: self._frame_index, notify=frameChanged)
    sceneSpan = Property(float, lambda self: self._scene_span, notify=frameChanged)
    followRoot = Property(bool, lambda self: self._follow_root, notify=followRootChanged)

    def set_motion(self, skeleton: SkeletonDefinition, motion: SkeletonMotion) -> None:
        """Replace the source motion and reset its visible frame."""
        if len(skeleton.joint_names) != motion.joint_count:
            raise ValueError("skeleton and motion joint counts differ")
        self._skeleton = skeleton
        self._motion = motion
        self._frame_index = 0
        root_positions = motion.global_positions[:, :1, :]
        relative_positions = motion.global_positions - root_positions
        self._scene_span = max(1.0, float(abs(relative_positions).max()))
        self.frameChanged.emit()

    @Slot()
    def clear(self) -> None:
        self._skeleton = None
        self._motion = None
        self._frame_index = 0
        self._scene_span = 1.0
        self.frameChanged.emit()

    @Slot(int)
    def set_frame(self, frame: int) -> None:
        """Display a clamped source-motion frame."""
        if self._motion is None:
            return
        self._frame_index = min(self._motion.frame_count - 1, max(0, int(frame)))
        self.frameChanged.emit()

    @Slot()
    def reset_camera(self) -> None:
        self.cameraReset.emit()

    @Slot(bool)
    def set_follow_root(self, enabled: bool) -> None:
        if self._follow_root != enabled:
            self._follow_root = enabled
            self.followRootChanged.emit()

    def _positions(self) -> list[list[float]]:
        if self._motion is None:
            return []
        return self._motion.global_positions[self._frame_index].tolist()


def _motion_for_positions(
    joint_names: tuple[str, ...],
    parents: tuple[int, ...],
    global_positions: np.ndarray,
    sample_rate: float,
    global_orientations: np.ndarray | None = None,
) -> tuple[SkeletonDefinition, SkeletonMotion]:
    positions = np.asarray(global_positions, dtype=np.float64)
    local_positions = positions.copy()
    for joint, parent in enumerate(parents):
        if parent >= 0:
            local_positions[:, joint] -= positions[:, parent]
    rotations = np.zeros((*positions.shape[:2], 4), dtype=np.float64)
    rotations[..., 3] = 1.0
    if global_orientations is not None:
        rotations = np.asarray(global_orientations, dtype=np.float64)
    skeleton = SkeletonDefinition(
        joint_names=list(joint_names),
        parents=np.asarray(parents, dtype=np.int64),
        rest_offsets=local_positions[0],
    )
    motion = SkeletonMotion(
        sample_rate,
        local_positions,
        rotations,
        positions,
        rotations,
    )
    return skeleton, motion


__all__ = ["SkeletonLayerView", "ViewportController", "_motion_for_positions"]
