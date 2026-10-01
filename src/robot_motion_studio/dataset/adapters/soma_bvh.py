"""Small SOMA-compatible BVH parser and parent-first forward kinematics."""

from __future__ import annotations

import os
import re
import tempfile
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
from numpy.typing import NDArray

from robot_motion_studio.core.editing import SourceFrameRange
from robot_motion_studio.core.models import SkeletonDefinition, SkeletonMotion

FloatArray = NDArray[np.float64]
_NUMBER = re.compile(r"[-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][-+]?\d+)?")
_TOKEN = re.compile(r"\{|\}|[^\s{}]+")


class BVHParseError(ValueError):
    """Raised when a BVH file does not match the supported hierarchy/motion grammar."""


@dataclass(slots=True)
class _Joint:
    name: str
    parent: int
    offset: list[float] = field(default_factory=lambda: [0.0, 0.0, 0.0])
    channels: list[str] = field(default_factory=list)


class _TokenCursor:
    def __init__(self, tokens: list[str]) -> None:
        self.tokens = tokens
        self.index = 0

    def take(self, expected: str | None = None) -> str:
        if self.index >= len(self.tokens):
            raise BVHParseError("unexpected end of hierarchy")
        token = self.tokens[self.index]
        self.index += 1
        if expected is not None and token != expected:
            raise BVHParseError(f"expected {expected!r}, got {token!r}")
        return token


def parse_bvh(path: Path) -> tuple[SkeletonDefinition, SkeletonMotion]:
    """Parse a BVH file into core skeleton and motion models."""
    try:
        text = path.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeError) as error:
        raise BVHParseError(f"could not read BVH file {path}: {error}") from error
    return parse_bvh_text(text)


def export_bvh_clip(
    source_path: Path,
    source_ranges: Sequence[SourceFrameRange],
    destination: Path,
) -> int:
    """Write selected original BVH frames without a lossy pose conversion."""
    source = Path(source_path).expanduser().resolve(strict=False)
    output = Path(destination).expanduser().resolve(strict=False)
    if source == output:
        raise BVHParseError("export destination must not overwrite the source BVH")
    if output.exists() and source.exists() and os.path.samefile(source, output):
        raise BVHParseError("export destination must not overwrite the source BVH")
    ranges = tuple(source_ranges)
    if not ranges:
        raise BVHParseError("export requires at least one source frame range")
    if any(not isinstance(frame_range, SourceFrameRange) for frame_range in ranges):
        raise BVHParseError("source_ranges must contain SourceFrameRange values")
    previous_end = -1
    for frame_range in ranges:
        if frame_range.start_frame < previous_end:
            raise BVHParseError("source frame ranges must be ordered and non-overlapping")
        previous_end = frame_range.end_frame

    try:
        source_bytes = source.read_bytes()
        has_utf8_bom = source_bytes.startswith(b"\xef\xbb\xbf")
        source_text = source_bytes.decode("utf-8-sig")
    except (OSError, UnicodeError) as error:
        raise BVHParseError(f"could not read source BVH {source}: {error}") from error
    _, motion = parse_bvh_text(source_text)
    if any(frame_range.end_frame > motion.frame_count for frame_range in ranges):
        raise BVHParseError("source frame range is outside the source clip")

    motion_match = re.search(r"(?im)^\s*MOTION\s*$", source_text)
    assert motion_match is not None  # parse_bvh_text already validates this section.
    motion_text_start = motion_match.end()
    motion_text = source_text[motion_text_start:]
    frames_match = re.search(r"(?im)^[ \t]*Frames[ \t]*:[ \t]*(\d+)[ \t]*\r?$", motion_text)
    frame_time_match = re.search(
        rf"(?im)^[ \t]*Frame[ \t]+Time[ \t]*:[ \t]*{_NUMBER.pattern}[ \t]*(?:\r?\n|$)",
        motion_text,
    )
    assert frames_match is not None and frame_time_match is not None
    body_start = motion_text_start + frame_time_match.end()
    body_lines = source_text[body_start:].splitlines()
    motion_rows = [line for line in body_lines if line.strip()]
    if len(motion_rows) != motion.frame_count:
        raise BVHParseError("source motion rows changed during export")

    selected_rows = [
        row
        for frame_range in ranges
        for row in motion_rows[frame_range.start_frame : frame_range.end_frame]
    ]
    exported_count = len(selected_rows)
    absolute_count_start = motion_text_start + frames_match.start(1)
    absolute_count_end = motion_text_start + frames_match.end(1)
    output_header = (
        source_text[:absolute_count_start]
        + str(exported_count)
        + source_text[absolute_count_end:body_start]
    )
    line_ending = "\r\n" if "\r\n" in source_text else "\n"
    output_text = (
        ("\ufeff" if has_utf8_bom else "")
        + output_header
        + line_ending.join(selected_rows)
        + line_ending
    )

    temporary_path: Path | None = None
    try:
        descriptor, temporary_name = tempfile.mkstemp(
            prefix=f".{output.name}.", suffix=".tmp", dir=output.parent
        )
        temporary_path = Path(temporary_name)
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="") as output_file:
            output_file.write(output_text)
            output_file.flush()
            os.fsync(output_file.fileno())
        os.replace(temporary_path, output)
    except Exception:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)
        raise
    return exported_count


def parse_bvh_text(text: str) -> tuple[SkeletonDefinition, SkeletonMotion]:
    """Parse BVH text, retaining End Sites as synthetic leaf joints for rendering."""
    motion_match = re.search(r"(?im)^\s*MOTION\s*$", text)
    if motion_match is None:
        raise BVHParseError("missing MOTION section")
    hierarchy = text[: motion_match.start()]
    motion_text = text[motion_match.end() :]
    tokens = _TOKEN.findall(hierarchy)
    cursor = _TokenCursor(tokens)
    cursor.take("HIERARCHY")
    root_kind = cursor.take()
    if root_kind != "ROOT":
        raise BVHParseError("hierarchy must start with ROOT")
    root_name = cursor.take()
    joints: list[_Joint] = []

    def parse_joint(kind: str, name: str, parent: int) -> int:
        if kind not in ("ROOT", "JOINT"):
            raise BVHParseError(f"unsupported hierarchy node {kind!r}")
        joint_index = len(joints)
        joint = _Joint(name=name, parent=parent)
        joints.append(joint)
        cursor.take("{")
        saw_offset = False
        while True:
            token = cursor.take()
            if token == "}":
                break
            if token == "OFFSET":
                joint.offset = [_take_float(cursor) for _ in range(3)]
                saw_offset = True
            elif token == "CHANNELS":
                count = _take_int(cursor)
                if count < 0:
                    raise BVHParseError("channel count cannot be negative")
                joint.channels = [cursor.take() for _ in range(count)]
                for channel in joint.channels:
                    if not re.fullmatch(r"[XYZ](?:position|rotation)", channel, re.IGNORECASE):
                        raise BVHParseError(f"unsupported channel {channel!r}")
            elif token == "JOINT":
                parse_joint("JOINT", cursor.take(), joint_index)
            elif token == "End":
                cursor.take("Site")
                cursor.take("{")
                cursor.take("OFFSET")
                end_offset = [_take_float(cursor) for _ in range(3)]
                cursor.take("}")
                base_name = f"{joint.name}_EndSite"
                end_name = base_name
                suffix = 2
                existing_names = {entry.name for entry in joints}
                while end_name in existing_names:
                    end_name = f"{base_name}_{suffix}"
                    suffix += 1
                joints.append(_Joint(name=end_name, parent=joint_index, offset=end_offset))
            else:
                raise BVHParseError(f"unexpected hierarchy token {token!r}")
        if not saw_offset:
            raise BVHParseError(f"joint {name!r} is missing OFFSET")
        return joint_index

    parse_joint(root_kind, root_name, -1)
    if cursor.index != len(tokens):
        raise BVHParseError(f"unexpected hierarchy token {tokens[cursor.index]!r}")

    frame_match = re.search(r"(?im)^\s*Frames\s*:\s*(\d+)\s*$", motion_text)
    if frame_match is None:
        raise BVHParseError("missing Frames metadata")
    frame_count = int(frame_match.group(1))
    if frame_count <= 0:
        raise BVHParseError("Frames must be positive")
    frame_time_match = re.search(
        rf"(?im)^\s*Frame\s+Time\s*:\s*({_NUMBER.pattern})\s*$", motion_text
    )
    if frame_time_match is None:
        raise BVHParseError("missing Frame Time metadata")
    frame_time = float(frame_time_match.group(1))
    if not np.isfinite(frame_time) or frame_time <= 0.0:
        raise BVHParseError("Frame Time must be finite and positive")
    channel_count = sum(len(joint.channels) for joint in joints)
    rows = [
        line.split() for line in motion_text[frame_time_match.end() :].splitlines() if line.strip()
    ]
    if len(rows) != frame_count:
        raise BVHParseError(f"expected {frame_count} motion rows, found {len(rows)}")
    values: list[list[float]] = []
    for frame_index, row in enumerate(rows, start=1):
        if len(row) != channel_count:
            raise BVHParseError(
                f"frame {frame_index} expected {channel_count} channel values, found {len(row)}"
            )
        parsed_row: list[float] = []
        for token in row:
            try:
                value = float(token)
            except ValueError as error:
                raise BVHParseError(
                    f"frame {frame_index} contains invalid value {token!r}"
                ) from error
            if not np.isfinite(value):
                raise BVHParseError(f"frame {frame_index} contains non-finite values")
            parsed_row.append(value)
        values.append(parsed_row)
    value_matrix = np.asarray(values, dtype=np.float64)

    joint_count = len(joints)
    offsets = np.asarray([joint.offset for joint in joints], dtype=np.float64)
    parents = np.asarray([joint.parent for joint in joints], dtype=np.int64)
    local_positions = np.broadcast_to(offsets, (frame_count, joint_count, 3)).copy()
    local_rotations = np.zeros((frame_count, joint_count, 4), dtype=np.float64)
    local_rotations[..., 3] = 1.0

    value_index = 0
    for joint_index, joint in enumerate(joints):
        for channel in joint.channels:
            axis = "XYZ".index(channel[0].upper())
            is_rotation = channel.lower().endswith("rotation")
            for frame in range(frame_count):
                value = value_matrix[frame, value_index]
                if is_rotation:
                    channel_rotation = _axis_quaternion(axis, np.deg2rad(value))
                    local_rotations[frame, joint_index] = _quaternion_multiply(
                        local_rotations[frame, joint_index], channel_rotation
                    )
                else:
                    local_positions[frame, joint_index, axis] += value
            value_index += 1

    skeleton = SkeletonDefinition(
        joint_names=[joint.name for joint in joints],
        parents=parents,
        rest_offsets=offsets,
    )
    global_positions, global_rotations = compute_global_transforms(
        skeleton, local_positions, local_rotations
    )
    motion = SkeletonMotion(
        fps=1.0 / frame_time,
        local_positions=local_positions,
        local_rotations=local_rotations,
        global_positions=global_positions,
        global_rotations=global_rotations,
    )
    return skeleton, motion


def compute_global_transforms(
    skeleton: SkeletonDefinition,
    local_positions: FloatArray,
    local_rotations: FloatArray,
) -> tuple[FloatArray, FloatArray]:
    """Compute global joint positions and xyzw rotations for all frames."""
    positions = np.asarray(local_positions, dtype=np.float64)
    rotations = np.asarray(local_rotations, dtype=np.float64)
    if positions.ndim != 3 or positions.shape[1:] != (len(skeleton.joint_names), 3):
        raise ValueError("local_positions shape does not match skeleton")
    if rotations.shape != (*positions.shape[:2], 4):
        raise ValueError("local_rotations shape does not match local_positions")
    if not np.isfinite(positions).all() or not np.isfinite(rotations).all():
        raise ValueError("local transforms must be finite")
    global_positions = np.empty_like(positions)
    global_rotations = np.empty_like(rotations)
    for joint_index, parent_index in enumerate(skeleton.parents):
        if parent_index < 0:
            global_positions[:, joint_index] = positions[:, joint_index]
            global_rotations[:, joint_index] = rotations[:, joint_index]
        else:
            parent_rotation = global_rotations[:, parent_index]
            global_positions[:, joint_index] = global_positions[:, parent_index] + _rotate_vectors(
                parent_rotation, positions[:, joint_index]
            )
            global_rotations[:, joint_index] = _quaternion_multiply(
                parent_rotation, rotations[:, joint_index]
            )
    return global_positions, global_rotations


def _take_float(cursor: _TokenCursor) -> float:
    token = cursor.take()
    try:
        value = float(token)
    except ValueError as error:
        raise BVHParseError(f"expected numeric value, got {token!r}") from error
    if not np.isfinite(value):
        raise BVHParseError("hierarchy values must be finite")
    return value


def _take_int(cursor: _TokenCursor) -> int:
    token = cursor.take()
    try:
        return int(token)
    except ValueError as error:
        raise BVHParseError(f"expected integer value, got {token!r}") from error


def _axis_quaternion(axis: int, angle: float) -> FloatArray:
    quaternion = np.zeros(4, dtype=np.float64)
    quaternion[axis] = np.sin(angle / 2.0)
    quaternion[3] = np.cos(angle / 2.0)
    return quaternion


def _quaternion_multiply(left: FloatArray, right: FloatArray) -> FloatArray:
    """Hamilton product of xyzw quaternions, broadcasting over frame dimensions."""
    lx, ly, lz, lw = np.moveaxis(left, -1, 0)
    rx, ry, rz, rw = np.moveaxis(right, -1, 0)
    return np.stack(
        (
            lw * rx + lx * rw + ly * rz - lz * ry,
            lw * ry - lx * rz + ly * rw + lz * rx,
            lw * rz + lx * ry - ly * rx + lz * rw,
            lw * rw - lx * rx - ly * ry - lz * rz,
        ),
        axis=-1,
    )


def _rotate_vectors(quaternion: FloatArray, vectors: FloatArray) -> FloatArray:
    vector_part = quaternion[..., :3]
    twice_cross = 2.0 * np.cross(vector_part, vectors)
    return vectors + quaternion[..., 3, None] * twice_cross + np.cross(vector_part, twice_cross)
