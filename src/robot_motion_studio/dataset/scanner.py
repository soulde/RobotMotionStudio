"""Recursive BVH dataset indexing and lightweight motion search."""

from __future__ import annotations

import logging
import re
from collections.abc import Sequence
from pathlib import Path

from robot_motion_studio.core.models import MotionInfo

logger = logging.getLogger(__name__)

_FRAME_COUNT = re.compile(r"^\s*Frames\s*:\s*(\d+)\s*$", re.IGNORECASE)
_FRAME_TIME = re.compile(r"^\s*Frame\s+Time\s*:\s*([-+\d.eE]+)\s*$", re.IGNORECASE)


def scan_dataset(root: Path) -> list[MotionInfo]:
    """Recursively index readable BVH headers under ``root``."""
    dataset_root = Path(root).expanduser()
    if not dataset_root.is_dir():
        raise NotADirectoryError(f"dataset root is not a directory: {dataset_root}")
    dataset_root = dataset_root.resolve()
    paths = (
        path for path in dataset_root.rglob("*") if path.is_file() and path.suffix.lower() == ".bvh"
    )
    ordered_paths = sorted(
        paths,
        key=lambda path: (path.relative_to(dataset_root).as_posix().casefold(), path.as_posix()),
    )
    motions: list[MotionInfo] = []
    for path in ordered_paths:
        try:
            frame_count, fps = _read_bvh_timing(path)
        except (OSError, UnicodeError, ValueError) as error:
            logger.warning("Skipping %s: %s", path, error)
            continue
        motions.append(
            MotionInfo(
                path=path,
                name=path.stem,
                relative_path=path.relative_to(dataset_root),
                frame_count=frame_count,
                fps=fps,
                duration=frame_count / fps,
            )
        )
    return motions


def filter_motions(motions: Sequence[MotionInfo], query: str) -> list[MotionInfo]:
    """Return motions matching a case-insensitive name or relative path query."""
    normalized_query = query.strip().casefold()
    if not normalized_query:
        return list(motions)
    return [
        motion
        for motion in motions
        if normalized_query in motion.name.casefold()
        or normalized_query in motion.relative_path.as_posix().casefold()
    ]


def _read_bvh_timing(path: Path) -> tuple[int, float]:
    frame_count: int | None = None
    frame_time: float | None = None
    with path.open("r", encoding="utf-8-sig") as bvh_file:
        for line in bvh_file:
            frame_match = _FRAME_COUNT.match(line)
            if frame_match:
                frame_count = int(frame_match.group(1))
            time_match = _FRAME_TIME.match(line)
            if time_match:
                frame_time = float(time_match.group(1))
            if frame_count is not None and frame_time is not None:
                break
    if frame_count is None:
        raise ValueError("missing Frames metadata")
    if frame_count <= 0:
        raise ValueError("Frames must be positive")
    if frame_time is None:
        raise ValueError("missing Frame Time metadata")
    if not 0.0 < frame_time < float("inf"):
        raise ValueError("Frame Time must be finite and positive")
    return frame_count, 1.0 / frame_time
