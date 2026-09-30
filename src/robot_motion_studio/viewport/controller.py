"""Frame data adapter consumed by the native Qt Quick skeleton canvas."""

from __future__ import annotations

from PySide6.QtCore import Property, QObject, Signal, Slot

from robot_motion_studio.core.models import SkeletonDefinition, SkeletonMotion


class ViewportController(QObject):
    """Expose one motion frame and camera options to the viewport renderer."""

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
        """Replace displayed motion and reset the viewport frame to zero."""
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
        """Display a clamped frame from the currently loaded motion."""
        if self._motion is None:
            return
        self._frame_index = min(self._motion.frame_count - 1, max(0, int(frame)))
        self.frameChanged.emit()

    @Slot()
    def reset_camera(self) -> None:
        """Ask the QML renderer to restore its default camera transform."""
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
