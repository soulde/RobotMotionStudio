"""User-local retarget settings with strict filtering against fork defaults."""

from __future__ import annotations

import copy
import math
from collections.abc import Mapping

from PySide6.QtCore import QSettings


class RetargetPreferences:
    """Persist target selection and supported config overrides outside projects."""

    GROUP = "retarget"

    def __init__(self, settings: QSettings | None = None) -> None:
        self._settings = settings or QSettings(
            QSettings.Format.IniFormat,
            QSettings.Scope.UserScope,
            "RobotMotionStudio",
            "RobotMotionStudio",
        )

    @property
    def target_name(self) -> str:
        return str(self._settings.value(f"{self.GROUP}/target", ""))

    def set_target_name(self, name: str) -> None:
        self._settings.setValue(f"{self.GROUP}/target", name.strip())
        self._settings.sync()

    def overrides_for_target(
        self, target: str, defaults: Mapping[str, object]
    ) -> dict[str, object]:
        raw = self._settings.value(self._overrides_key(target), {})
        if not isinstance(raw, Mapping):
            return {}
        filtered: dict[str, object] = {}
        for path, value in _iter_leaves(raw):
            default = _value_at(defaults, path)
            if default is not _MISSING and _valid_override(path, value, default):
                _set_at(filtered, path, _coerce(value, default))
        return filtered

    def effective_config(self, target: str, defaults: Mapping[str, object]) -> dict[str, object]:
        result = copy.deepcopy(dict(defaults))
        _merge(result, self.overrides_for_target(target, defaults))
        return result

    def set_override(
        self,
        target: str,
        path: str,
        value: object,
        defaults: Mapping[str, object],
    ) -> bool:
        parts = tuple(part.strip() for part in path.split("."))
        if not target.strip() or any(not part for part in parts):
            return False
        normalized = ".".join(parts)
        default = _value_at(defaults, normalized)
        if default is _MISSING or not _valid_override(normalized, value, default):
            return False

        overrides = self.overrides_for_target(target, defaults)
        if _coerce(value, default) == default:
            _delete_at(overrides, normalized)
        else:
            _set_at(overrides, normalized, _coerce(value, default))
        self._settings.setValue(self._overrides_key(target), overrides)
        self._settings.sync()
        return True

    def _overrides_key(self, target: str) -> str:
        return f"{self.GROUP}/targets/{target}/overrides"


_MISSING = object()


def _value_at(values: Mapping[str, object], path: str) -> object:
    current: object = values
    for key in path.split("."):
        if not isinstance(current, Mapping) or key not in current:
            return _MISSING
        current = current[key]
    return current


def _set_at(values: dict[str, object], path: str, value: object) -> None:
    parts = path.split(".")
    current = values
    for part in parts[:-1]:
        child = current.setdefault(part, {})
        if not isinstance(child, dict):
            return
        current = child
    current[parts[-1]] = value


def _delete_at(values: dict[str, object], path: str) -> None:
    parts = path.split(".")
    current = values
    parents: list[tuple[dict[str, object], str]] = []
    for part in parts[:-1]:
        child = current.get(part)
        if not isinstance(child, dict):
            return
        parents.append((current, part))
        current = child
    current.pop(parts[-1], None)
    for parent, part in reversed(parents):
        if not parent[part]:
            parent.pop(part)


def _iter_leaves(values: Mapping[str, object], prefix: str = ""):
    for key, value in values.items():
        path = f"{prefix}.{key}" if prefix else str(key)
        if isinstance(value, Mapping):
            yield from _iter_leaves(value, path)
        else:
            yield path, value


def _valid_override(path: str, value: object, default: object) -> bool:
    if path.startswith("scaler.human_joint_offsets."):
        return _valid_joint_offset(value) and _valid_joint_offset(default)
    if path == "retargeter.ik_iterations":
        return isinstance(value, int) and not isinstance(value, bool) and value > 0
    if path in (
        "retargeter.joint_limit_weight",
        "retargeter.smooth_joint_filter_weight",
        "scaler.human_scale_ratio",
    ) or path.endswith((".t_weight", ".r_weight")):
        return (
            isinstance(value, (int, float))
            and not isinstance(value, bool)
            and math.isfinite(float(value))
            and (float(value) > 0 if path == "scaler.human_scale_ratio" else float(value) >= 0)
        )
    if path.endswith((".t_body", ".r_body")):
        return isinstance(value, str) and bool(value.strip())
    return False


def _coerce(value: object, default: object) -> object:
    if isinstance(default, list) and len(default) == 2 and _valid_joint_offset(default):
        return _normalize_joint_offset(value)
    if isinstance(default, float) and isinstance(value, (int, float)):
        return float(value)
    return value


def _valid_joint_offset(value: object) -> bool:
    if not isinstance(value, (list, tuple)) or len(value) != 2:
        return False
    translation, rotation = value
    if not isinstance(translation, (list, tuple)) or len(translation) != 3:
        return False
    if not isinstance(rotation, (list, tuple)) or len(rotation) != 4:
        return False
    numbers = (*translation, *rotation)
    if any(
        isinstance(number, bool)
        or not isinstance(number, (int, float))
        or not math.isfinite(float(number))
        for number in numbers
    ):
        return False
    return math.sqrt(sum(float(component) ** 2 for component in rotation)) > math.ulp(1.0)


def _normalize_joint_offset(value: object) -> list[list[float]]:
    translation, rotation = value  # type: ignore[misc]
    norm = math.sqrt(sum(float(component) ** 2 for component in rotation))
    return [
        [float(component) for component in translation],
        [float(component) / norm for component in rotation],
    ]


def _merge(target: dict[str, object], overrides: Mapping[str, object]) -> None:
    for key, value in overrides.items():
        existing = target.get(key)
        if isinstance(existing, dict) and isinstance(value, Mapping):
            _merge(existing, value)
        else:
            target[key] = copy.deepcopy(value)


__all__ = ["RetargetPreferences"]
