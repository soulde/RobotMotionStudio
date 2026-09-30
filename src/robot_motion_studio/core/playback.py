"""Monotonic, frame-synchronized master playback clock."""

from __future__ import annotations

import math
import time
from collections.abc import Callable

from robot_motion_studio.core.models import PlaybackState


class PlaybackClock:
    """Derive clip position from monotonic elapsed time, speed, and direction."""

    def __init__(
        self,
        fps: float,
        total_frames: int,
        monotonic: Callable[[], float] = time.monotonic,
    ) -> None:
        if not math.isfinite(fps) or fps <= 0.0:
            raise ValueError("fps must be finite and positive")
        if total_frames <= 0:
            raise ValueError("total_frames must be positive")
        self._fps = float(fps)
        self._total_frames = int(total_frames)
        self._duration = self._total_frames / self._fps
        self._last_time = (self._total_frames - 1) / self._fps
        self._monotonic = monotonic
        self._anchor_wall = self._monotonic()
        self._anchor_position = 0.0
        self._speed = 1.0
        self._direction = 1
        self._playing = False

    @property
    def state(self) -> PlaybackState:
        """Return a state snapshot, clamping and stopping at clip boundaries."""
        return self._snapshot()

    def play(self) -> PlaybackState:
        """Start playback from the current logical position."""
        self._snapshot()
        position = self._logical_position()
        if self._direction > 0 and position >= self._last_time:
            return self._snapshot()
        if self._direction < 0 and position <= 0.0:
            return self._snapshot()
        self._anchor_position = position
        self._anchor_wall = self._monotonic()
        self._playing = True
        return self._snapshot()

    def pause(self) -> PlaybackState:
        """Pause while preserving the current elapsed-time position."""
        position = self._raw_position()
        self._anchor_position = position
        self._anchor_wall = self._monotonic()
        self._playing = False
        return self._snapshot()

    def seek_time(self, seconds: float) -> PlaybackState:
        """Seek to seconds, clamping to the first or last sample."""
        if not math.isfinite(seconds):
            raise ValueError("seek time must be finite")
        self._anchor_position = min(self._last_time, max(0.0, float(seconds)))
        self._anchor_wall = self._monotonic()
        return self._snapshot()

    def seek_frame(self, frame: int) -> PlaybackState:
        """Seek to a frame index, clamping to the clip."""
        self._anchor_position = min(self._total_frames - 1, max(0, int(frame))) / self._fps
        self._anchor_wall = self._monotonic()
        return self._snapshot()

    def step_frame(self, delta: int) -> PlaybackState:
        """Move by a signed number of frames and pause playback."""
        state = self._snapshot()
        self._playing = False
        return self.seek_frame(state.current_frame + int(delta))

    def jump_seconds(self, delta: float) -> PlaybackState:
        """Move by a signed number of seconds, using the displayed frame as origin."""
        if not math.isfinite(delta):
            raise ValueError("time delta must be finite")
        return self.seek_time(self._snapshot().current_time + float(delta))

    def set_speed(self, speed: float) -> PlaybackState:
        """Change playback speed immediately without a position discontinuity."""
        if not math.isfinite(speed) or speed <= 0.0:
            raise ValueError("speed must be finite and positive")
        self._reanchor()
        self._speed = float(speed)
        return self._snapshot()

    def set_direction(self, direction: int) -> PlaybackState:
        """Set playback direction to forward (1) or reverse (-1)."""
        if direction not in (-1, 1):
            raise ValueError("direction must be -1 or 1")
        self._reanchor()
        self._direction = direction
        return self._snapshot()

    def reverse(self) -> PlaybackState:
        """Reverse the current playback direction."""
        return self.set_direction(-self._direction)

    def tick(self) -> PlaybackState:
        """Refresh state from monotonic elapsed time without accumulating tick drift."""
        return self._snapshot()

    def _logical_position(self) -> float:
        raw = self._raw_position()
        frame = min(self._total_frames - 1, max(0, math.floor(raw * self._fps + 0.5)))
        return frame / self._fps

    def _raw_position(self) -> float:
        if not self._playing:
            return self._anchor_position
        elapsed = max(0.0, self._monotonic() - self._anchor_wall)
        raw_position = self._anchor_position + elapsed * self._speed * self._direction
        return min(self._last_time, max(0.0, raw_position))

    def _reanchor(self) -> None:
        position = self._raw_position()
        self._anchor_position = position
        self._anchor_wall = self._monotonic()

    def _snapshot(self) -> PlaybackState:
        now = self._monotonic()
        raw_position = self._raw_position()
        reached_forward_end = self._direction > 0 and raw_position >= self._last_time
        reached_reverse_end = self._direction < 0 and raw_position <= 0.0
        if self._playing and (reached_forward_end or reached_reverse_end):
            self._anchor_position = raw_position
            self._anchor_wall = now
            self._playing = False
        frame = min(self._total_frames - 1, max(0, math.floor(raw_position * self._fps + 0.5)))
        return PlaybackState(
            current_time=frame / self._fps,
            current_frame=frame,
            duration=self._duration,
            total_frames=self._total_frames,
            fps=self._fps,
            speed=self._speed,
            playing=self._playing,
            direction=self._direction,
        )
