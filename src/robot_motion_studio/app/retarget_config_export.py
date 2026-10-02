"""Validation and serialization of portable target retarget configurations."""

from __future__ import annotations

import json
from collections.abc import Mapping


def build_target_config_export(
    target: str, effective_config: Mapping[str, object]
) -> dict[str, object]:
    """Return a detached, JSON-safe payload using the fork-owned config sections."""
    normalized_target = target.strip()
    if not normalized_target:
        raise ValueError("target must not be empty")
    retargeter = effective_config.get("retargeter")
    scaler = effective_config.get("scaler")
    if not isinstance(retargeter, Mapping) or not isinstance(scaler, Mapping):
        raise TypeError("effective config must contain retargeter and scaler sections")
    payload = {
        "target": normalized_target,
        "retargeter": dict(retargeter),
        "scaler": dict(scaler),
    }
    try:
        return json.loads(json.dumps(payload, allow_nan=False))
    except (TypeError, ValueError) as error:
        raise ValueError("effective target config is not valid JSON data") from error


__all__ = ["build_target_config_export"]
