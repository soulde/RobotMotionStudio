"""Global sequence-frame mapping for an ordered collection of Clips."""

from __future__ import annotations

from bisect import bisect_right
from dataclasses import dataclass

from robot_motion_studio.core.editing import Clip


@dataclass(frozen=True, slots=True)
class TimelineLocation:
    """The Clip-local and source coordinates for one global sequence frame."""

    clip_id: str
    sequence_frame: int
    clip_frame: int
    source_frame: int


@dataclass(frozen=True, slots=True)
class TimelineSequence:
    """A contiguous timeline view over immutable source-backed Clips."""

    clips: tuple[Clip, ...]
    _starts: tuple[int, ...] = ()
    _clip_ids: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        clips = tuple(self.clips)
        if not clips:
            raise ValueError("timeline sequence must contain at least one Clip")
        ids = tuple(clip.clip_id for clip in clips)
        if len(set(ids)) != len(ids):
            raise ValueError("Clip ids must be unique")
        starts: list[int] = []
        offset = 0
        for clip in clips:
            starts.append(offset)
            offset += clip.frame_count
        object.__setattr__(self, "clips", clips)
        object.__setattr__(self, "_starts", tuple(starts))
        object.__setattr__(self, "_clip_ids", ids)

    @property
    def frame_count(self) -> int:
        return self._starts[-1] + self.clips[-1].frame_count

    def clip_start(self, clip_id: str) -> int:
        return self._starts[self._clip_index(clip_id)]

    def clip_end(self, clip_id: str) -> int:
        index = self._clip_index(clip_id)
        return self._starts[index] + self.clips[index].frame_count

    def frame_for_source(self, source_frame: int, preferred_clip_id: str = "") -> int | None:
        """Find a sequence frame for a source sample by searching spans, not frames."""
        if isinstance(source_frame, bool) or not isinstance(source_frame, int):
            raise TypeError("source frame must be an integer")
        preferred_index = (
            self._clip_ids.index(preferred_clip_id) if preferred_clip_id in self._clip_ids else -1
        )
        indices = (
            (
                preferred_index,
                *(index for index in range(len(self.clips)) if index != preferred_index),
            )
            if preferred_index >= 0
            else range(len(self.clips))
        )
        for index in indices:
            clip = self.clips[index]
            local_start = 0
            for source_range in clip.source_ranges:
                if source_range.start_frame <= source_frame < source_range.end_frame:
                    return (
                        self._starts[index] + local_start + source_frame - source_range.start_frame
                    )
                local_start += source_range.frame_count
        return None

    def locate_frame(self, sequence_frame: int) -> TimelineLocation:
        if isinstance(sequence_frame, bool) or not isinstance(sequence_frame, int):
            raise TypeError("sequence frame must be an integer")
        if not 0 <= sequence_frame < self.frame_count:
            raise ValueError("sequence frame is outside the timeline")
        index = bisect_right(self._starts, sequence_frame) - 1
        clip = self.clips[index]
        clip_frame = sequence_frame - self._starts[index]
        return TimelineLocation(
            clip.clip_id,
            sequence_frame,
            clip_frame,
            clip.source_frame_at(clip_frame),
        )

    def _clip_index(self, clip_id: str) -> int:
        try:
            return self._clip_ids.index(clip_id)
        except ValueError as error:
            raise ValueError(f"unknown Clip: {clip_id}") from error


__all__ = ["TimelineLocation", "TimelineSequence"]
