"""Immutable clip references, clip-local Tags, and non-destructive edits."""

from __future__ import annotations

import math
import uuid
from bisect import bisect_right
from dataclasses import dataclass, replace


@dataclass(frozen=True, slots=True, order=True)
class SourceFrameRange:
    """A zero-based, half-open interval of frames in an immutable source motion."""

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
            raise ValueError("source frame range must be non-empty")

    @property
    def frame_count(self) -> int:
        return self.end_frame - self.start_frame


@dataclass(frozen=True, slots=True, order=True)
class TagRange:
    """A half-open range of logical frames inside one Clip."""

    start_frame: int
    end_frame: int

    def __post_init__(self) -> None:
        if isinstance(self.start_frame, bool) or not isinstance(self.start_frame, int):
            raise TypeError("start_frame must be an integer")
        if isinstance(self.end_frame, bool) or not isinstance(self.end_frame, int):
            raise TypeError("end_frame must be an integer")
        if self.start_frame < 0 or self.end_frame <= self.start_frame:
            raise ValueError("Tag Range must be non-empty and non-negative")

    @property
    def frame_count(self) -> int:
        return self.end_frame - self.start_frame


@dataclass(frozen=True, slots=True)
class Clip:
    """A selectable timeline Clip backed by ordered source-frame spans."""

    clip_id: str
    source_ranges: tuple[SourceFrameRange, ...]
    tags: tuple[int, ...] = ()

    def __post_init__(self) -> None:
        if not self.clip_id.strip():
            raise ValueError("clip_id must not be empty")
        ranges = tuple(self.source_ranges)
        if not ranges:
            raise ValueError("a Clip must contain source frames")
        if any(not isinstance(frame_range, SourceFrameRange) for frame_range in ranges):
            raise ValueError("source_ranges must contain SourceFrameRange values")
        normalized: list[SourceFrameRange] = []
        for frame_range in ranges:
            if normalized and frame_range.start_frame < normalized[-1].end_frame:
                raise ValueError("source ranges must be ordered and non-overlapping")
            if normalized and frame_range.start_frame == normalized[-1].end_frame:
                previous = normalized.pop()
                normalized.append(SourceFrameRange(previous.start_frame, frame_range.end_frame))
            else:
                normalized.append(frame_range)
        object.__setattr__(self, "source_ranges", tuple(normalized))

        tags = tuple(self.tags)
        previous_tag = 0
        for tag in tags:
            if isinstance(tag, bool) or not isinstance(tag, int):
                raise TypeError("Tag positions must be integers")
            if not previous_tag < tag < self.frame_count:
                raise ValueError("Tag positions must be sorted, unique, and inside the Clip")
            previous_tag = tag
        object.__setattr__(self, "tags", tags)

    @property
    def frame_count(self) -> int:
        return sum(frame_range.frame_count for frame_range in self.source_ranges)

    @property
    def segment_id(self) -> str:
        """Temporary source-compatibility alias removed with controller migration."""
        return self.clip_id

    def source_frame_at(self, logical_frame: int) -> int:
        """Map a zero-based Clip-local sample index to its source frame."""
        if isinstance(logical_frame, bool) or not isinstance(logical_frame, int):
            raise TypeError("logical_frame must be an integer")
        if not 0 <= logical_frame < self.frame_count:
            raise ValueError("logical_frame is outside the Clip")
        remaining = logical_frame
        for frame_range in self.source_ranges:
            if remaining < frame_range.frame_count:
                return frame_range.start_frame + remaining
            remaining -= frame_range.frame_count
        raise AssertionError("validated logical frame did not map to a source range")

    def source_ranges_for_logical_range(
        self, start_frame: int, end_frame: int
    ) -> tuple[SourceFrameRange, ...]:
        """Map a Clip-local half-open range to ordered source-frame spans."""
        if not 0 <= start_frame <= end_frame <= self.frame_count:
            raise ValueError("logical range is outside the Clip")
        result: list[SourceFrameRange] = []
        logical_offset = 0
        for source_range in self.source_ranges:
            logical_end = logical_offset + source_range.frame_count
            overlap_start = max(start_frame, logical_offset)
            overlap_end = min(end_frame, logical_end)
            if overlap_start < overlap_end:
                result.append(
                    SourceFrameRange(
                        source_range.start_frame + overlap_start - logical_offset,
                        source_range.start_frame + overlap_end - logical_offset,
                    )
                )
            logical_offset = logical_end
        return tuple(result)


@dataclass(frozen=True, slots=True)
class MotionEditState:
    """Per-source-motion Clips and selected Clip."""

    source_frame_count: int
    fps: float
    clips: tuple[Clip, ...]
    selected_clip_id: str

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
        ):
            raise ValueError("fps must be finite and positive")
        if self.fps <= 0.0:
            raise ValueError("fps must be finite and positive")

        clips = tuple(self.clips)
        if not clips:
            raise ValueError("motion edit state must contain a Clip")
        clip_ids = [clip.clip_id for clip in clips]
        if len(set(clip_ids)) != len(clip_ids):
            raise ValueError("Clip ids must be unique")
        if self.selected_clip_id not in clip_ids:
            raise ValueError("selected_clip_id must identify a Clip")
        for clip in clips:
            if any(span.end_frame > self.source_frame_count for span in clip.source_ranges):
                raise ValueError("source range exceeds source_frame_count")

        object.__setattr__(self, "clips", clips)
        object.__setattr__(self, "fps", float(self.fps))

    @property
    def active_clip(self) -> Clip:
        return next(clip for clip in self.clips if clip.clip_id == self.selected_clip_id)

    def clip(self, clip_id: str) -> Clip:
        try:
            return next(clip for clip in self.clips if clip.clip_id == clip_id)
        except StopIteration as error:
            raise ValueError(f"unknown Clip: {clip_id}") from error


def tag_range_at(clip: Clip, frame: int) -> TagRange:
    """Return the half-open Tag Range containing a Clip-local sample frame."""
    if isinstance(frame, bool) or not isinstance(frame, int):
        raise TypeError("frame must be an integer")
    if not 0 <= frame < clip.frame_count:
        raise ValueError("frame is outside the Clip")
    boundaries = (0, *clip.tags, clip.frame_count)
    index = bisect_right(boundaries, frame)
    return TagRange(boundaries[index - 1], boundaries[index])


def add_tag(state: MotionEditState, clip_id: str, boundary: int) -> MotionEditState:
    """Add a user Tag at an interior Clip-local frame boundary."""
    clip = state.clip(clip_id)
    if isinstance(boundary, bool) or not isinstance(boundary, int):
        raise TypeError("Tag boundary must be an integer")
    if not 0 <= boundary <= clip.frame_count:
        raise ValueError("Tag boundary is outside the Clip")
    if boundary in (0, clip.frame_count) or boundary in clip.tags:
        return state
    return _replace_clip(
        state,
        replace(clip, tags=tuple(sorted((*clip.tags, boundary)))),
    )


def trim_left(state: MotionEditState, clip_id: str, frame: int) -> MotionEditState:
    """Remove Clip frames before the active Tag Range."""
    clip = state.clip(clip_id)
    selection = tag_range_at(clip, frame)
    return _replace_clip_interval(state, clip, selection.start_frame, clip.frame_count, "prefix")


def trim_right(state: MotionEditState, clip_id: str, frame: int) -> MotionEditState:
    """Remove Clip frames after the active Tag Range."""
    clip = state.clip(clip_id)
    selection = tag_range_at(clip, frame)
    return _replace_clip_interval(state, clip, 0, selection.end_frame, "suffix")


def trim_to_selection(state: MotionEditState, clip_id: str, frame: int) -> MotionEditState:
    """Keep only the active Tag Range."""
    clip = state.clip(clip_id)
    selection = tag_range_at(clip, frame)
    return _replace_clip_interval(
        state, clip, selection.start_frame, selection.end_frame, "selection"
    )


def delete_range(state: MotionEditState, clip_id: str, frame: int) -> MotionEditState:
    """Ripple-delete the active Tag Range."""
    clip = state.clip(clip_id)
    selection = tag_range_at(clip, frame)
    retained = clip.source_ranges_for_logical_range(0, selection.start_frame) + (
        clip.source_ranges_for_logical_range(selection.end_frame, clip.frame_count)
    )
    if not retained:
        raise ValueError("delete would leave an empty Clip; use Delete Clip")
    tags = tuple(
        tag if tag < selection.start_frame else tag - selection.frame_count
        for tag in clip.tags
        if tag < selection.start_frame or tag > selection.end_frame
    )
    return _replace_clip(
        state,
        Clip(clip.clip_id, _coalesce_ranges(retained), tags),
    )


def split_clip_at(state: MotionEditState, clip_id: str, frame: int) -> MotionEditState:
    """Split one Clip at a local frame boundary; select the new right Clip."""
    clip = state.clip(clip_id)
    if isinstance(frame, bool) or not isinstance(frame, int):
        raise TypeError("frame must be an integer")
    if frame in (0, clip.frame_count):
        return state
    if not 0 < frame < clip.frame_count:
        raise ValueError("split point must be inside the Clip, not at an endpoint")
    left_tags = tuple(tag for tag in clip.tags if tag < frame)
    right_tags = tuple(tag - frame for tag in clip.tags if tag > frame)
    left = Clip(
        clip.clip_id,
        clip.source_ranges_for_logical_range(0, frame),
        left_tags,
    )
    right_id = uuid.uuid4().hex
    existing_ids = {item.clip_id for item in state.clips}
    while right_id in existing_ids:
        right_id = uuid.uuid4().hex
    right = Clip(
        right_id,
        clip.source_ranges_for_logical_range(frame, clip.frame_count),
        right_tags,
    )
    clips: list[Clip] = []
    for item in state.clips:
        if item.clip_id == clip_id:
            clips.extend((left, right))
        else:
            clips.append(item)
    return replace(
        state,
        clips=tuple(clips),
        selected_clip_id=right_id,
    )


def delete_clip(state: MotionEditState, clip_id: str) -> MotionEditState:
    """Remove a selected Clip while keeping at least one Clip."""
    if len(state.clips) <= 1:
        raise ValueError("cannot delete the last Clip")
    index = next((i for i, clip in enumerate(state.clips) if clip.clip_id == clip_id), None)
    if index is None:
        raise ValueError(f"unknown Clip: {clip_id}")
    remaining = state.clips[:index] + state.clips[index + 1 :]
    selected_id = state.selected_clip_id
    if selected_id == clip_id:
        selected_id = remaining[min(index, len(remaining) - 1)].clip_id
    return replace(
        state,
        clips=remaining,
        selected_clip_id=selected_id,
    )


def _replace_clip_interval(
    state: MotionEditState,
    clip: Clip,
    start_frame: int,
    end_frame: int,
    operation: str,
) -> MotionEditState:
    source_ranges = clip.source_ranges_for_logical_range(start_frame, end_frame)
    if not source_ranges:
        raise ValueError("edit would leave an empty Clip")
    if operation == "prefix":
        tags = tuple(tag - start_frame for tag in clip.tags if tag > start_frame)
    elif operation == "suffix":
        tags = tuple(tag for tag in clip.tags if tag < end_frame)
    else:
        tags = tuple(tag - start_frame for tag in clip.tags if start_frame < tag < end_frame)
    return _replace_clip(state, Clip(clip.clip_id, source_ranges, tags))


def _replace_clip(state: MotionEditState, replacement: Clip) -> MotionEditState:
    clips = tuple(
        replacement if clip.clip_id == replacement.clip_id else clip for clip in state.clips
    )
    return replace(
        state,
        clips=clips,
    )


def _coalesce_ranges(
    ranges: tuple[SourceFrameRange, ...],
) -> tuple[SourceFrameRange, ...]:
    coalesced: list[SourceFrameRange] = []
    for frame_range in ranges:
        if coalesced and coalesced[-1].end_frame == frame_range.start_frame:
            previous = coalesced.pop()
            coalesced.append(SourceFrameRange(previous.start_frame, frame_range.end_frame))
        else:
            coalesced.append(frame_range)
    return tuple(coalesced)


__all__ = [
    "Clip",
    "MotionEditState",
    "SourceFrameRange",
    "TagRange",
    "add_tag",
    "delete_clip",
    "delete_range",
    "split_clip_at",
    "tag_range_at",
    "trim_left",
    "trim_right",
    "trim_to_selection",
]
