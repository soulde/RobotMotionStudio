# Robot Motion Studio Timeline Editing Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add non-destructive, project-based timeline editing for multiple SOMA BVH motions in one dataset.

**Architecture:** A pure Python editing model represents each edited clip as ordered source-frame ranges grouped into selectable segments. A versioned RMS project stores a dataset reference and sparse per-motion edit state; typed commands maintain session-only undo/redo. The existing AppController connects project/edit state to the single PlaybackClock, QML, and a raw-channel BVH exporter. QML adds project actions and editing controls in a frameless, consistently styled native window.

**Tech Stack:** Python 3.11+, PySide6 / Qt 6.7+, QML / Qt Quick, NumPy, pytest, Ruff, uv.

**Spec:** `docs/superpowers/specs/2026-10-01-rms-timeline-editing-design.md`; source requirements: `docs/robot_motion_studio_codex_pack/docs/ROADMAP.md` (v0.1.1).

## Global Constraints

- Keep the app native desktop with Python 3.11+, Qt 6, PySide6, QML / Qt Quick, and NumPy.
- One `.rmsproj` binds one dataset root and stores edit state for multiple motions; introduce no Workspace/WS container.
- Source BVH files are read-only; Save/Save As write project files and Export Clip writes a separate BVH.
- Persist final edit state but not session undo/redo history.
- Use zero-based half-open source-frame ranges `[start_frame, end_frame)`.
- `PlaybackClock` remains the only playback time source; core editing and persistence logic stay in Python.
- Preserve original BVH hierarchy, channel order, frame time, and exact selected raw channel rows when exporting.
- Do not add retargeting, cross-motion compositing, multitrack editing, batch export, or persistent undo history.
- Keep `python -m robot_motion_studio` launchable and do not raise the package version in this feature branch.

## Review Focus

- Empty/reversed selections, endpoint split, one-frame segments, and first/last-frame playback; test half-open boundaries and rejected no-op edits.
- Ripple delete across non-contiguous source ranges; test logical selection to source-range mapping and that retained frames keep their order.
- Dataset moved/missing or an edited BVH replaced with incompatible timing; test relink and stale-entry reporting without replacing a valid open project.
- Invalid project JSON/version and failed project write; test prior in-memory project remains intact, dirty state remains set, and atomic save leaves no partial target.
- Source/destination path collision and unusual BVH channel order; test export rejects source overwrite and round-trips exact raw rows without Euler conversion.

---

### Task 1: Frame-range editing model and command history

**Files:**
- Create: `src/robot_motion_studio/core/editing.py`
- Create: `src/robot_motion_studio/core/edit_commands.py`
- Test: `tests/test_editing.py`
- Test: `tests/test_edit_commands.py`

**Interfaces:**
- Produces immutable `FrameRange(start_frame: int, end_frame: int)` with zero-based half-open bounds.
- Produces `ClipSegment(segment_id: str, source_ranges: tuple[FrameRange, ...])`; logical frames map to the ordered concatenation of source ranges.
- Produces `MotionEditState(source_frame_count: int, fps: float, segments: tuple[ClipSegment, ...], active_segment_id: str, in_frame: int | None, out_frame: int | None)`; selection boundaries are logical frame boundaries in the active segment.
- Produces pure operations `trim_left(state)`, `trim_right(state)`, `trim_to_selection(state)`, `delete_selection(state)`, `delete_segment(state, segment_id)`, and `split_at_playhead(state, playhead_frame)`.
- Produces `EditCommandStack` with `execute(before, after)`, `undo()`, `redo()`, `can_undo`, and `can_redo`; stored state is immutable and new edits clear Redo.

- [x] **Step 1: Write failing tests** for range validation, logical-to-source mapping, all five edits, one-frame/empty-selection boundaries, split IDs, and command undo/redo including redo invalidation.
- [x] **Step 2: Run focused tests** with `uv run --extra dev pytest -q tests/test_editing.py tests/test_edit_commands.py` and confirm they fail because the interfaces do not exist.
- [x] **Step 3: Implement the immutable range/segment/state types and pure edit operations** in `core/editing.py`; map logical half-open boundaries across discontiguous ranges without changing source order.
- [x] **Step 4: Implement `EditCommandStack`** in `core/edit_commands.py` using before/after state snapshots for each motion edit.
- [x] **Step 5: Run the focused tests** and require all range, split, delete, undo, and redo cases to pass.

### Task 2: RMS project document and atomic persistence

**Files:**
- Create: `src/robot_motion_studio/core/project.py`
- Test: `tests/test_project.py`

**Interfaces:**
- Produces `RMSProject(dataset_root: Path, motions: Mapping[str, MotionEditState], active_motion: str | None, active_segment: str | None, project_path: Path | None, dirty: bool)`.
- Produces `load_project(path: Path) -> RMSProject` and `save_project(project: RMSProject, path: Path) -> RMSProject`.
- Serialized JSON has `format_version: 1`, an absolute dataset root, a sparse `motions` object keyed by dataset-relative POSIX BVH path, source frame count/FPS, ordered segment ranges, and last active motion/segment.
- Missing motion entries mean the source clip is unedited and consists of `[0, source_frame_count)`; project saves use an atomic temporary-file replacement.

- [x] **Step 1: Write failing tests** for save/load round-trip across multiple motions, sparse entries, version rejection, malformed ranges, absolute dataset path handling, and dirty/path updates after save.
- [x] **Step 2: Run `uv run --extra dev pytest -q tests/test_project.py`** and confirm failure before implementation.
- [x] **Step 3: Implement validated JSON serialization/deserialization** in `core/project.py`; reject unsupported versions and invalid relative motion keys.
- [x] **Step 4: Implement atomic save** with a temporary file in the destination directory and `os.replace`; only return a clean project after the replace succeeds.
- [x] **Step 5: Run project tests**, including simulated write failure that preserves dirty state and does not leave a partial target.

### Task 3: Lossless selected-segment BVH export

**Files:**
- Modify: `src/robot_motion_studio/dataset/adapters/soma_bvh.py`
- Test: `tests/test_bvh_parser.py`

**Interfaces:**
- Produces `export_bvh_clip(source_path: Path, source_ranges: Sequence[FrameRange], destination: Path) -> int`, returning exported frame count.
- Export validates the source BVH and ranges, preserves the original hierarchy text, declared channels, Frame Time, and exact selected raw motion rows in requested order, and updates only the Frames count.
- Export rejects destination resolving to the source path and reports filesystem/parse errors as a clear `BVHParseError` or documented `OSError`.

- [x] **Step 1: Add failing fixture tests** for adjacent and non-contiguous ranges, source-row order, non-XYZ channel declarations, updated frame count, reparsing the exported clip, and overwrite rejection.
- [x] **Step 2: Run the focused parser/export tests** and confirm they fail because the export function does not exist.
- [x] **Step 3: Implement raw-row extraction and export** without converting parsed quaternions back to Euler angles.
- [x] **Step 4: Run the focused tests** and verify the source file bytes are unchanged after export.

### Task 4: Controller project lifecycle and active-segment playback

**Files:**
- Modify: `src/robot_motion_studio/app/controller.py`
- Test: `tests/test_controller.py`

**Interfaces:**
- Exposes Qt properties for project name/path/dirty state, edit selection and markers, segments and active segment, plus `canUndo` and `canRedo`.
- Exposes slots for `new_project(dataset_root)`, `open_project(path)`, `save_project()`, `save_project_as(path)`, `export_clip(path)`, `set_in_point()`, `set_out_point()`, trim/delete/delete-clip/split, segment selection, undo, and redo.
- New/Open prompts for Save/Discard/Cancel if dirty. Failed Open leaves the previous project and its state intact. A missing root can be relinked; missing or timing-incompatible edited motions produce a warning and are skipped.
- Loading an edited segment builds a `SkeletonMotion` view from its source frame ranges and creates a new `PlaybackClock` at the segment FPS/frame count; all playback, viewport, and timeline state continues to use the existing controller clock.
- Editing commands update only the active source motion's project state; switching motions preserves each motion's edits.

- [x] **Step 1: Write failing controller tests** for project lifecycle, multiple per-motion states, segment load/playback/viewport synchronization, edit operations, dirty state, failed Open preservation, and undo/redo properties.
- [x] **Step 2: Run focused controller tests** and confirm failures against the current AppController.
- [x] **Step 3: Add project/edit state and lifecycle slots** to AppController, delegating serialization, range operations, and BVH output to the new core/adapter interfaces.
- [x] **Step 4: Map a selected segment's ordered source frame ranges into the active motion arrays** and reset PlaybackClock, viewport, and timeline coherently after segment or motion changes.
- [x] **Step 5: Run controller tests** and the existing controller/playback/viewport tests.

### Task 5: Project title bar, editing timeline, and frameless controls

**Files:**
- Create: `src/robot_motion_studio/qml/ProjectTitleBar.qml`
- Modify: `src/robot_motion_studio/qml/Main.qml`
- Modify: `src/robot_motion_studio/qml/Timeline.qml`
- Test: `tests/test_qml_ui_tuning.py`

**Interfaces:**
- `ProjectTitleBar` consumes the controller project properties/actions and host `ApplicationWindow`; it presents New/Open/Save/Save As, project filename/dirty marker, and custom minimize/maximize/restore/close buttons.
- `ApplicationWindow` uses `Qt.FramelessWindowHint`; title drag, double-click maximize/restore, and edge resize use Qt system move/resize APIs. The title bar does not consume button clicks as drag gestures.
- `Timeline.qml` displays separately selectable rounded clip blocks for each segment, the current motion's segment selector, shaded selection, draggable frame-snapped In/Out handles, and edit buttons for Trim Left/Right/To Selection, Delete Range, Delete Clip, Split, Undo, Redo, and Export Clip. Selecting a segment presents its local timeline from frame 0; Fit Segment frames its full duration.
- Editing shortcuts I/O/Delete/Ctrl+Z/Ctrl+Shift+Z do not fire while text input has focus. Existing playback shortcuts, seek/pan/zoom behavior, and style remain intact.

- [x] **Step 1: Extend the offscreen QML integration test** to require project actions, dirty indicator, custom window controls, segment selector, selectable split clip blocks, range handles, and the frameless flag; add behavioral checks for state-driven controls and selecting a non-zero-source segment by clicking its block.
- [x] **Step 2: Run `QT_QPA_PLATFORM=offscreen uv run --extra dev pytest -q tests/test_qml_ui_tuning.py`** and confirm the new controls are missing.
- [x] **Step 3: Implement `ProjectTitleBar.qml` and frameless window interactions** while preserving native system-backed drag/resize and existing compact dark styling.
- [x] **Step 4: Implement timeline selection, rounded per-segment clip blocks, segment deletion/export, frame-0 fit behavior, edit controls, shortcuts, and unsaved prompts** bound only to controller APIs.
- [x] **Step 5: Run the QML test offscreen**, then launch `uv run python -m robot_motion_studio` in the target desktop session; QML tests additionally verify close prompts, input-focus shortcut gating, range handles, and styling.

### Task 6: User documentation and complete verification

**Files:**
- Modify: `README.md`
- Verify: `src/`, `tests/`, packaged app launch.

- [x] **Step 1: Document project creation/open/save, `.rmsproj` dataset binding, frame-range editing, segment export, and new shortcuts** in README.
- [x] **Step 2: Run full verification:** `uv run --extra dev ruff format --check src tests`, `uv run --extra dev ruff check src tests`, `QT_QPA_PLATFORM=offscreen uv run --extra dev pytest -q`, and `uv build`.
- [x] **Step 3: Complete acceptance verification** for multiple edited source motions, Save/Reopen state recovery, session Undo/Redo, lossless exported row selection, source immutability, missing-root relink, and custom window control behavior using controller/parser/QML tests; launch the native app in the desktop session.
- [x] **Step 4: Review `git diff --check` and commit each independently testable task** with the repository's Conventional Commit subject rules; keep the project version unchanged until release preparation.
