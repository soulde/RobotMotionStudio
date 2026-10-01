# RMS Unified Timeline and Clip Tags Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Replace per-clip playback with a single timeline across ordered Clips, with clip-local Tags defining edit Ranges and source BVH data remaining immutable.

**Architecture:** Pure Python models own Clips, source-frame spans, clip-local Tags, tag-range editing, and logical-sequence-to-source-frame mapping. The controller drives one PlaybackClock over the assembled sequence and keeps the selected Clip independent from the Clip/Range under the playhead; QML presents the shared track and interaction controls.

**Tech Stack:** Python 3.11+, PySide6 / Qt 6, QML / Qt Quick, NumPy, pytest, Ruff, uv.

**Spec:** `docs/superpowers/specs/2026-10-01-rms-unified-timeline-tags-design.md`

## Global Constraints

- Keep the application native desktop with Python 3.11+, Qt 6, PySide6, QML / Qt Quick, and NumPy.
- Source BVH files are read-only; edits store source-frame references in the project.
- A Tag Range belongs to exactly one Clip; Clip deletion/export and Range editing remain distinct operations.
- Keep `PlaybackClock` as the only playback time source and do not concatenate/copy source pose arrays to implement clip transitions.
- Update the project JSON directly to format version 2; do not implement version 1 migration.
- Keep the project bound to one dataset root and preserve edits for multiple motions within that project.
- Do not add dependencies, multitrack editing, cross-motion compositing, retargeting, or persistent undo history.

## Review Focus

- Tag at an implicit Clip edge, duplicate Tag, or playhead on a Tag boundary: no duplicate/empty ranges; boundary belongs deterministically to the range to its right except the Clip end.
- Trim/Delete Range at a Clip boundary or on a whole-Clip range: retain valid source order; reject an edit that would empty its Clip and direct the user to Delete Clip.
- Delete Clip before, at, or after the playhead: preserve the frame under the playhead when possible; otherwise clamp to the first remaining frame at the deleted sequence offset, or the last frame if deletion was at the end.
- Playhead on a Clip transition, at sequence frame 0, and at the last frame: mapping, viewport, time, frame count, and ruler remain synchronized.
- Open a v1/development project, malformed v2 Tags, or source-timing-incompatible state: show a readable error/warning without replacing the valid open project or changing the source BVH.

---

### Task 1: Clip and Tag-range editing model

**Files:**
- Modify: `src/robot_motion_studio/core/editing.py`
- Modify: `src/robot_motion_studio/dataset/adapters/soma_bvh.py`
- Test: `tests/test_editing.py`
- Test: `tests/test_bvh_parser.py`

**Interfaces:**
- Replace ambiguous `FrameRange` with `SourceFrameRange(start_frame: int, end_frame: int)` for half-open source-file references.
- Add `TagRange(start_frame: int, end_frame: int)` for half-open Clip-local logical edit ranges.
- Add `Clip(clip_id: str, source_ranges: tuple[SourceFrameRange, ...], tags: tuple[int, ...] = ())` with `frame_count`, `source_frame_at(frame: int)`, and `source_ranges_for_logical_range(start: int, end: int)`.
- Change `MotionEditState` to hold `clips`, `selected_clip_id`, `source_frame_count`, and `fps`; keep temporary Python compatibility aliases/In/Out properties only until Task 4 updates existing consumers. The v2 project schema must omit them.
- Add pure operations `tag_range_at(clip: Clip, frame: int) -> TagRange`, `add_tag(state: MotionEditState, clip_id: str, boundary: int) -> MotionEditState`, `trim_left(state: MotionEditState, clip_id: str, frame: int) -> MotionEditState`, `trim_right(state: MotionEditState, clip_id: str, frame: int) -> MotionEditState`, `trim_to_selection(state: MotionEditState, clip_id: str, frame: int) -> MotionEditState`, `delete_range(state: MotionEditState, clip_id: str, frame: int) -> MotionEditState`, `split_clip_at(state: MotionEditState, clip_id: str, frame: int) -> MotionEditState`, and `delete_clip(state: MotionEditState, clip_id: str) -> MotionEditState`.
- Update BVH export typing to accept `Sequence[SourceFrameRange]`; exported source-row behavior remains byte-preserving apart from the frame count.

- [ ] **Step 1: Write failing model tests** for source-span validation/mapping, Tag validation and implicit Clip edges, range lookup on/between Tags, duplicate/edge Tag no-op, each range operation, tag rebasing/removal, split Tag redistribution/right Clip selection, and last-Clip/empty-Clip rejection.
- [ ] **Step 2: Run focused tests and verify expected failures** with `uv run --extra dev pytest -q tests/test_editing.py tests/test_bvh_parser.py`.
- [ ] **Step 3: Implement immutable `SourceFrameRange`, `TagRange`, `Clip`, and `MotionEditState`** in `core/editing.py`; migrate pure operations without writing to source arrays/files. Keep temporary old Python aliases so the pre-migration project/controller continue to work during Tasks 1–3.
- [ ] **Step 4: Implement the new range/tag operations** by translating Clip-local logical boundaries through `Clip.source_ranges_for_logical_range`; keep surviving source frames ordered and rebase only surviving local Tags.
- [ ] **Step 5: Update exporter annotations and imports** to use `SourceFrameRange` without changing raw-row export semantics.
- [ ] **Step 6: Run focused tests and the complete existing suite**, then commit with `feat(editing): model clip-local tags and ranges`.

### Task 2: Unified timeline sequence mapping

**Files:**
- Create: `src/robot_motion_studio/core/timeline_sequence.py`
- Test: `tests/test_timeline_sequence.py`

**Interfaces:**
- Add immutable `TimelineLocation(clip_id: str, sequence_frame: int, clip_frame: int, source_frame: int)`.
- Add `TimelineSequence(clips: tuple[Clip, ...])` with `frame_count`, `clip_start(clip_id: str) -> int`, `clip_end(clip_id: str) -> int`, and `locate_frame(sequence_frame: int) -> TimelineLocation`.
- Sequence order is the order in `MotionEditState.clips`; each Clip occupies `[clip_start, clip_end)` with no gap. `locate_frame` rejects negative frames and frames at/after `frame_count`.

- [ ] **Step 1: Write failing mapping tests** for multiple clips, non-contiguous source spans within a clip, exact transitions, first/last frame, cumulative Clip offsets, and invalid frame/Clip inputs.
- [ ] **Step 2: Run `uv run --extra dev pytest -q tests/test_timeline_sequence.py`** and verify failures are due to the missing sequence model.
- [ ] **Step 3: Implement `TimelineSequence`** as a derived index over Clips without copying pose arrays.
- [ ] **Step 4: Run sequence tests and commit** with `feat(timeline): map unified sequence frames to source clips`.

### Task 3: Project format version 2

**Files:**
- Modify: `src/robot_motion_studio/core/project.py`
- Test: `tests/test_project.py`

**Interfaces:**
- Change project format to `format_version: 2`; do not load or migrate format version 1.
- Persist per motion: source timing metadata, `selected_clip_id`, ordered `clips`, and each Clip's stable ID, `source_ranges`, and `tags`.
- Rename project-level `active_segment` to `active_clip`.
- Untouched motions remain sparse/implicit. `load_project(path)` rejects old or unsupported versions with `ProjectFileError`; atomic save behavior stays unchanged.

- [ ] **Step 1: Write failing v2 tests** for Clip/Tag/selection round-trip, new JSON keys, v1 rejection, malformed/out-of-range/duplicate Tags, invalid source spans, and existing atomic-save guarantees.
- [ ] **Step 2: Run `uv run --extra dev pytest -q tests/test_project.py`** and verify failures against the v1 schema implementation.
- [ ] **Step 3: Implement v2 serialization/deserialization** with model validation and clear `ProjectFileError` messages; intentionally do not add a v1 migration path.
- [ ] **Step 4: Run project tests and commit** with `feat(project): persist clip tags in format v2`.

### Task 4: Controller, playback, and fit-range synchronization

**Files:**
- Modify: `src/robot_motion_studio/app/controller.py`
- Modify: `src/robot_motion_studio/timeline.py`
- Test: `tests/test_controller.py`
- Test: `tests/test_timeline_view.py`

**Interfaces:**
- Expose `clips` (each map includes its global sequence start plus local Tag boundaries), `selectedClipId`, `playheadClipId`, `playheadClipFrame`, `activeRangeStart`, `activeRangeEnd` (global sequence boundaries), `canGoToPreviousTag`, and `canGoToNextTag` as Qt properties/signals suitable for QML.
- Add controller slots `add_tag()`, `previous_tag()`, `next_tag()`, `trim_to_selection()`, `delete_range()`, `delete_clip()`, and `export_clip(path)` using the selected/playhead ownership rules in the spec.
- Use one `PlaybackClock(fps, TimelineSequence.frame_count)` per active source motion. Keep parsed full-source arrays installed in the viewport and map each sequence frame to its source frame on seek/tick.
- Remove Task 1's temporary `FrameRange` / `ClipSegment` and In/Out compatibility APIs after project/controller consumers and tests use Clip/Tag APIs.
- When no project is open, `set_dataset_root()` creates one dirty New Project bound to that root before scanning and displays its name as `New Project`. Explicit New/Open behavior remains intact.
- Add `TimelineViewModel.fit_range(start_time: float, duration: float)`; Fit Timeline remains `fit_clip()` over the whole sequence, while Fit Clip calls `fit_range` for the selected Clip's global interval.

- [ ] **Step 1: Write failing controller/view-model tests** for auto-project on dataset open, no duplicate project creation through New Project, v2 load/save selected Clip, single-clock playback over a split Clip boundary, source-frame viewport mapping, selected Clip remaining stable as playhead crosses Clips, playhead Range ownership, Tag navigation, Delete/Export selected Clip, playhead relocation after ripple edits, and Fit Clip without rebasing its sequence position.
- [ ] **Step 2: Run focused tests** with `uv run --extra dev pytest -q tests/test_controller.py tests/test_timeline_view.py` and confirm the new expected behavior is absent.
- [ ] **Step 3: Implement controller sequence state and source-frame resolution** using `TimelineSequence`; do not build a copied/concatenated `SkeletonMotion` for the edited sequence.
- [ ] **Step 4: Implement auto-project and Clip/Tag controller APIs** while preserving existing failed-open, dirty-state, undo/redo, dataset relink, and source-timing warning behavior.
- [ ] **Step 5: Implement selected-Clip fit in `TimelineViewModel`** and retain whole-sequence Fit Timeline.
- [ ] **Step 6: Run focused tests and commit** with `feat(playback): play the unified clip sequence`.

### Task 5: Unified QML timeline and playback controls

**Files:**
- Modify: `src/robot_motion_studio/qml/Main.qml`
- Modify: `src/robot_motion_studio/qml/Timeline.qml`
- Test: `tests/test_qml_ui_tuning.py`

**Interfaces:**
- QML consumes Task 4's controller properties/slots; all edits route through Python slots.
- Add playback-row controls `addTagButton`, `previousTagButton`, and `nextTagButton` adjacent to frame stepping.
- Remove `segmentSelector`, In/Out range handles, and visible Trim/Delete Range buttons. Keep Clip-level Split/Delete/Export and Undo/Redo controls.
- Add keyboard shortcuts `Alt+Q` Trim Left, `Alt+W` Trim Right, `Alt+E` Trim to Selection, and `Delete` Delete Range; disable them only while a text input has focus, not based on project existence.
- Render the ruler, Clip blocks, Tag markers/current Tag Range, and playhead in one shared sequence coordinate space. Clip clicks select and seek at the click position; clicking/tag dragging must not break timeline scrub, pan, or zoom behavior.

- [ ] **Step 1: Extend the offscreen QML integration test** to assert unified coordinates, clickable Clip selection, Tag add/previous/next controls, range highlight, shortcuts with/without text focus, Fit Clip, auto-project state, and absence of dropdown and range-operation toolbar buttons.
- [ ] **Step 2: Run `QT_QPA_PLATFORM=offscreen uv run --extra dev pytest -q tests/test_qml_ui_tuning.py`** and verify failures are due to the missing new UI behavior.
- [ ] **Step 3: Implement playback-row Tag controls and keyboard shortcuts** in `Main.qml` using the QML object names above and controller actions.
- [ ] **Step 4: Rework `Timeline.qml`** to paint and hit-test Clips, local Tags, active range, and playhead against the unified timeline model; remove obsolete dropdown and In/Out controls while preserving click/drag seek, pan, and zoom.
- [ ] **Step 5: Run the QML integration test and commit** with `feat(ui): unify clip tags and timeline playback`.

### Task 6: Documentation and complete verification

**Files:**
- Modify: `README.md`
- Verify: `src/`, `tests/`, native application launch.

- [ ] **Step 1: Update README controls and project workflow** for automatic New Project creation, Clip selection/export/delete, clip-local Tag Ranges, unified playback, Fit Clip/Fit Timeline, shortcuts, and source immutability.
- [ ] **Step 2: Run all checks**: `uv run --extra dev ruff format --check src tests`, `uv run --extra dev ruff check src tests`, `QT_QPA_PLATFORM=offscreen uv run --extra dev pytest -q`, `uv build`, and `git diff --check`.
- [ ] **Step 3: Launch `uv run --locked python -m robot_motion_studio`** and manually verify opening a dataset creates New Project, Tag/range interactions, cross-Clip playback, selected Clip Delete/Export, Fit Clip/Timeline, and source BVH remains byte-identical.
- [ ] **Step 4: Commit documentation with `docs: document unified timeline tags`** and report all verification results.
