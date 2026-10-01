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
    _clip_indices: dict[str, int] | None = None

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
        object.__setattr__(self, "_clip_indices", {clip_id: i for i, clip_id in enumerate(ids)})

    @property
    def frame_count(self) -> int:
        return self._starts[-1] + self.clips[-1].frame_count

    def clip_start(self, clip_id: str) -> int:
        return self._starts[self._clip_index(clip_id)]

    def clip_end(self, clip_id: str) -> int:
        index = self._clip_index(clip_id)
        return self._starts[index] + self.clips[index].frame_count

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
        assert self._clip_indices is not None
        try:
            return self._clip_indices[clip_id]
        except KeyError as error:
            raise ValueError(f"unknown Clip: {clip_id}") from error


__all__ = ["TimelineLocation", "TimelineSequence"]
