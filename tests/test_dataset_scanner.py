from __future__ import annotations

import logging

import pytest

from robot_motion_studio.dataset.scanner import filter_motions, scan_dataset


def _write_header(path, frames: int = 20, frame_time: float = 0.02) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        f"HIERARCHY\nROOT Hips {{ OFFSET 0 0 0 CHANNELS 0 }}\n"
        f"MOTION\nFrames: {frames}\nFrame Time: {frame_time}\n",
        encoding="utf-8",
    )


def test_scan_dataset_recurses_and_preserves_relative_paths(tmp_path) -> None:
    root = tmp_path / "dataset with spaces"
    _write_header(root / "walk" / "Z.BVH", frames=20, frame_time=0.02)
    _write_header(root / "run" / "a.bvh", frames=12, frame_time=0.01)
    (root / "ignore.txt").write_text("not BVH", encoding="utf-8")

    motions = scan_dataset(root)

    assert [motion.relative_path.as_posix() for motion in motions] == [
        "run/a.bvh",
        "walk/Z.BVH",
    ]
    assert motions[0].frame_count == 12
    assert motions[0].fps == 100.0
    assert motions[0].duration == 0.12


def test_filter_motions_searches_name_and_relative_path(tmp_path) -> None:
    root = tmp_path / "dataset"
    _write_header(root / "walk" / "forward_motion.bvh")
    _write_header(root / "jump" / "takeoff.bvh")
    motions = scan_dataset(root)

    assert [item.name for item in filter_motions(motions, "FORWARD")] == ["forward_motion"]
    assert [item.name for item in filter_motions(motions, "JUMP/")] == ["takeoff"]


def test_scan_skips_bad_bvh_files_and_reports_warning(tmp_path, caplog) -> None:
    root = tmp_path / "dataset"
    _write_header(root / "good.bvh")
    (root / "bad.BvH").write_text("not a BVH header", encoding="utf-8")

    with caplog.at_level(logging.WARNING):
        motions = scan_dataset(root)

    assert [item.name for item in motions] == ["good"]
    assert "bad.BvH" in caplog.text


def test_scan_dataset_requires_a_directory(tmp_path) -> None:
    with pytest.raises(NotADirectoryError):
        scan_dataset(tmp_path / "missing")
