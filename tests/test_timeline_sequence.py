from __future__ import annotations

from importlib import import_module

import pytest

from robot_motion_studio.core.editing import Clip, SourceFrameRange


def _sequence_api():
    try:
        module = import_module("robot_motion_studio.core.timeline_sequence")
    except ModuleNotFoundError:
        pytest.fail("TimelineSequence has not been implemented")
    return module.TimelineSequence, module.TimelineLocation


def test_timeline_sequence_maps_each_logical_frame_to_its_source_clip() -> None:
    sequence_type, location_type = _sequence_api()
    sequence = sequence_type(
        (
            Clip("left", (SourceFrameRange(0, 2), SourceFrameRange(5, 7))),
            Clip("right", (SourceFrameRange(10, 13),)),
        )
    )

    assert sequence.frame_count == 7
    assert sequence.clip_start("left") == 0
    assert sequence.clip_end("left") == 4
    assert sequence.clip_start("right") == 4
    assert sequence.clip_end("right") == 7
    assert sequence.locate_frame(0) == location_type("left", 0, 0, 0)
    assert sequence.locate_frame(2) == location_type("left", 2, 2, 5)
    assert sequence.locate_frame(3) == location_type("left", 3, 3, 6)
    assert sequence.locate_frame(4) == location_type("right", 4, 0, 10)
    assert sequence.locate_frame(6) == location_type("right", 6, 2, 12)


@pytest.mark.parametrize("frame", [-1, 7])
def test_timeline_sequence_rejects_frames_outside_the_sequence(frame: int) -> None:
    sequence_type, _ = _sequence_api()
    sequence = sequence_type((Clip("only", (SourceFrameRange(0, 7),)),))

    with pytest.raises(ValueError, match="sequence frame"):
        sequence.locate_frame(frame)


def test_timeline_sequence_rejects_unknown_or_duplicate_clip_ids() -> None:
    sequence_type, _ = _sequence_api()
    clip = Clip("same", (SourceFrameRange(0, 1),))
    sequence = sequence_type((clip,))

    with pytest.raises(ValueError, match="unknown Clip"):
        sequence.clip_start("missing")
    with pytest.raises(ValueError, match="unique"):
        sequence_type((clip, clip))


def test_timeline_sequence_rejects_an_empty_clip_list() -> None:
    sequence_type, _ = _sequence_api()

    with pytest.raises(ValueError, match="at least one Clip"):
        sequence_type(())


def test_timeline_sequence_finds_source_frames_without_scanning_the_sequence() -> None:
    sequence_type, _ = _sequence_api()
    sequence = sequence_type(
        (
            Clip("left", (SourceFrameRange(0, 2), SourceFrameRange(5, 7))),
            Clip("right", (SourceFrameRange(1, 4),)),
        )
    )

    assert sequence.frame_for_source(6, preferred_clip_id="left") == 3
    assert sequence.frame_for_source(2) == 5
    assert sequence.frame_for_source(99) is None
