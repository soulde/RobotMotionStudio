from __future__ import annotations

import pytest

from robot_motion_studio.core.editing import (
    ClipSegment,
    FrameRange,
    MotionEditState,
    delete_segment,
    delete_selection,
    split_at_playhead,
    trim_left,
    trim_right,
    trim_to_selection,
)


def _state(
    *,
    ranges: tuple[FrameRange, ...] = (FrameRange(0, 10),),
    in_frame: int | None = 3,
    out_frame: int | None = 7,
) -> MotionEditState:
    return MotionEditState(
        source_frame_count=12,
        fps=30.0,
        segments=(ClipSegment("clip-1", ranges),),
        active_segment_id="clip-1",
        in_frame=in_frame,
        out_frame=out_frame,
    )


def test_frame_range_rejects_empty_or_negative_intervals() -> None:
    with pytest.raises(ValueError, match="start_frame"):
        FrameRange(-1, 2)
    with pytest.raises(ValueError, match="non-empty"):
        FrameRange(4, 4)


def test_segment_maps_logical_frames_and_ranges_across_source_gaps() -> None:
    segment = ClipSegment("clip-1", (FrameRange(0, 3), FrameRange(7, 10)))

    assert [segment.source_frame_at(index) for index in range(6)] == [0, 1, 2, 7, 8, 9]
    assert segment.source_ranges_for_logical_range(2, 5) == (
        FrameRange(2, 3),
        FrameRange(7, 9),
    )


def test_trim_left_discards_only_frames_before_in_point() -> None:
    result = trim_left(_state())

    assert result.active_segment.source_ranges == (FrameRange(3, 10),)
    assert result.active_segment.frame_count == 7
    assert result.in_frame is None
    assert result.out_frame is None


def test_trim_right_discards_only_frames_after_out_point() -> None:
    result = trim_right(_state())

    assert result.active_segment.source_ranges == (FrameRange(0, 7),)
    assert result.active_segment.frame_count == 7


def test_trim_to_selection_keeps_half_open_selected_frames() -> None:
    result = trim_to_selection(_state())

    assert result.active_segment.source_ranges == (FrameRange(3, 7),)
    assert result.active_segment.frame_count == 4


def test_ripple_delete_preserves_source_order_across_existing_gaps() -> None:
    state = _state(ranges=(FrameRange(0, 3), FrameRange(7, 10)), in_frame=2, out_frame=4)

    result = delete_selection(state)

    assert result.active_segment.source_ranges == (FrameRange(0, 2), FrameRange(8, 10))
    assert [
        result.active_segment.source_frame_at(index)
        for index in range(result.active_segment.frame_count)
    ] == [0, 1, 8, 9]
    assert result.in_frame is None
    assert result.out_frame is None


def test_split_creates_two_selectable_segments_without_losing_frames() -> None:
    state = _state(ranges=(FrameRange(0, 4), FrameRange(8, 12)), in_frame=None, out_frame=None)

    result = split_at_playhead(state, 2)

    assert len(result.segments) == 2
    assert result.segments[0].source_ranges == (FrameRange(0, 2),)
    assert result.segments[1].source_ranges == (FrameRange(2, 4), FrameRange(8, 12))
    assert sum(segment.frame_count for segment in result.segments) == 8
    assert result.active_segment_id == "clip-1"


def test_delete_active_segment_selects_the_next_remaining_clip() -> None:
    split = split_at_playhead(_state(in_frame=None, out_frame=None), 5)

    result = delete_segment(split, "clip-1")

    assert len(result.segments) == 1
    assert result.active_segment_id == result.segments[0].segment_id
    assert result.active_segment.source_ranges == (FrameRange(5, 10),)
    assert result.in_frame is None
    assert result.out_frame is None


def test_delete_segment_rejects_deleting_the_only_remaining_clip() -> None:
    with pytest.raises(ValueError, match="last segment"):
        delete_segment(_state(in_frame=None, out_frame=None), "clip-1")


@pytest.mark.parametrize("playhead_frame", [0, 10])
def test_split_rejects_segment_endpoints(playhead_frame: int) -> None:
    state = _state(in_frame=None, out_frame=None)

    with pytest.raises(ValueError, match="endpoint"):
        split_at_playhead(state, playhead_frame)


def test_edit_rejects_missing_or_empty_selection() -> None:
    with pytest.raises(ValueError, match="selection"):
        trim_to_selection(_state(in_frame=None, out_frame=None))
    with pytest.raises(ValueError, match="selection"):
        delete_selection(_state(in_frame=4, out_frame=4))


def test_motion_state_rejects_source_ranges_outside_the_source_clip() -> None:
    with pytest.raises(ValueError, match="source_frame_count"):
        MotionEditState(
            source_frame_count=4,
            fps=30.0,
            segments=(ClipSegment("clip-1", (FrameRange(0, 5),)),),
            active_segment_id="clip-1",
        )


@pytest.mark.parametrize(
    ("source_frame_count", "fps"),
    [(3.5, 30.0), (3, True)],
)
def test_motion_state_rejects_non_integer_counts_and_boolean_fps(
    source_frame_count: float, fps: float | bool
) -> None:
    with pytest.raises((TypeError, ValueError)):
        MotionEditState(
            source_frame_count=source_frame_count,
            fps=fps,
            segments=(ClipSegment("clip-1", (FrameRange(0, 3),)),),
            active_segment_id="clip-1",
        )
