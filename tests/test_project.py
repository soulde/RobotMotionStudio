from __future__ import annotations

import json
from pathlib import Path

import pytest

from robot_motion_studio.core.editing import Clip, MotionEditState, SourceFrameRange
from robot_motion_studio.core.project import (
    ProjectFileError,
    RMSProject,
    load_project,
    save_project,
)


def _motion_state(
    source_frame_count: int = 10,
    *,
    clip_id: str = "clip-1",
    ranges: tuple[SourceFrameRange, ...] | None = None,
    tags: tuple[int, ...] = (2, 4),
) -> MotionEditState:
    return MotionEditState(
        source_frame_count=source_frame_count,
        fps=30.0,
        clips=(Clip(clip_id, ranges or (SourceFrameRange(0, source_frame_count),), tags),),
        selected_clip_id=clip_id,
    )


def _project(dataset_root: Path, *, dirty: bool = True) -> RMSProject:
    return RMSProject(
        dataset_root=dataset_root,
        motions={
            "walk/forward.bvh": _motion_state(
                10, ranges=(SourceFrameRange(0, 3), SourceFrameRange(7, 10))
            ),
            "run/sprint.bvh": _motion_state(20, clip_id="sprint-part", tags=()),
        },
        active_motion="walk/forward.bvh",
        active_clip="clip-1",
        dirty=dirty,
    )


def test_project_round_trip_restores_multiple_motion_states_and_selection(tmp_path) -> None:
    original = RMSProject(
        dataset_root=tmp_path / "dataset",
        motions=_project(tmp_path / "dataset").motions,
        active_motion="walk/forward.bvh",
        active_clip="clip-1",
        robot_package_paths=(tmp_path / "soma-chocolate",),
        dirty=True,
    )
    path = tmp_path / "session.rmsproj"

    saved = save_project(original, path)
    loaded = load_project(path)

    assert saved.project_path == path
    assert not saved.dirty
    assert loaded.dataset_root == (tmp_path / "dataset").resolve()
    assert loaded.motions == original.motions
    assert loaded.active_motion == "walk/forward.bvh"
    assert loaded.active_clip == "clip-1"
    assert loaded.robot_package_paths == ((tmp_path / "soma-chocolate").resolve(),)
    assert not loaded.dirty


def test_project_serializes_only_explicitly_edited_motion_entries(tmp_path) -> None:
    path = tmp_path / "session.rmsproj"
    save_project(_project(tmp_path / "dataset"), path)

    document = json.loads(path.read_text(encoding="utf-8"))

    assert document["format_version"] == 3
    assert document["dataset_root"] == str((tmp_path / "dataset").resolve())
    assert document["robot_package_paths"] == []
    assert set(document["motions"]) == {"walk/forward.bvh", "run/sprint.bvh"}
    motion = document["motions"]["walk/forward.bvh"]
    assert "active_segment" not in document
    assert "in_frame" not in motion and "out_frame" not in motion
    assert motion["clips"][0]["tags"] == [2, 4]
    assert motion["selected_clip_id"] == "clip-1"
    assert motion["clips"][0]["source_ranges"] == [
        [0, 3],
        [7, 10],
    ]


def test_project_rejects_unsupported_schema_version(tmp_path) -> None:
    path = tmp_path / "bad.rmsproj"
    path.write_text(json.dumps({"format_version": 88}), encoding="utf-8")

    with pytest.raises(ProjectFileError, match="version"):
        load_project(path)


def test_project_rejects_v1_without_migration(tmp_path) -> None:
    path = tmp_path / "v1.rmsproj"
    path.write_text(json.dumps({"format_version": 1}), encoding="utf-8")

    with pytest.raises(ProjectFileError, match="version"):
        load_project(path)


def test_project_rejects_previous_development_format_without_migration(tmp_path) -> None:
    path = tmp_path / "v2.rmsproj"
    path.write_text(json.dumps({"format_version": 2}), encoding="utf-8")

    with pytest.raises(ProjectFileError, match="version"):
        load_project(path)


@pytest.mark.parametrize("tags", [[2, 2], [0], [8], [True], ["3"]])
def test_project_rejects_malformed_clip_tags(tmp_path, tags) -> None:
    path = tmp_path / "bad.rmsproj"
    document = {
        "format_version": 3,
        "robot_package_paths": [],
        "dataset_root": str(tmp_path / "dataset"),
        "motions": {
            "walk.bvh": {
                "source_frame_count": 8,
                "fps": 30,
                "selected_clip_id": "clip-1",
                "clips": [{"id": "clip-1", "source_ranges": [[0, 8]], "tags": tags}],
            }
        },
    }
    path.write_text(json.dumps(document), encoding="utf-8")

    with pytest.raises(ProjectFileError, match="Tag|tag"):
        load_project(path)


def test_project_rejects_clip_missing_required_tags_field(tmp_path) -> None:
    path = tmp_path / "bad.rmsproj"
    document = {
        "format_version": 3,
        "robot_package_paths": [],
        "dataset_root": str(tmp_path / "dataset"),
        "motions": {
            "walk.bvh": {
                "source_frame_count": 8,
                "fps": 30,
                "selected_clip_id": "clip-1",
                "clips": [{"id": "clip-1", "source_ranges": [[0, 8]]}],
            }
        },
    }
    path.write_text(json.dumps(document), encoding="utf-8")

    with pytest.raises(ProjectFileError, match="tags"):
        load_project(path)


@pytest.mark.parametrize("motion_key", ["../outside.bvh", "/absolute.bvh", "walk\\bad.bvh"])
def test_project_rejects_non_relative_posix_motion_keys(tmp_path, motion_key: str) -> None:
    path = tmp_path / "bad.rmsproj"
    document = {
        "format_version": 3,
        "robot_package_paths": [],
        "dataset_root": str(tmp_path / "dataset"),
        "motions": {motion_key: {}},
    }
    path.write_text(json.dumps(document), encoding="utf-8")

    with pytest.raises(ProjectFileError, match="relative POSIX"):
        load_project(path)


def test_project_rejects_ranges_past_source_frame_count(tmp_path) -> None:
    path = tmp_path / "bad.rmsproj"
    document = {
        "format_version": 3,
        "robot_package_paths": [],
        "dataset_root": str(tmp_path / "dataset"),
        "motions": {
            "walk.bvh": {
                "source_frame_count": 4,
                "fps": 30,
                "selected_clip_id": "clip-1",
                "clips": [
                    {"id": "clip-1", "source_ranges": [[0, 5]], "tags": []},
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
        json.dumps(
            {
                "format_version": 3,
                "dataset_root": "relative/dataset",
                "robot_package_paths": [],
                "motions": {},
            }
        ),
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
