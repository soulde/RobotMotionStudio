from __future__ import annotations

import pytest

from robot_motion_studio.core.timecode import parse_time_input


@pytest.mark.parametrize(
    ("text", "seconds"),
    [("12.5", 12.5), ("00:12.5", 12.5), ("00:12.500", 12.5), ("2:03.25", 123.25)],
)
def test_parse_time_input_accepts_seconds_and_minutes(text: str, seconds: float) -> None:
    assert parse_time_input(text) == seconds


@pytest.mark.parametrize("text", ["", "abc", "1:60", "-1", "nan", "inf", "1:2:3"])
def test_parse_time_input_rejects_invalid_or_negative_values(text: str) -> None:
    with pytest.raises(ValueError):
        parse_time_input(text)
