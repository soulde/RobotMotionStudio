from __future__ import annotations

from robot_motion_studio.timeline import TimelineViewModel


def test_timeline_range_maps_pointer_and_clamps_pan_and_zoom() -> None:
    timeline = TimelineViewModel()
    timeline.set_clip(10.0, 10.0)
    assert timeline.time_at_fraction(0.5) == 5.0

    timeline.zoom(2.0, 0.5)
    assert timeline.visibleStart == 2.5
    assert timeline.visibleEnd == 7.5
    timeline.pan(0.2)
    assert timeline.visibleStart == 3.5
    assert timeline.visibleEnd == 8.5

    assert timeline.time_at_fraction(-1.0) == 3.5
    assert timeline.time_at_fraction(2.0) == 8.5
    timeline.zoom(100.0, 0.5)
    assert timeline.visibleDuration >= 0.1
    timeline.pan(100.0)
    assert timeline.visibleEnd == 10.0
    timeline.fit_clip()
    assert timeline.visibleStart == 0.0
    assert timeline.visibleEnd == 10.0


def test_fit_range_keeps_selected_clip_at_its_sequence_position() -> None:
    timeline = TimelineViewModel()
    timeline.set_clip(12.0, 10.0)

    timeline.fit_range(4.0, 3.0)

    assert timeline.visibleStart == 4.0
    assert timeline.visibleEnd == 7.0
