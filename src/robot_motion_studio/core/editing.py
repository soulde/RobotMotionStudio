"""Immutable frame-range models and non-destructive timeline operations."""

from __future__ import annotations

import math
import uuid
from dataclasses import dataclass, replace


@dataclass(frozen=True, slots=True, order=True)
class FrameRange:
    """A zero-based, half-open range of source motion frames."""

    start_frame: int
    end_frame: int

    def __post_init__(self) -> None:
        if isinstance(self.start_frame, bool) or not isinstance(self.start_frame, int):
            raise TypeError("start_frame must be an integer")
        if isinstance(self.end_frame, bool) or not isinstance(self.end_frame, int):
            raise TypeError("end_frame must be an integer")
        if self.start_frame < 0:
            raise ValueError("start_frame must be non-negative")
        if self.end_frame <= self.start_frame:
            raise ValueError("frame range must be non-empty")

    @property
    def frame_count(self) -> int:
        return self.end_frame - self.start_frame


@dataclass(frozen=True, slots=True)
class ClipSegment:
    """An editable clip segment made from ordered source-frame intervals."""

    segment_id: str
    source_ranges: tuple[FrameRange, ...]

    def __post_init__(self) -> None:
        if not self.segment_id.strip():
            raise ValueError("segment_id must not be empty")
        ranges = tuple(self.source_ranges)
        if not ranges:
            raise ValueError("a clip segment must contain source frames")
        if any(not isinstance(frame_range, FrameRange) for frame_range in ranges):
            raise ValueError("source_ranges must contain FrameRange values")
        normalized: list[FrameRange] = []
        for frame_range in ranges:
            if normalized and frame_range.start_frame < normalized[-1].end_frame:
                raise ValueError("source ranges must be ordered and non-overlapping")
            if normalized and frame_range.start_frame == normalized[-1].end_frame:
                previous = normalized.pop()
                normalized.append(FrameRange(previous.start_frame, frame_range.end_frame))
            else:
                normalized.append(frame_range)
        object.__setattr__(self, "source_ranges", tuple(normalized))

    @property
    def frame_count(self) -> int:
        return sum(frame_range.frame_count for frame_range in self.source_ranges)

    def source_frame_at(self, logical_frame: int) -> int:
        """Map a zero-based segment-local sample index to its source frame."""
        if isinstance(logical_frame, bool) or not isinstance(logical_frame, int):
            raise TypeError("logical_frame must be an integer")
        if not 0 <= logical_frame < self.frame_count:
            raise ValueError("logical_frame is outside the segment")
        remaining = logical_frame
        for frame_range in self.source_ranges:
            if remaining < frame_range.frame_count:
                return frame_range.start_frame + remaining
            remaining -= frame_range.frame_count
        raise AssertionError("validated logical frame did not map to a source range")

    def source_ranges_for_logical_range(
        self, start_frame: int, end_frame: int
    ) -> tuple[FrameRange, ...]:
        """Map a segment-local half-open interval to ordered source intervals."""
        if not 0 <= start_frame <= end_frame <= self.frame_count:
            raise ValueError("logical range is outside the segment")
        result: list[FrameRange] = []
        logical_offset = 0
        for source_range in self.source_ranges:
            logical_end = logical_offset + source_range.frame_count
            overlap_start = max(start_frame, logical_offset)
            overlap_end = min(end_frame, logical_end)
            if overlap_start < overlap_end:
                result.append(
                    FrameRange(
                        source_range.start_frame + overlap_start - logical_offset,
                        source_range.start_frame + overlap_end - logical_offset,
                    )
                )
            logical_offset = logical_end
        return tuple(result)


@dataclass(frozen=True, slots=True)
class MotionEditState:
    """Per-source-motion segment state and logical selection boundaries."""

    source_frame_count: int
    fps: float
    segments: tuple[ClipSegment, ...]
    active_segment_id: str
    in_frame: int | None = None
    out_frame: int | None = None

    def __post_init__(self) -> None:
        if isinstance(self.source_frame_count, bool) or not isinstance(
            self.source_frame_count, int
        ):
            raise TypeError("source_frame_count must be an integer")
        if self.source_frame_count <= 0:
            raise ValueError("source_frame_count must be positive")
        if (
            isinstance(self.fps, bool)
            or not isinstance(self.fps, (int, float))
            or not math.isfinite(self.fps)
            or self.fps <= 0.0
        ):
            raise ValueError("fps must be finite and positive")
        segments = tuple(self.segments)
        if not segments:
            raise ValueError("motion edit state must contain a segment")
        segment_ids = [segment.segment_id for segment in segments]
        if len(set(segment_ids)) != len(segment_ids):
            raise ValueError("segment ids must be unique")
        if self.active_segment_id not in segment_ids:
            raise ValueError("active_segment_id must identify a segment")
        for segment in segments:
            if any(
                frame_range.end_frame > self.source_frame_count
                for frame_range in segment.source_ranges
            ):
                raise ValueError("source range exceeds source_frame_count")
        object.__setattr__(self, "segments", segments)
        active_count = self.active_segment.frame_count
        for name, boundary in (("in_frame", self.in_frame), ("out_frame", self.out_frame)):
            if boundary is not None and (
                isinstance(boundary, bool)
                or not isinstance(boundary, int)
                or not 0 <= boundary <= active_count
            ):
                raise ValueError(f"{name} must be a valid segment frame boundary")
        if (
            self.in_frame is not None
            and self.out_frame is not None
            and self.in_frame >= self.out_frame
        ):
            raise ValueError("selection must be non-empty and forward")

    @property
    def active_segment(self) -> ClipSegment:
        return next(
            segment for segment in self.segments if segment.segment_id == self.active_segment_id
        )

    def with_selection(self, in_frame: int | None, out_frame: int | None) -> MotionEditState:
        """Return a copy with validated selection boundaries."""
        return replace(self, in_frame=in_frame, out_frame=out_frame)


def trim_left(state: MotionEditState) -> MotionEditState:
    """Discard the selected segment's frames before its In Point."""
    in_frame, _ = _selection(state)
    active = state.active_segment
    return _replace_active_segment(
        state,
        active.source_ranges_for_logical_range(in_frame, active.frame_count),
    )


def trim_right(state: MotionEditState) -> MotionEditState:
    """Discard the selected segment's frames after its Out Point."""
    _, out_frame = _selection(state)
    active = state.active_segment
    return _replace_active_segment(
        state,
        active.source_ranges_for_logical_range(0, out_frame),
    )


def trim_to_selection(state: MotionEditState) -> MotionEditState:
    """Keep only the selected half-open frame interval."""
    in_frame, out_frame = _selection(state)
    active = state.active_segment
    return _replace_active_segment(
        state,
        active.source_ranges_for_logical_range(in_frame, out_frame),
    )


def delete_selection(state: MotionEditState) -> MotionEditState:
    """Ripple-delete the selected interval in the active segment."""
    in_frame, out_frame = _selection(state)
    active = state.active_segment
    retained = active.source_ranges_for_logical_range(
        0, in_frame
    ) + active.source_ranges_for_logical_range(out_frame, active.frame_count)
    return _replace_active_segment(state, _coalesce_ranges(retained))


def delete_segment(state: MotionEditState, segment_id: str) -> MotionEditState:
    """Remove one clip segment while keeping at least one editable segment."""
    if len(state.segments) <= 1:
        raise ValueError("cannot delete the last segment")
    index = next(
        (i for i, segment in enumerate(state.segments) if segment.segment_id == segment_id),
        None,
    )
    if index is None:
        raise ValueError(f"unknown segment: {segment_id}")
    remaining = state.segments[:index] + state.segments[index + 1 :]
    active_segment_id = state.active_segment_id
    in_frame = state.in_frame
    out_frame = state.out_frame
    if active_segment_id == segment_id:
        active_segment_id = remaining[min(index, len(remaining) - 1)].segment_id
        in_frame = None
        out_frame = None
    return replace(
        state,
        segments=remaining,
        active_segment_id=active_segment_id,
        in_frame=in_frame,
        out_frame=out_frame,
    )


def split_at_playhead(state: MotionEditState, playhead_frame: int) -> MotionEditState:
    """Split the active segment at a local frame boundary, keeping all samples."""
    active = state.active_segment
    if isinstance(playhead_frame, bool) or not isinstance(playhead_frame, int):
        raise TypeError("playhead_frame must be an integer")
    if not 0 < playhead_frame < active.frame_count:
        raise ValueError("split point must be inside the segment, not at an endpoint")
    left = active.source_ranges_for_logical_range(0, playhead_frame)
    right = active.source_ranges_for_logical_range(playhead_frame, active.frame_count)
    existing_ids = {segment.segment_id for segment in state.segments}
    new_id = uuid.uuid4().hex
    while new_id in existing_ids:
        new_id = uuid.uuid4().hex
    split_segments: list[ClipSegment] = []
    for segment in state.segments:
        split_segments.append(
            ClipSegment(segment.segment_id, left)
            if segment.segment_id == active.segment_id
            else segment
        )
        if segment.segment_id == active.segment_id:
            split_segments.append(ClipSegment(new_id, right))
    return replace(
        state,
        segments=tuple(split_segments),
        in_frame=None,
        out_frame=None,
    )


def _selection(state: MotionEditState) -> tuple[int, int]:
    if state.in_frame is None or state.out_frame is None or state.in_frame >= state.out_frame:
        raise ValueError("a non-empty In/Out selection is required")
    return state.in_frame, state.out_frame


def _replace_active_segment(
    state: MotionEditState, source_ranges: tuple[FrameRange, ...]
) -> MotionEditState:
    if not source_ranges:
        raise ValueError("edit cannot remove every frame from a segment")
    replacement = ClipSegment(state.active_segment_id, _coalesce_ranges(source_ranges))
    segments = tuple(
        replacement if segment.segment_id == state.active_segment_id else segment
        for segment in state.segments
    )
    return replace(state, segments=segments, in_frame=None, out_frame=None)


def _coalesce_ranges(ranges: tuple[FrameRange, ...]) -> tuple[FrameRange, ...]:
    coalesced: list[FrameRange] = []
    for frame_range in ranges:
        if coalesced and coalesced[-1].end_frame == frame_range.start_frame:
            previous = coalesced.pop()
            coalesced.append(FrameRange(previous.start_frame, frame_range.end_frame))
        else:
            coalesced.append(frame_range)
    return tuple(coalesced)


__all__ = [
    "ClipSegment",
    "FrameRange",
    "MotionEditState",
    "delete_segment",
    "delete_selection",
    "split_at_playhead",
    "trim_left",
    "trim_right",
    "trim_to_selection",
]
