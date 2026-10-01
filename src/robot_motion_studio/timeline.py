"""Timeline viewport range model, independent from playback position."""

from __future__ import annotations

import math

from PySide6.QtCore import Property, QObject, Signal, Slot


class TimelineViewModel(QObject):
    """Manage visible time range while delegating all seeking to PlaybackClock."""

    rangeChanged = Signal()

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._clip_duration = 0.0
        self._fps = 1.0
        self._visible_start = 0.0
        self._visible_duration = 0.0

    clipDuration = Property(float, lambda self: self._clip_duration, notify=rangeChanged)
    visibleStart = Property(float, lambda self: self._visible_start, notify=rangeChanged)
    visibleDuration = Property(float, lambda self: self._visible_duration, notify=rangeChanged)
    visibleEnd = Property(
        float, lambda self: self._visible_start + self._visible_duration, notify=rangeChanged
    )

    @Slot(float, float)
    def set_clip(self, duration: float, fps: float) -> None:
        if not math.isfinite(duration) or duration < 0.0:
            raise ValueError("clip duration must be finite and non-negative")
        if not math.isfinite(fps) or fps <= 0.0:
            raise ValueError("fps must be finite and positive")
        self._clip_duration = duration
        self._fps = fps
        self._visible_start = 0.0
        self._visible_duration = duration
        self.rangeChanged.emit()

    @Slot()
    def fit_clip(self) -> None:
        self._visible_start = 0.0
        self._visible_duration = self._clip_duration
        self.rangeChanged.emit()

    @Slot(float, float)
    def fit_range(self, start_time: float, duration: float) -> None:
        """Fit a subrange while preserving its absolute timeline position."""
        if not math.isfinite(start_time) or not math.isfinite(duration) or duration <= 0.0:
            raise ValueError("fit range must have a finite start and positive duration")
        self._visible_start = min(max(0.0, start_time), self._clip_duration)
        self._visible_duration = min(duration, self._clip_duration - self._visible_start)
        self.rangeChanged.emit()

    @Slot(float, float)
    def zoom(self, factor: float, anchor_fraction: float) -> None:
        if not math.isfinite(factor) or factor <= 0.0:
            raise ValueError("zoom factor must be finite and positive")
        anchor = min(1.0, max(0.0, anchor_fraction))
        old_duration = self._visible_duration
        if old_duration <= 0.0:
            return
        new_duration = min(
            self._clip_duration,
            max(min(self._clip_duration, 1.0 / self._fps), old_duration / factor),
        )
        anchor_time = self._visible_start + anchor * old_duration
        self._visible_duration = new_duration
        self._visible_start = anchor_time - anchor * new_duration
        self._clamp_start()
        self.rangeChanged.emit()

    @Slot(float)
    def pan(self, fraction_of_view: float) -> None:
        if not math.isfinite(fraction_of_view):
            raise ValueError("pan distance must be finite")
        self._visible_start += fraction_of_view * self._visible_duration
        self._clamp_start()
        self.rangeChanged.emit()

    @Slot(float, result=float)
    def time_at_fraction(self, fraction: float) -> float:
        if not math.isfinite(fraction):
            raise ValueError("timeline fraction must be finite")
        normalized = min(1.0, max(0.0, fraction))
        return min(self._clip_duration, self._visible_start + normalized * self._visible_duration)

    def _clamp_start(self) -> None:
        max_start = max(0.0, self._clip_duration - self._visible_duration)
        self._visible_start = min(max_start, max(0.0, self._visible_start))
