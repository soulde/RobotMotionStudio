"""Versioned RMS project metadata and atomic JSON persistence."""

from __future__ import annotations

import json
import os
import tempfile
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from pathlib import Path, PurePosixPath
from types import MappingProxyType

from robot_motion_studio.core.editing import ClipSegment, FrameRange, MotionEditState

_FORMAT_VERSION = 1


class ProjectFileError(ValueError):
    """Raised when a project file is malformed or unsupported."""


@dataclass(frozen=True, slots=True)
class RMSProject:
    """One dataset reference and its sparse per-motion edit states."""

    dataset_root: Path
    motions: Mapping[str, MotionEditState] = field(default_factory=dict)
    active_motion: str | None = None
    active_segment: str | None = None
    project_path: Path | None = None
    dirty: bool = False

    def __post_init__(self) -> None:
        dataset_root = Path(self.dataset_root).expanduser()
        if not dataset_root.is_absolute():
            raise ValueError("dataset_root must be absolute")
        object.__setattr__(self, "dataset_root", dataset_root.resolve(strict=False))
        motions = dict(self.motions)
        for motion_key, state in motions.items():
            _validate_motion_key(motion_key)
            if not isinstance(state, MotionEditState):
                raise TypeError("motions values must be MotionEditState instances")
        object.__setattr__(self, "motions", MappingProxyType(motions))
        if self.active_motion is not None:
            _validate_motion_key(self.active_motion)
        if self.active_segment is not None and not self.active_segment.strip():
            raise ValueError("active_segment must not be empty")
        if self.project_path is not None:
            path = Path(self.project_path).expanduser()
            object.__setattr__(self, "project_path", path.resolve(strict=False))


def load_project(path: Path) -> RMSProject:
    """Read and validate a version 1 ``.rmsproj`` document."""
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
        active_segment = document.get("active_segment")
        if active_segment is not None and not isinstance(active_segment, str):
            raise ProjectFileError("active_segment must be a string or null")
        return RMSProject(
            dataset_root=Path(dataset_value),
            motions=motions,
            active_motion=active_motion,
            active_segment=active_segment,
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
        "active_motion": project.active_motion,
        "active_segment": project.active_segment,
        "motions": {
            motion_key: _state_document(state)
            for motion_key, state in sorted(project.motions.items())
        },
    }


def _state_document(state: MotionEditState) -> dict[str, object]:
    return {
        "source_frame_count": state.source_frame_count,
        "fps": state.fps,
        "active_segment_id": state.active_segment_id,
        "in_frame": state.in_frame,
        "out_frame": state.out_frame,
        "segments": [
            {
                "id": segment.segment_id,
                "source_ranges": [
                    [frame_range.start_frame, frame_range.end_frame]
                    for frame_range in segment.source_ranges
                ],
            }
            for segment in state.segments
        ],
    }


def _state_from_document(value: object) -> MotionEditState:
    if not isinstance(value, dict):
        raise ProjectFileError("motion edit state must be a JSON object")
    source_frame_count = value["source_frame_count"]
    fps = value["fps"]
    active_segment_id = value["active_segment_id"]
    segments_value = value["segments"]
    if not isinstance(segments_value, list):
        raise ProjectFileError("segments must be a JSON array")
    segments: list[ClipSegment] = []
    for segment_value in segments_value:
        if not isinstance(segment_value, dict):
            raise ProjectFileError("segment must be a JSON object")
        segment_id = segment_value["id"]
        ranges_value = segment_value["source_ranges"]
        if not isinstance(segment_id, str) or not isinstance(ranges_value, list):
            raise ProjectFileError("segment id and source_ranges have invalid types")
        ranges: list[FrameRange] = []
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
            ranges.append(FrameRange(range_value[0], range_value[1]))
        segments.append(ClipSegment(segment_id, tuple(ranges)))
    try:
        return MotionEditState(
            source_frame_count=source_frame_count,
            fps=fps,
            segments=tuple(segments),
            active_segment_id=active_segment_id,
            in_frame=value.get("in_frame"),
            out_frame=value.get("out_frame"),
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
