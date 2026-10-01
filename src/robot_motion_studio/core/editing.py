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


@dataclass(frozen=True, slots=True, init=False)
class MotionEditState:
    """Per-source-motion Clips and selected Clip."""

    source_frame_count: int
    fps: float
    clips: tuple[Clip, ...]
    active_segment_id: str
    # Transitional API fields are omitted from the v2 project document and removed
    # when the controller and project consumers move to clip-local Tags.
    in_frame: int | None
    out_frame: int | None

    def __init__(
        self,
        source_frame_count: int,
        fps: float,
        clips: tuple[Clip, ...] | None = None,
        selected_clip_id: str | None = None,
        *,
        segments: tuple[Clip, ...] | None = None,
        active_segment_id: str | None = None,
        in_frame: int | None = None,
        out_frame: int | None = None,
    ) -> None:
        if isinstance(source_frame_count, bool) or not isinstance(source_frame_count, int):
            raise TypeError("source_frame_count must be an integer")
        if source_frame_count <= 0:
            raise ValueError("source_frame_count must be positive")
        if isinstance(fps, bool) or not isinstance(fps, (int, float)) or not math.isfinite(fps):
            raise ValueError("fps must be finite and positive")
        if fps <= 0.0:
            raise ValueError("fps must be finite and positive")

        resolved_clips = tuple(clips if clips is not None else (segments or ()))
        if not resolved_clips:
            raise ValueError("motion edit state must contain a Clip")
        clip_ids = [clip.clip_id for clip in resolved_clips]
        if len(set(clip_ids)) != len(clip_ids):
            raise ValueError("Clip ids must be unique")
        selected_id = selected_clip_id or active_segment_id
        if selected_id not in clip_ids:
            raise ValueError("selected_clip_id must identify a Clip")
        for clip in resolved_clips:
            if any(span.end_frame > source_frame_count for span in clip.source_ranges):
                raise ValueError("source range exceeds source_frame_count")

        selected_clip = next(clip for clip in resolved_clips if clip.clip_id == selected_id)
        for name, boundary in (("in_frame", in_frame), ("out_frame", out_frame)):
            if boundary is not None and (
                isinstance(boundary, bool)
                or not isinstance(boundary, int)
                or not 0 <= boundary <= selected_clip.frame_count
            ):
                raise ValueError(f"{name} must be a valid Clip frame boundary")
        if in_frame is not None and out_frame is not None and in_frame >= out_frame:
            raise ValueError("selection must be non-empty and forward")

        object.__setattr__(self, "source_frame_count", source_frame_count)
        object.__setattr__(self, "fps", float(fps))
        object.__setattr__(self, "clips", resolved_clips)
        object.__setattr__(self, "active_segment_id", selected_id)
        object.__setattr__(self, "in_frame", in_frame)
        object.__setattr__(self, "out_frame", out_frame)

    @property
    def selected_clip_id(self) -> str:
        return self.active_segment_id

    @property
    def segments(self) -> tuple[Clip, ...]:
        """Temporary source-compatibility alias removed with controller migration."""
        return self.clips

    @property
    def active_clip(self) -> Clip:
        return next(clip for clip in self.clips if clip.clip_id == self.selected_clip_id)

    @property
    def active_segment(self) -> Clip:
        """Temporary source-compatibility alias removed with controller migration."""
        return self.active_clip

    def clip(self, clip_id: str) -> Clip:
        try:
            return next(clip for clip in self.clips if clip.clip_id == clip_id)
        except StopIteration as error:
            raise ValueError(f"unknown Clip: {clip_id}") from error

    def with_selection(self, in_frame: int | None, out_frame: int | None) -> MotionEditState:
        """Temporary source-compatibility helper for the pre-Tag controller."""
        return replace(self, in_frame=in_frame, out_frame=out_frame)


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
        keep_selection=True,
    )


def trim_left(
    state: MotionEditState, clip_id: str | None = None, frame: int | None = None
) -> MotionEditState:
    """Remove Clip frames before the active Tag Range, or use legacy In/Out selection."""
    clip_id, frame = _resolve_operation_target(state, clip_id, frame)
    clip = state.clip(clip_id)
    selection = _legacy_selection(state) if frame is None else tag_range_at(clip, frame)
    return _replace_clip_interval(state, clip, selection.start_frame, clip.frame_count, "prefix")


def trim_right(
    state: MotionEditState, clip_id: str | None = None, frame: int | None = None
) -> MotionEditState:
    """Remove Clip frames after the active Tag Range, or use legacy In/Out selection."""
    clip_id, frame = _resolve_operation_target(state, clip_id, frame)
    clip = state.clip(clip_id)
    selection = _legacy_selection(state) if frame is None else tag_range_at(clip, frame)
    return _replace_clip_interval(state, clip, 0, selection.end_frame, "suffix")


def trim_to_selection(
    state: MotionEditState, clip_id: str | None = None, frame: int | None = None
) -> MotionEditState:
    """Keep only the active Tag Range, or use legacy In/Out selection."""
    clip_id, frame = _resolve_operation_target(state, clip_id, frame)
    clip = state.clip(clip_id)
    selection = _legacy_selection(state) if frame is None else tag_range_at(clip, frame)
    return _replace_clip_interval(
        state, clip, selection.start_frame, selection.end_frame, "selection"
    )


def delete_range(
    state: MotionEditState, clip_id: str | None = None, frame: int | None = None
) -> MotionEditState:
    """Ripple-delete the active Tag Range, or use legacy In/Out selection."""
    clip_id, frame = _resolve_operation_target(state, clip_id, frame)
    clip = state.clip(clip_id)
    selection = _legacy_selection(state) if frame is None else tag_range_at(clip, frame)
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
        active_segment_id=right_id,
        in_frame=None,
        out_frame=None,
    )


def delete_clip(state: MotionEditState, clip_id: str) -> MotionEditState:
    """Remove a selected Clip while keeping at least one Clip."""
    if len(state.clips) <= 1:
        raise ValueError("cannot delete the last segment (Clip)")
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
        active_segment_id=selected_id,
        in_frame=None,
        out_frame=None,
    )


def delete_selection(state: MotionEditState) -> MotionEditState:
    """Temporary source-compatibility wrapper for pre-Tag controller/tests."""
    clip = state.active_clip
    selection = _legacy_selection(state)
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
    return _replace_clip(state, Clip(clip.clip_id, _coalesce_ranges(retained), tags))


def delete_segment(state: MotionEditState, segment_id: str) -> MotionEditState:
    """Temporary source-compatibility alias for :func:`delete_clip`."""
    return delete_clip(state, segment_id)


def split_at_playhead(state: MotionEditState, playhead_frame: int) -> MotionEditState:
    """Temporary source-compatibility wrapper preserving the old selection rule."""
    result = split_clip_at(state, state.selected_clip_id, playhead_frame)
    return replace(result, active_segment_id=state.selected_clip_id)


def _resolve_operation_target(
    state: MotionEditState, clip_id: str | None, frame: int | None
) -> tuple[str, int | None]:
    if clip_id is None and frame is None:
        return state.selected_clip_id, None
    if clip_id is None or frame is None:
        raise TypeError("clip_id and frame must be provided together")
    return clip_id, frame


def _legacy_selection(state: MotionEditState) -> TagRange:
    if state.in_frame is None or state.out_frame is None or state.in_frame >= state.out_frame:
        raise ValueError("a non-empty In/Out selection is required")
    return TagRange(state.in_frame, state.out_frame)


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


def _replace_clip(
    state: MotionEditState, replacement: Clip, *, keep_selection: bool = False
) -> MotionEditState:
    clips = tuple(
        replacement if clip.clip_id == replacement.clip_id else clip for clip in state.clips
    )
    return replace(
        state,
        clips=clips,
        in_frame=state.in_frame if keep_selection else None,
        out_frame=state.out_frame if keep_selection else None,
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


# Compatibility aliases keep the existing controller usable until its planned migration.
FrameRange = SourceFrameRange
ClipSegment = Clip

__all__ = [
    "Clip",
    "ClipSegment",
    "FrameRange",
    "MotionEditState",
    "SourceFrameRange",
    "TagRange",
    "add_tag",
    "delete_clip",
    "delete_range",
    "delete_segment",
    "delete_selection",
    "split_at_playhead",
    "split_clip_at",
    "tag_range_at",
    "trim_left",
    "trim_right",
    "trim_to_selection",
]
