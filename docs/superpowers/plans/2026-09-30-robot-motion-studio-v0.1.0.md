# Robot Motion Studio v0.1.0 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a native desktop SOMA BVH dataset browser and synchronized motion player for v0.1.0.

**Architecture:** Python core models, BVH/dataset adapter, and a monotonic `PlaybackClock` feed an application controller through typed APIs. PySide6/QML presents the dataset browser, player, timeline, and native skeleton viewport; QML never accesses BVH files or owns playback time.

**Tech Stack:** Python 3.11+, PySide6 / Qt 6, Qt Quick / QML, NumPy, pytest.

**Spec:** `docs/superpowers/specs/2026-09-30-robot-motion-studio-v0.1.0-design.md`; detailed requirements: `docs/robot_motion_studio_codex_pack/docs/CODEX_TASK.md` and `docs/robot_motion_studio_codex_pack/docs/ACCEPTANCE.md`.

## Global Constraints

- Keep the application native desktop; do not use Electron, Browser, React, Three.js, Flask, FastAPI, WebSocket, or an HTTP local server.
- Support SOMA BVH only in v0.1.0.
- `PlaybackClock` is the only playback time source and derives position from monotonic elapsed time.
- Keep core business logic in Python; QML handles presentation and interaction.
- Do not implement Trim, Delete, Split, Retarget, robot rendering, Newton, or SOMA configuration.
- Keep the app launchable with `python -m robot_motion_studio` as tasks land.
- Public Python APIs have type annotations; BVH third-party types do not escape the adapter boundary.

## Review Focus

- BVH channels in differing rotation orders and joints without channels must retain correct local transforms; test a multi-joint fixture with non-XYZ rotation order and an End Site.
- Zero-frame or malformed BVH files must produce a clear parse error rather than invalid timing arrays; test missing/invalid frame metadata and truncated motion rows.
- Frame/time rounding at half-frame positions and clip endpoints must stay in range and synchronize; test conversion and seek at start, midpoint, and end.
- Dataset roots may contain spaces, mixed-case `.BVH`, and unreadable/non-BVH files; test normalized extension matching, relative paths, and per-file scan resilience.
- Loading a second motion while playing must stop/reset the old clock and publish only the new motion state; test controller-level load transition.

---

### Task 1: Package bootstrap and core models

**Files:**
- Create: repository-root `pyproject.toml` and `README.md`.
- Create: `src/robot_motion_studio/__main__.py`, `src/robot_motion_studio/app/`, `src/robot_motion_studio/core/models.py`.
- Create: `tests/test_models.py`.

**Interfaces:**
- Produces immutable or validated `MotionInfo(path: Path, name: str, relative_path: Path, frame_count: int, fps: float, duration: float)`.
- Produces `SkeletonDefinition(joint_names: list[str], parents: np.ndarray, rest_offsets: np.ndarray)` and `SkeletonMotion(fps: float, local_positions: np.ndarray, local_rotations: np.ndarray, global_positions: np.ndarray, global_rotations: np.ndarray)`.
- Produces `PlaybackState(current_time: float, current_frame: int, duration: float, total_frames: int, fps: float, speed: float, playing: bool, direction: int)`.
- `python -m robot_motion_studio` creates `QGuiApplication`, loads `Main.qml`, and opens a basic window.

- [ ] **Step 1: Write model validation and package entry-point tests** for valid dimensions and invalid fps, parent indices, and inconsistent motion array shapes.
- [ ] **Step 2: Run the focused tests and confirm they fail** because the package/models are not implemented.
- [ ] **Step 3: Implement repository-root package metadata, typed models, and minimal QML window.** Place installable code under repository-root `src/`; preserve the task-pack skeleton as reference material.
- [ ] **Step 4: Run focused tests and launch smoke check** (`python -m robot_motion_studio`) with offscreen Qt where a display is unavailable.

### Task 2: SOMA BVH parser and forward kinematics

**Files:**
- Create: `src/robot_motion_studio/dataset/adapters/soma_bvh.py`.
- Create: `tests/fixtures/bvh/` and `tests/test_bvh_parser.py`.

**Interfaces:**
- `parse_bvh(path: Path) -> SkeletonMotion` parses a file into core arrays.
- `parse_bvh_text(text: str) -> SkeletonMotion` supports deterministic fixture testing.
- `compute_global_transforms(skeleton: SkeletonDefinition, local_positions: np.ndarray, local_rotations: np.ndarray) -> tuple[np.ndarray, np.ndarray]` computes FK.
- Adapter output uses arrays shaped `[T, J, 3]` for positions and `[T, J, 4]` for quaternion rotations; frame time is converted to `fps = 1 / frame_time`.

- [ ] **Step 1: Write fixture-based tests** for hierarchy, channel order, frame count, frame time/FPS, root translation, local pose, FK shape, and known child global position.
- [ ] **Step 2: Run parser tests and confirm expected failures.**
- [ ] **Step 3: Implement a small in-house parser** for BVH hierarchy, channels, motion rows, Euler channel order, and parent-first FK; raise a typed parse error for malformed input.
- [ ] **Step 4: Run parser tests**, including the Review Focus malformed and varied-channel cases.

### Task 3: Dataset scanner and metadata index

**Files:**
- Create: `src/robot_motion_studio/dataset/scanner.py`.
- Create: `tests/test_dataset_scanner.py`.

**Interfaces:**
- `scan_dataset(root: Path) -> list[MotionInfo]` recursively indexes BVH files and preserves relative paths.
- `filter_motions(motions: Sequence[MotionInfo], query: str) -> list[MotionInfo]` searches case-insensitively by name or relative path.
- Metadata scan reads BVH header timing and frame count without retaining parsed motion arrays; individual unreadable files are skipped with diagnostics.

- [ ] **Step 1: Write temporary-directory tests** for recursive discovery, relative directory preservation, case-insensitive search, refresh by rescanning, mixed-case extensions, and malformed-file resilience.
- [ ] **Step 2: Run scanner tests and confirm expected failures.**
- [ ] **Step 3: Implement scan/index/search** with deterministic path ordering and per-file errors returned or logged for the UI.
- [ ] **Step 4: Run scanner tests.**

### Task 4: Playback clock and time parsing

**Files:**
- Create: `src/robot_motion_studio/core/playback.py`.
- Create: `src/robot_motion_studio/core/timecode.py`.
- Create: `tests/test_playback.py` and `tests/test_timecode.py`.

**Interfaces:**
- `PlaybackClock(fps: float, total_frames: int, monotonic: Callable[[], float] = time.monotonic)` exposes `state`, `play()`, `pause()`, `seek_time(seconds: float)`, `seek_frame(frame: int)`, `step_frame(delta: int)`, `jump_seconds(delta: float)`, `set_speed(speed: float)`, `set_direction(direction: int)`, and `tick() -> PlaybackState`.
- Position derives from monotonic elapsed time, speed, and direction; frame is rounded from time and clamped to `[0, total_frames - 1]`.
- `parse_time_input(value: str) -> float` accepts seconds and `MM:SS[.fraction]` forms and rejects invalid/negative values.

- [ ] **Step 1: Write deterministic-clock tests** for play/pause, seek by time/frame, step, reverse, speed change while playing, elapsed-time progression without cumulative tick drift, and both bounds.
- [ ] **Step 2: Write time parser tests** for `12.5`, `00:12.5`, `00:12.500`, malformed input, and negative input; run to confirm failures.
- [ ] **Step 3: Implement the monotonic clock and parser** with one state snapshot per update.
- [ ] **Step 4: Run playback and time parser tests.**

### Task 5: Application controller and dataset browser

**Files:**
- Create: `src/robot_motion_studio/app/controller.py`.
- Create: `src/robot_motion_studio/qml/Main.qml` and browser components.
- Create: `tests/test_controller.py`.

**Interfaces:**
- `AppController(QObject)` exposes dataset root, motion list, active motion metadata, `PlaybackState`, selected index, status/error text, and skeleton frame data through Qt properties/signals.
- Slots: `choose_dataset_root()`, `set_dataset_root(path: str)`, `refresh_dataset()`, `set_search_query(query: str)`, `load_motion(index: int)`, `previous_motion()`, `next_motion()`, plus playback forwarding methods.
- Loading a motion parses it once, stops the old clock, constructs the new clock, resets to frame zero, and publishes a single coherent state update.

- [ ] **Step 1: Write controller tests** for root scan, search, previous/next bounds, loading and reset, and parse failure status.
- [ ] **Step 2: Run controller tests and confirm expected failures.**
- [ ] **Step 3: Implement the controller and QML dataset browser** with directory grouping, search, reload, motion selection, previous/next, and `index / total`.
- [ ] **Step 4: Run controller tests and launch the GUI** to inspect basic browser flow.

### Task 6: Player controls, shortcuts, and synchronization

**Files:**
- Modify: `src/robot_motion_studio/app/controller.py` and `src/robot_motion_studio/qml/Main.qml`.
- Create: `src/robot_motion_studio/qml/PlayerControls.qml`.
- Modify: `tests/test_controller.py`.

**Interfaces:**
- Controller slots expose play/pause, reverse, previous/next frame, ±5 seconds, time/frame seek, speed change, Home/End, and periodic clock update.
- Speed presets are `0.1x`, `0.25x`, `0.5x`, `1x`, `1.5x`, `2x`, and `4x`.
- QML shortcuts map Space, Left/Right, Shift+Left/Right, J/K/L, Home, and End to controller slots.

- [ ] **Step 1: Add tests** for controller forwarding and synchronization of frame/time/viewport source after arbitrary seek and at clip boundaries.
- [ ] **Step 2: Run the new tests and confirm failures.**
- [ ] **Step 3: Implement player controls and editable time/frame fields**; invalid entry reports validation feedback and preserves the last valid position.
- [ ] **Step 4: Run focused tests and manually check shortcuts and live speed changes.**

### Task 7: Native skeleton viewport and timeline

**Files:**
- Create: `src/robot_motion_studio/viewport/` renderer/controller files.
- Create: `src/robot_motion_studio/qml/Timeline.qml` and viewport QML integration.
- Create: `tests/test_viewport_data.py` for frame-data mapping.

**Interfaces:**
- `ViewportController.set_motion(motion: SkeletonMotion)`, `set_frame(frame: int)`, `reset_camera()`, and `set_follow_root(enabled: bool)` consume controller state only.
- The renderer receives joint positions and skeleton parent links for one frame; camera gestures update only view state, never playback time.
- Timeline maps pointer position and visible time range through controller seek APIs; zoom, pan, whole-clip fit, click seek, and drag seek do not keep an independent playhead time.

- [ ] **Step 1: Write tests** that the selected frame's global joint positions and parent links are passed to the renderer unchanged and that timeline coordinate mapping clamps to clip bounds.
- [ ] **Step 2: Run focused tests and confirm failures.**
- [ ] **Step 3: Implement native Qt rendering** for joints, bones, ground grid, and world axes; add orbit, pan, zoom, reset, and follow-root. Prefer the Qt-native route established by an environment smoke check.
- [ ] **Step 4: Implement timeline ruler, playhead, seeking, zoom, pan, and whole-clip fit.**
- [ ] **Step 5: Run tests and manually inspect a representative SOMA BVH** for axis orientation, stable skeleton, and playhead/time/frame agreement.

### Task 8: Documentation and release verification

**Files:**
- Modify: repository-root `README.md` and `pyproject.toml`.
- Create or consolidate: `tests/` coverage for all acceptance-critical core behavior.

**Interfaces:**
- README documents installation, launch command, shortcuts, and supported dataset/BVH layout.
- Root package installs with `pip install -e .`; developer extras provide pytest and ruff.

- [ ] **Step 1: Add any remaining acceptance tests** for model checks, boundary cases, and scanner behavior before closing coverage gaps.
- [ ] **Step 2: Run the complete test suite** and fix failures attributable to this work.
- [ ] **Step 3: Run formatting/lint checks and the documented launch command.**
- [ ] **Step 4: Complete a manual acceptance pass** for dataset selection, motion navigation, controls, shortcuts, timeline gestures, and viewport synchronization; record any environment-dependent limitation.
- [ ] **Step 5: Update README** with exact installation, launch, keyboard, and dataset-format instructions.
