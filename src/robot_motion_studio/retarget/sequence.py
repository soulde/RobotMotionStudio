"""Pure timeline-to-source frame helpers for retarget operations."""

from __future__ import annotations

from robot_motion_studio.core.editing import MotionEditState
from robot_motion_studio.core.timeline_sequence import TimelineLocation, TimelineSequence


def source_frames_for_clip(state: MotionEditState, clip_id: str) -> tuple[int, ...]:
    """Return a Clip's source frame indices in logical playback order."""
    clip = state.clip(clip_id)
    return tuple(clip.source_frame_at(frame) for frame in range(clip.frame_count))


def location_for_playhead(sequence: TimelineSequence, global_frame: int) -> TimelineLocation:
    """Resolve the playhead using the canonical timeline/source mapping."""
    return sequence.locate_frame(global_frame)


__all__ = ["location_for_playhead", "source_frames_for_clip"]
