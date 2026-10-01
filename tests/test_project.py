from __future__ import annotations

import json
from pathlib import Path

import pytest

from robot_motion_studio.core.editing import ClipSegment, FrameRange, MotionEditState
from robot_motion_studio.core.project import (
    ProjectFileError,
    RMSProject,
    load_project,
    save_project,
)


def _motion_state(
    source_frame_count: int = 10,
    *,
    segment_id: str = "clip-1",
    ranges: tuple[FrameRange, ...] | None = None,
) -> MotionEditState:
    return MotionEditState(
        source_frame_count=source_frame_count,
        fps=30.0,
        segments=(ClipSegment(segment_id, ranges or (FrameRange(0, source_frame_count),)),),
        active_segment_id=segment_id,
        in_frame=2,
        out_frame=6,
    )


def _project(dataset_root: Path, *, dirty: bool = True) -> RMSProject:
    return RMSProject(
        dataset_root=dataset_root,
        motions={
            "walk/forward.bvh": _motion_state(10, ranges=(FrameRange(0, 3), FrameRange(7, 10))),
            "run/sprint.bvh": _motion_state(20, segment_id="sprint-part"),
        },
        active_motion="walk/forward.bvh",
        active_segment="clip-1",
        dirty=dirty,
    )


def test_project_round_trip_restores_multiple_motion_states_and_selection(tmp_path) -> None:
    original = _project(tmp_path / "dataset")
    path = tmp_path / "session.rmsproj"

    saved = save_project(original, path)
    loaded = load_project(path)

    assert saved.project_path == path
    assert not saved.dirty
    assert loaded.dataset_root == (tmp_path / "dataset").resolve()
    assert loaded.motions == original.motions
    assert loaded.active_motion == "walk/forward.bvh"
    assert loaded.active_segment == "clip-1"
    assert not loaded.dirty


def test_project_serializes_only_explicitly_edited_motion_entries(tmp_path) -> None:
    path = tmp_path / "session.rmsproj"
    save_project(_project(tmp_path / "dataset"), path)

    document = json.loads(path.read_text(encoding="utf-8"))

    assert document["format_version"] == 1
    assert document["dataset_root"] == str((tmp_path / "dataset").resolve())
    assert set(document["motions"]) == {"walk/forward.bvh", "run/sprint.bvh"}
    assert document["motions"]["walk/forward.bvh"]["segments"][0]["source_ranges"] == [
        [0, 3],
        [7, 10],
    ]


def test_project_rejects_unsupported_schema_version(tmp_path) -> None:
    path = tmp_path / "bad.rmsproj"
    path.write_text(json.dumps({"format_version": 88}), encoding="utf-8")

    with pytest.raises(ProjectFileError, match="version"):
        load_project(path)


@pytest.mark.parametrize("motion_key", ["../outside.bvh", "/absolute.bvh", "walk\\bad.bvh"])
def test_project_rejects_non_relative_posix_motion_keys(tmp_path, motion_key: str) -> None:
    path = tmp_path / "bad.rmsproj"
    document = {
        "format_version": 1,
        "dataset_root": str(tmp_path / "dataset"),
        "motions": {motion_key: {}},
    }
    path.write_text(json.dumps(document), encoding="utf-8")

    with pytest.raises(ProjectFileError, match="relative POSIX"):
        load_project(path)


def test_project_rejects_ranges_past_source_frame_count(tmp_path) -> None:
    path = tmp_path / "bad.rmsproj"
    document = {
        "format_version": 1,
        "dataset_root": str(tmp_path / "dataset"),
        "motions": {
            "walk.bvh": {
                "source_frame_count": 4,
                "fps": 30,
                "active_segment_id": "clip-1",
                "in_frame": None,
                "out_frame": None,
                "segments": [
                    {"id": "clip-1", "source_ranges": [[0, 5]]},
                ],
            },
        },
    }
    path.write_text(json.dumps(document), encoding="utf-8")

    with pytest.raises(ProjectFileError, match="source_frame_count"):
        load_project(path)


def test_project_rejects_a_relative_dataset_root(tmp_path) -> None:
    path = tmp_path / "bad.rmsproj"
    path.write_text(
        json.dumps({"format_version": 1, "dataset_root": "relative/dataset", "motions": {}}),
        encoding="utf-8",
    )

    with pytest.raises(ProjectFileError, match="absolute"):
        load_project(path)


def test_failed_atomic_replace_keeps_existing_file_and_project_dirty(tmp_path, monkeypatch) -> None:
    path = tmp_path / "session.rmsproj"
    path.write_text("previous valid project", encoding="utf-8")
    project = _project(tmp_path / "dataset", dirty=True)

    def fail_replace(_source, _destination) -> None:
        raise OSError("disk is read-only")

    monkeypatch.setattr("robot_motion_studio.core.project.os.replace", fail_replace)
    with pytest.raises(OSError, match="read-only"):
        save_project(project, path)

    assert path.read_text(encoding="utf-8") == "previous valid project"
    assert project.dirty
    assert list(tmp_path.glob(".session.rmsproj.*.tmp")) == []
