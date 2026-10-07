"""Versioned RMS project metadata and atomic JSON persistence."""

from __future__ import annotations

import json
import os
import tempfile
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from pathlib import Path, PurePosixPath
from types import MappingProxyType

from robot_motion_studio.core.editing import Clip, MotionEditState, SourceFrameRange

_FORMAT_VERSION = 3


class ProjectFileError(ValueError):
    """Raised when a project file is malformed or unsupported."""


@dataclass(frozen=True, slots=True)
class RMSProject:
    """One dataset reference, edits, and project-local robot package paths."""

    dataset_root: Path
    motions: Mapping[str, MotionEditState] = field(default_factory=dict)
    active_motion: str | None = None
    active_clip: str | None = None
    robot_package_paths: tuple[Path, ...] = ()
    project_path: Path | None = None
    dirty: bool = False

    def __post_init__(self) -> None:
        dataset_root = Path(self.dataset_root).expanduser()
        if not dataset_root.is_absolute():
            raise ValueError("dataset_root must be absolute")
        object.__setattr__(self, "dataset_root", dataset_root.resolve(strict=False))
        package_paths = tuple(Path(path).expanduser() for path in self.robot_package_paths)
        if any(not path.is_absolute() for path in package_paths):
            raise ValueError("robot package paths must be absolute")
        resolved_paths = tuple(path.resolve(strict=False) for path in package_paths)
        if len(set(resolved_paths)) != len(resolved_paths):
            raise ValueError("robot package paths must be unique")
        object.__setattr__(self, "robot_package_paths", resolved_paths)
        motions = dict(self.motions)
        for motion_key, state in motions.items():
            _validate_motion_key(motion_key)
            if not isinstance(state, MotionEditState):
                raise TypeError("motions values must be MotionEditState instances")
        object.__setattr__(self, "motions", MappingProxyType(motions))
        if self.active_motion is not None:
            _validate_motion_key(self.active_motion)
        if self.active_clip is not None and not self.active_clip.strip():
            raise ValueError("active_clip must not be empty")
        if self.project_path is not None:
            path = Path(self.project_path).expanduser()
            object.__setattr__(self, "project_path", path.resolve(strict=False))


def load_project(path: Path) -> RMSProject:
    """Read and validate a version 3 ``.rmsproj`` document."""
    project_path = Path(path).expanduser().resolve(strict=False)
    try:
        with project_path.open("r", encoding="utf-8") as project_file:
            document = json.load(project_file)
        if not isinstance(document, dict):
            raise ProjectFileError("project document must be a JSON object")
        if document.get("format_version") != _FORMAT_VERSION:
            raise ProjectFileError(
                f"unsupported project format version: {document.get('format_version')}"
            )
        dataset_value = document["dataset_root"]
        if not isinstance(dataset_value, str) or not Path(dataset_value).is_absolute():
            raise ProjectFileError("dataset_root must be an absolute path")
        package_paths_value = document["robot_package_paths"]
        if not isinstance(package_paths_value, list) or any(
            not isinstance(item, str) or not Path(item).is_absolute()
            for item in package_paths_value
        ):
            raise ProjectFileError("robot_package_paths must be an array of absolute paths")
        motions_value = document["motions"]
        if not isinstance(motions_value, dict):
            raise ProjectFileError("motions must be a JSON object")
        motions: dict[str, MotionEditState] = {}
        for motion_key, state_value in motions_value.items():
            _validate_motion_key(motion_key)
            motions[motion_key] = _state_from_document(state_value)
        active_motion = document.get("active_motion")
        if active_motion is not None:
            _validate_motion_key(active_motion)
        active_clip = document.get("active_clip")
        if active_clip is not None and not isinstance(active_clip, str):
            raise ProjectFileError("active_clip must be a string or null")
        return RMSProject(
            dataset_root=Path(dataset_value),
            robot_package_paths=tuple(Path(item) for item in package_paths_value),
            motions=motions,
            active_motion=active_motion,
            active_clip=active_clip,
            project_path=project_path,
            dirty=False,
        )
    except ProjectFileError:
        raise
    except (OSError, json.JSONDecodeError, KeyError, TypeError, ValueError) as error:
        raise ProjectFileError(f"invalid project file {project_path}: {error}") from error


def save_project(project: RMSProject, path: Path) -> RMSProject:
    """Atomically write project metadata and return its clean saved snapshot."""
    destination = Path(path).expanduser().resolve(strict=False)
    document = _project_document(project)
    temporary_path: Path | None = None
    try:
        descriptor, temporary_name = tempfile.mkstemp(
            prefix=f".{destination.name}.",
            suffix=".tmp",
            dir=destination.parent,
        )
        temporary_path = Path(temporary_name)
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as project_file:
            json.dump(document, project_file, ensure_ascii=False, indent=2, allow_nan=False)
            project_file.write("\n")
            project_file.flush()
            os.fsync(project_file.fileno())
        os.replace(temporary_path, destination)
    except Exception:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)
        raise
    return replace(project, project_path=destination, dirty=False)


def _project_document(project: RMSProject) -> dict[str, object]:
    return {
        "format_version": _FORMAT_VERSION,
        "dataset_root": str(project.dataset_root),
        "robot_package_paths": [str(path) for path in project.robot_package_paths],
        "active_motion": project.active_motion,
        "active_clip": project.active_clip,
        "motions": {
            motion_key: _state_document(state)
            for motion_key, state in sorted(project.motions.items())
        },
    }


def _state_document(state: MotionEditState) -> dict[str, object]:
    return {
        "source_frame_count": state.source_frame_count,
        "fps": state.fps,
        "selected_clip_id": state.selected_clip_id,
        "clips": [
            {
                "id": clip.clip_id,
                "source_ranges": [
                    [source_range.start_frame, source_range.end_frame]
                    for source_range in clip.source_ranges
                ],
                "tags": list(clip.tags),
            }
            for clip in state.clips
        ],
    }


def _state_from_document(value: object) -> MotionEditState:
    if not isinstance(value, dict):
        raise ProjectFileError("motion edit state must be a JSON object")
    source_frame_count = value["source_frame_count"]
    fps = value["fps"]
    selected_clip_id = value["selected_clip_id"]
    clips_value = value["clips"]
    if not isinstance(clips_value, list):
        raise ProjectFileError("clips must be a JSON array")
    clips: list[Clip] = []
    for clip_value in clips_value:
        if not isinstance(clip_value, dict):
            raise ProjectFileError("Clip must be a JSON object")
        clip_id = clip_value["id"]
        ranges_value = clip_value["source_ranges"]
        if "tags" not in clip_value:
            raise ProjectFileError("Clip tags are required")
        tags_value = clip_value["tags"]
        if (
            not isinstance(clip_id, str)
            or not isinstance(ranges_value, list)
            or not isinstance(tags_value, list)
        ):
            raise ProjectFileError("Clip id, source_ranges, and tags have invalid types")
        ranges: list[SourceFrameRange] = []
        for range_value in ranges_value:
            if (
                not isinstance(range_value, list)
                or len(range_value) != 2
                or any(
                    isinstance(boundary, bool) or not isinstance(boundary, int)
                    for boundary in range_value
                )
            ):
                raise ProjectFileError("source range must contain two integer boundaries")
            ranges.append(SourceFrameRange(range_value[0], range_value[1]))
        clips.append(Clip(clip_id, tuple(ranges), tuple(tags_value)))
    try:
        return MotionEditState(
            source_frame_count=source_frame_count,
            fps=fps,
            clips=tuple(clips),
            selected_clip_id=selected_clip_id,
        )
    except (TypeError, ValueError) as error:
        raise ProjectFileError(f"invalid motion edit state: {error}") from error


def _validate_motion_key(motion_key: object) -> None:
    if not isinstance(motion_key, str) or not motion_key or "\\" in motion_key:
        raise ProjectFileError("motion key must be a relative POSIX BVH path")
    key_path = PurePosixPath(motion_key)
    if (
        key_path.is_absolute()
        or any(part in ("", ".", "..") for part in key_path.parts)
        or key_path.as_posix() != motion_key
        or key_path.suffix.casefold() != ".bvh"
    ):
        raise ProjectFileError("motion key must be a relative POSIX BVH path")


__all__ = ["ProjectFileError", "RMSProject", "load_project", "save_project"]
