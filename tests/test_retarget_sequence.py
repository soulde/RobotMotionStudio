from __future__ import annotations

import pytest

from robot_motion_studio.core.editing import Clip, MotionEditState, SourceFrameRange
from robot_motion_studio.core.timeline_sequence import TimelineLocation, TimelineSequence
from robot_motion_studio.retarget.sequence import location_for_playhead, source_frames_for_clip


def _state(clips: tuple[Clip, ...], selected: str | None = None) -> MotionEditState:
    return MotionEditState(
        source_frame_count=20,
        fps=30.0,
        clips=clips,
        selected_clip_id=selected or clips[0].clip_id,
    )


def test_whole_motion_clip_maps_first_through_last_source_frame() -> None:
    state = _state((Clip("whole", (SourceFrameRange(0, 5),)),))

    assert source_frames_for_clip(state, "whole") == (0, 1, 2, 3, 4)


def test_split_clips_map_only_their_own_source_spans() -> None:
    state = _state(
        (
            Clip("first", (SourceFrameRange(0, 3),)),
            Clip("second", (SourceFrameRange(3, 5), SourceFrameRange(8, 10))),
        )
    )

    assert source_frames_for_clip(state, "first") == (0, 1, 2)
    assert source_frames_for_clip(state, "second") == (3, 4, 8, 9)


def test_non_contiguous_clip_frames_keep_playback_order_without_deleted_frames() -> None:
    state = _state((Clip("edited", (SourceFrameRange(2, 5), SourceFrameRange(11, 14))),))

    assert source_frames_for_clip(state, "edited") == (2, 3, 4, 11, 12, 13)


def test_unknown_clip_is_reported_instead_of_falling_back_to_selected_clip() -> None:
    state = _state((Clip("present", (SourceFrameRange(0, 1),)),))

    with pytest.raises(ValueError, match="unknown Clip"):
        source_frames_for_clip(state, "missing")


def test_playhead_location_preserves_clip_boundary_coordinates() -> None:
    sequence = TimelineSequence(
        (
            Clip("first", (SourceFrameRange(0, 2),)),
            Clip("second", (SourceFrameRange(5, 7), SourceFrameRange(12, 13))),
        )
    )

    assert location_for_playhead(sequence, 2) == TimelineLocation("second", 2, 0, 5)
    assert location_for_playhead(sequence, 4) == TimelineLocation("second", 4, 2, 12)


@pytest.mark.parametrize("global_frame", [-1, 5])
def test_playhead_mapping_rejects_frames_outside_the_timeline(global_frame: int) -> None:
    sequence = TimelineSequence((Clip("only", (SourceFrameRange(0, 5),)),))

    with pytest.raises(ValueError, match="sequence frame"):
        location_for_playhead(sequence, global_frame)
