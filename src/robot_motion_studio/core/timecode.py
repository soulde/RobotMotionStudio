"""Parsing helpers for editable player time fields."""

from __future__ import annotations

import math
import re

_SECONDS = re.compile(r"^(?:\d+(?:\.\d*)?|\.\d+)$")
_MINUTES = re.compile(r"^\d+$")


def parse_time_input(value: str) -> float:
    """Parse seconds or ``MM:SS[.fraction]`` into non-negative seconds."""
    text = value.strip()
    if not text:
        raise ValueError("time is empty")
    if ":" not in text:
        try:
            seconds = float(text)
        except ValueError as error:
            raise ValueError(f"invalid time value: {value!r}") from error
        if not math.isfinite(seconds) or seconds < 0.0:
            raise ValueError("time must be finite and non-negative")
        return seconds

    parts = text.split(":")
    if len(parts) != 2 or not _MINUTES.fullmatch(parts[0]) or not _SECONDS.fullmatch(parts[1]):
        raise ValueError(f"invalid MM:SS time value: {value!r}")
    minutes = int(parts[0])
    seconds_part = float(parts[1])
    if seconds_part >= 60.0:
        raise ValueError("seconds in MM:SS must be less than 60")
    return minutes * 60.0 + seconds_part
