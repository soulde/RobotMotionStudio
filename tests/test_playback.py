from __future__ import annotations

from dataclasses import dataclass

import pytest

from robot_motion_studio.core.playback import PlaybackClock


@dataclass
class FakeMonotonic:
    now: float = 0.0

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def test_playback_clock_seeks_steps_and_clamps_frames() -> None:
    clock = PlaybackClock(fps=10.0, total_frames=11, monotonic=FakeMonotonic())

    assert clock.seek_time(0.26).current_frame == 3
    assert clock.seek_frame(-20).current_frame == 0
    assert clock.step_frame(2).current_frame == 2
    assert clock.seek_frame(100).current_frame == 10
    assert clock.state.current_time == 1.0


def test_playback_clock_uses_elapsed_time_and_does_not_accumulate_tick_drift() -> None:
    monotonic = FakeMonotonic()
    clock = PlaybackClock(fps=30.0, total_frames=30_001, monotonic=monotonic)
    clock.play()

    for _ in range(36_000):
        monotonic.advance(1.0 / 60.0)
        state = clock.tick()

    assert state.current_frame == 18_000
    assert state.current_time == 600.0
    assert state.playing


def test_playback_clock_changes_speed_and_direction_while_playing() -> None:
    monotonic = FakeMonotonic()
    clock = PlaybackClock(fps=10.0, total_frames=101, monotonic=monotonic)
    clock.play()
    monotonic.advance(0.1)
    clock.set_speed(2.0)
    monotonic.advance(0.1)
    assert clock.tick().current_frame == 3

    clock.seek_frame(10)
    clock.set_direction(-1)
    clock.play()
    monotonic.advance(0.2)
    state = clock.tick()
    assert state.current_frame == 6
    assert state.direction == -1


def test_playback_clock_stops_and_clamps_at_both_ends() -> None:
    monotonic = FakeMonotonic()
    clock = PlaybackClock(fps=10.0, total_frames=6, monotonic=monotonic)
    clock.play()
    monotonic.advance(2.0)
    forward = clock.tick()
    assert forward.current_frame == 5
    assert forward.current_time == 0.5
    assert not forward.playing

    clock.set_direction(-1)
    clock.play()
    monotonic.advance(2.0)
    reverse = clock.tick()
    assert reverse.current_frame == 0
    assert reverse.current_time == 0.0
    assert not reverse.playing


def test_playback_clock_pause_freezes_position() -> None:
    monotonic = FakeMonotonic()
    clock = PlaybackClock(fps=20.0, total_frames=200, monotonic=monotonic)
    clock.play()
    monotonic.advance(0.5)
    paused = clock.pause()
    monotonic.advance(3.0)

    assert clock.tick() == paused
    assert not clock.state.playing


def test_playback_clock_rejects_non_positive_speed() -> None:
    clock = PlaybackClock(fps=30.0, total_frames=30, monotonic=FakeMonotonic())
    with pytest.raises(ValueError, match="speed"):
        clock.set_speed(0.0)
