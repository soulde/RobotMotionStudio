from __future__ import annotations

import pytest

from robot_motion_studio.core import editing
from robot_motion_studio.core.editing import (
    Clip,
    MotionEditState,
    SourceFrameRange,
    delete_clip,
    delete_range,
    split_clip_at,
    trim_left,
    trim_right,
    trim_to_selection,
)


def _state(
    *,
    ranges: tuple[SourceFrameRange, ...] = (SourceFrameRange(0, 10),),
    tags: tuple[int, ...] = (3, 7),
) -> MotionEditState:
    return MotionEditState(
        source_frame_count=12,
        fps=30.0,
        clips=(Clip("clip-1", ranges, tags),),
        selected_clip_id="clip-1",
    )


def test_source_frame_range_rejects_empty_or_negative_intervals() -> None:
    with pytest.raises(ValueError, match="start_frame"):
        SourceFrameRange(-1, 2)
    with pytest.raises(ValueError, match="non-empty"):
        SourceFrameRange(4, 4)


def test_clip_maps_logical_frames_and_ranges_across_source_gaps() -> None:
    segment = Clip("clip-1", (SourceFrameRange(0, 3), SourceFrameRange(7, 10)))

    assert [segment.source_frame_at(index) for index in range(6)] == [0, 1, 2, 7, 8, 9]
    assert segment.source_ranges_for_logical_range(2, 5) == (
        SourceFrameRange(2, 3),
        SourceFrameRange(7, 9),
    )


def test_trim_left_discards_only_frames_before_the_tag_range() -> None:
    result = trim_left(_state(), "clip-1", 4)

    assert result.active_clip.source_ranges == (SourceFrameRange(3, 10),)
    assert result.active_clip.frame_count == 7


def test_trim_right_discards_only_frames_after_the_tag_range() -> None:
    result = trim_right(_state(), "clip-1", 4)

    assert result.active_clip.source_ranges == (SourceFrameRange(0, 7),)
    assert result.active_clip.frame_count == 7


def test_trim_to_selection_keeps_the_active_tag_range() -> None:
    result = trim_to_selection(_state(), "clip-1", 4)

    assert result.active_clip.source_ranges == (SourceFrameRange(3, 7),)
    assert result.active_clip.frame_count == 4


def test_ripple_delete_preserves_source_order_across_existing_gaps() -> None:
    state = _state(ranges=(SourceFrameRange(0, 3), SourceFrameRange(7, 10)), tags=(2, 4))

    result = delete_range(state, "clip-1", 2)

    assert result.active_clip.source_ranges == (SourceFrameRange(0, 2), SourceFrameRange(8, 10))
    assert [
        result.active_clip.source_frame_at(index) for index in range(result.active_clip.frame_count)
    ] == [0, 1, 8, 9]


def test_split_creates_two_selectable_clips_without_losing_frames() -> None:
    state = _state(ranges=(SourceFrameRange(0, 4), SourceFrameRange(8, 12)), tags=())

    result = split_clip_at(state, "clip-1", 2)

    assert len(result.clips) == 2
    assert result.clips[0].source_ranges == (SourceFrameRange(0, 2),)
    assert result.clips[1].source_ranges == (SourceFrameRange(2, 4), SourceFrameRange(8, 12))
    assert sum(clip.frame_count for clip in result.clips) == 8
    assert result.selected_clip_id == result.clips[1].clip_id


def test_delete_clip_selects_the_next_remaining_clip() -> None:
    split = split_clip_at(_state(tags=()), "clip-1", 5)

    result = delete_clip(split, "clip-1")

    assert len(result.clips) == 1
    assert result.selected_clip_id == result.clips[0].clip_id
    assert result.active_clip.source_ranges == (SourceFrameRange(5, 10),)


def test_delete_clip_rejects_deleting_the_only_remaining_clip() -> None:
    with pytest.raises(ValueError, match="last Clip"):
        delete_clip(_state(), "clip-1")


@pytest.mark.parametrize("playhead_frame", [0, 10])
def test_split_rejects_clip_endpoints(playhead_frame: int) -> None:
    state = _state(tags=())

    with pytest.raises(ValueError, match="endpoint"):
        split_clip_at(state, "clip-1", playhead_frame)


def test_delete_range_rejects_deleting_the_entire_clip() -> None:
    with pytest.raises(ValueError, match="empty Clip"):
        delete_range(_state(tags=()), "clip-1", 4)


def test_motion_state_rejects_source_ranges_outside_the_source_clip() -> None:
    with pytest.raises(ValueError, match="source_frame_count"):
        MotionEditState(
            source_frame_count=4,
            fps=30.0,
            clips=(Clip("clip-1", (SourceFrameRange(0, 5),)),),
            selected_clip_id="clip-1",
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
            clips=(Clip("clip-1", (SourceFrameRange(0, 3),)),),
            selected_clip_id="clip-1",
        )


def test_clip_local_tags_define_half_open_ranges_across_source_gaps() -> None:
    source_range = getattr(editing, "SourceFrameRange", None)
    clip_type = getattr(editing, "Clip", None)
    tag_range_at = getattr(editing, "tag_range_at", None)
    assert source_range is not None and clip_type is not None and tag_range_at is not None

    clip = clip_type(
        "walk-a",
        (source_range(0, 3), source_range(7, 10)),
        tags=(2, 4),
    )

    assert clip.frame_count == 6
    assert [clip.source_frame_at(frame) for frame in range(6)] == [0, 1, 2, 7, 8, 9]
    assert tag_range_at(clip, 1) == editing.TagRange(0, 2)
    assert tag_range_at(clip, 2) == editing.TagRange(2, 4)
    assert tag_range_at(clip, 4) == editing.TagRange(4, 6)


def test_adding_a_clip_tag_ignores_duplicate_and_implicit_edges() -> None:
    source_range = getattr(editing, "SourceFrameRange", None)
    clip_type = getattr(editing, "Clip", None)
    state_type = getattr(editing, "MotionEditState", None)
    add_tag = getattr(editing, "add_tag", None)
    assert source_range is not None and clip_type is not None and add_tag is not None

    state = state_type(
        source_frame_count=8,
        fps=30.0,
        clips=(clip_type("walk-a", (source_range(0, 8),)),),
        selected_clip_id="walk-a",
    )

    tagged = add_tag(state, "walk-a", 3)
    assert tagged.clips[0].tags == (3,)
    assert add_tag(tagged, "walk-a", 3) is tagged
    assert add_tag(tagged, "walk-a", 0) is tagged
    assert add_tag(tagged, "walk-a", 8) is tagged


def test_tag_range_edits_keep_clip_local_source_order_and_rebase_tags() -> None:
    source_range = getattr(editing, "SourceFrameRange", None)
    clip_type = getattr(editing, "Clip", None)
    state_type = getattr(editing, "MotionEditState", None)
    trim_left_new = getattr(editing, "trim_left", None)
    trim_right_new = getattr(editing, "trim_right", None)
    trim_selection_new = getattr(editing, "trim_to_selection", None)
    delete_range_new = getattr(editing, "delete_range", None)
    assert all(
        value is not None
        for value in (
            source_range,
            clip_type,
            state_type,
            trim_left_new,
            trim_right_new,
            trim_selection_new,
            delete_range_new,
        )
    )

    state = state_type(
        source_frame_count=12,
        fps=30.0,
        clips=(
            clip_type(
                "walk-a",
                (source_range(0, 3), source_range(7, 12)),
                tags=(2, 5),
            ),
        ),
        selected_clip_id="walk-a",
    )
    # The active tag range is [2, 5) in the concatenated Clip-local sequence.
    assert trim_left_new(state, "walk-a", 3).clips[0].source_ranges == (
        source_range(2, 3),
        source_range(7, 12),
    )
    assert trim_left_new(state, "walk-a", 3).clips[0].tags == (3,)
    assert trim_right_new(state, "walk-a", 3).clips[0].source_ranges == (
        source_range(0, 3),
        source_range(7, 9),
    )
    assert trim_selection_new(state, "walk-a", 3).clips[0].source_ranges == (
        source_range(2, 3),
        source_range(7, 9),
    )
    deleted = delete_range_new(state, "walk-a", 3).clips[0]
    assert deleted.source_ranges == (source_range(0, 2), source_range(9, 12))
    assert deleted.tags == ()


def test_split_preserves_tags_on_each_clip_and_selects_the_right_clip() -> None:
    source_range = getattr(editing, "SourceFrameRange", None)
    clip_type = getattr(editing, "Clip", None)
    state_type = getattr(editing, "MotionEditState", None)
    split_new = getattr(editing, "split_clip_at", None)
    assert source_range is not None and clip_type is not None and split_new is not None

    state = state_type(
        source_frame_count=12,
        fps=30.0,
        clips=(clip_type("walk-a", (source_range(0, 12),), tags=(3, 6, 9)),),
        selected_clip_id="walk-a",
    )

    result = split_new(state, "walk-a", 6)

    assert len(result.clips) == 2
    assert result.clips[0].source_ranges == (source_range(0, 6),)
    assert result.clips[0].tags == (3,)
    assert result.clips[1].source_ranges == (source_range(6, 12),)
    assert result.clips[1].tags == (3,)
    assert result.selected_clip_id == result.clips[1].clip_id
    assert sum(clip.frame_count for clip in result.clips) == 12


def test_deleting_range_that_would_empty_clip_is_rejected() -> None:
    source_range = getattr(editing, "SourceFrameRange", None)
    clip_type = getattr(editing, "Clip", None)
    state_type = getattr(editing, "MotionEditState", None)
    delete_range_new = getattr(editing, "delete_range", None)
    assert source_range is not None and clip_type is not None and delete_range_new is not None

    state = state_type(
        source_frame_count=4,
        fps=30.0,
        clips=(clip_type("walk-a", (source_range(0, 4),)),),
        selected_clip_id="walk-a",
    )
    with pytest.raises(ValueError, match="empty Clip"):
        delete_range_new(state, "walk-a", 1)
