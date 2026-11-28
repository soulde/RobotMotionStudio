"""Retarget-only comparison data for the Retarget workspace viewport."""

from __future__ import annotations

from collections.abc import Mapping

import numpy as np
from PySide6.QtCore import Property, QObject, Signal, Slot

from robot_motion_studio.core.retarget import RetargetResult
from robot_motion_studio.viewport.controller import SkeletonLayerView, _motion_for_positions


class RetargetViewportController(QObject):
    """Expose scaled-source and robot layers without source-view state."""

    frameChanged = Signal()
    cameraReset = Signal()
    retargetResultChanged = Signal()

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._timeline_frame = 0
        self._result: RetargetResult | None = None
        self._config: dict[str, object] = {}
        self._correspondences: list[dict[str, object]] = []
        self._selected_human_joint = ""
        self._correspondence_error = ""
        self._scaled_layer = SkeletonLayerView(self)
        self._robot_layer = SkeletonLayerView(self)
        self._scaled_layer.frameChanged.connect(self.frameChanged)
        self._robot_layer.frameChanged.connect(self.frameChanged)

    timelineFrame = Property(int, lambda self: self._timeline_frame, notify=frameChanged)
    scaledLayer = Property(QObject, lambda self: self._scaled_layer, constant=True)
    robotLayer = Property(QObject, lambda self: self._robot_layer, constant=True)
    viewMode = Property(str, lambda self: "retarget", constant=True)
    hasScaledLayer = Property(bool, lambda self: self._scaled_layer.available, notify=frameChanged)
    hasRobotLayer = Property(bool, lambda self: self._robot_layer.available, notify=frameChanged)
    visibleLayers = Property(
        "QVariantList", lambda self: self._visible_layers(), notify=frameChanged
    )
    correspondences = Property(
        "QVariantList", lambda self: self._correspondences, notify=frameChanged
    )
    selectedHumanJoint = Property(str, lambda self: self._selected_human_joint, notify=frameChanged)
    selectedTransform = Property(
        "QVariantList", lambda self: self._selected_transform(), notify=frameChanged
    )
    correspondenceError = Property(
        str, lambda self: self._correspondence_error, notify=frameChanged
    )

    @Slot(object, "QVariantMap")
    def set_comparison(self, result: RetargetResult | None, config: Mapping[str, object]) -> None:
        """Update changed comparison data without rebuilding cached layers per frame tick."""
        result_changed = result is not self._result
        normalized_config = dict(config)
        config_changed = normalized_config != self._config
        if not result_changed and not config_changed:
            return
        self._result = result
        self._config = normalized_config
        if result_changed and result is None:
            self._scaled_layer.clear()
            self._robot_layer.clear()
        elif result_changed:
            timeline_frames = result.timeline_frame_indices
            # Newton FK is Z-up; RMS's SOMA BVH viewport is Y-up. Apply the
            # inverse of SOMA's Y-up -> Newton Z-up source transform here so
            # robot bones and correspondence markers share the source view.
            newton_positions = np.asarray(result.joint_positions)
            robot_view_positions = np.stack(
                (
                    newton_positions[..., 0],
                    newton_positions[..., 2],
                    -newton_positions[..., 1],
                ),
                axis=-1,
            )
            robot_skeleton, robot_motion = _motion_for_positions(
                result.joint_names,
                result.parent_indices,
                robot_view_positions,
                result.sample_rate,
            )
            self._robot_layer.set_motion(robot_skeleton, robot_motion, timeline_frames)
            if (
                result.scaled_joint_names is not None
                and result.scaled_parent_indices is not None
                and result.scaled_joint_positions is not None
                and result.scaled_joint_orientations is not None
            ):
                scaled_skeleton, scaled_motion = _motion_for_positions(
                    result.scaled_joint_names,
                    result.scaled_parent_indices,
                    result.scaled_joint_positions,
                    result.sample_rate,
                    result.scaled_joint_orientations,
                )
                self._scaled_layer.set_motion(scaled_skeleton, scaled_motion, timeline_frames)
            else:
                self._scaled_layer.clear()
            self._robot_layer.set_timeline_frame(self._timeline_frame)
            self._scaled_layer.set_timeline_frame(self._timeline_frame)

        self._build_correspondences()
        self.frameChanged.emit()
        if result_changed:
            self.retargetResultChanged.emit()

    @Slot(int)
    def set_timeline_frame(self, frame: int) -> None:
        """Sample worker output at the shared application timeline frame."""
        self._timeline_frame = int(frame)
        self._robot_layer.set_timeline_frame(self._timeline_frame)
        self._scaled_layer.set_timeline_frame(self._timeline_frame)
        self.frameChanged.emit()

    @Slot(str)
    def select_correspondence(self, human_joint: str) -> None:
        selected = (
            human_joint
            if any(item["humanJoint"] == human_joint for item in self._correspondences)
            else ""
        )
        if selected != self._selected_human_joint:
            self._selected_human_joint = selected
            self.frameChanged.emit()

    @Slot()
    def reset_camera(self) -> None:
        """Request a reset from this workspace's own QML camera."""
        self.cameraReset.emit()

    def _visible_layers(self) -> list[str]:
        return [
            layer
            for layer, available in (
                ("scaled", self._scaled_layer.available),
                ("robot", self._robot_layer.available),
            )
            if available
        ]

    def _selected_transform(self) -> list[object]:
        scaler = self._config.get("scaler", {})
        if not isinstance(scaler, Mapping):
            return []
        offsets = scaler.get("human_joint_offsets", {})
        if not isinstance(offsets, Mapping):
            return []
        transform = offsets.get(self._selected_human_joint)
        return list(transform) if isinstance(transform, (list, tuple)) else []

    def _build_correspondences(self) -> None:
        result = self._result
        retargeter = self._config.get("retargeter", {})
        scaler = self._config.get("scaler", {})
        match_table = (
            retargeter.get("ik_match_table", {}) if isinstance(retargeter, Mapping) else {}
        )
        offsets = scaler.get("human_joint_offsets", {}) if isinstance(scaler, Mapping) else {}
        scaled_names = result.scaled_joint_names if result else None
        robot_names = result.joint_names if result else ()
        if not isinstance(match_table, Mapping) or not isinstance(offsets, Mapping):
            self._correspondences = []
            self._correspondence_error = "Target mapping or scaler offsets are not valid objects."
            self._selected_human_joint = ""
            return

        correspondences: list[dict[str, object]] = []
        errors: list[str] = []
        if scaled_names is not None and result is not None:
            scaled_lookup = {name: index for index, name in enumerate(scaled_names)}
            robot_lookup = {name: index for index, name in enumerate(robot_names)}
            for human_joint, mapping in match_table.items():
                if human_joint not in offsets:
                    continue
                if human_joint not in scaled_lookup or not isinstance(mapping, Mapping):
                    errors.append(f"Invalid source mapping for {human_joint}.")
                    continue
                translation_body = str(mapping.get("t_body", ""))
                rotation_body = str(mapping.get("r_body", ""))
                translation_index = (
                    robot_lookup.get(translation_body, -1) if translation_body else -1
                )
                rotation_index = robot_lookup.get(rotation_body, -1) if rotation_body else -1
                if (translation_body and translation_index < 0) or (
                    rotation_body and rotation_index < 0
                ):
                    missing = translation_body if translation_index < 0 else rotation_body
                    errors.append(f"Mapped robot body not found: {missing}.")
                    continue
                if translation_index < 0 and rotation_index < 0:
                    continue
                correspondences.append(
                    {
                        "humanJoint": str(human_joint),
                        "sourceIndex": scaled_lookup[human_joint],
                        "translationRobotIndex": translation_index,
                        "rotationRobotIndex": rotation_index,
                    }
                )
        self._correspondences = correspondences
        self._correspondence_error = " ".join(errors)
        if self._selected_human_joint and not any(
            item["humanJoint"] == self._selected_human_joint for item in correspondences
        ):
            self._selected_human_joint = ""


__all__ = ["RetargetViewportController"]
