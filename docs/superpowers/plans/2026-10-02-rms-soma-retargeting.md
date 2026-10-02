# Robot Motion Studio v0.1.1 SOMA Retargeting Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add optional, asynchronous SOMA-to-robot retargeting using the user's `soma-retargeter` Git tag `cv0.1.0`, with robot skeletal previews synchronized to RMS playback.

**Architecture:** Keep retarget-specific types and clip-frame mapping independent from Newton. A spawned worker process owns the fork pipeline and Newton/Warp imports; an application service submits requests and rejects stale results; the existing viewport and master playback clock render accepted skeleton data.

**Tech Stack:** Python 3.13 runtime (base app remains Python >=3.11), `uv`, PySide6, QML/Qt Quick, multiprocessing, NumPy, optional `soma-retargeter` Git dependency at `cv0.1.0`, Newton 1.3 and Warp from the fork's dependency set.

**Spec:** `docs/superpowers/specs/2026-10-02-rms-soma-retargeting-design.md`

## Global Constraints

- Install `soma-retargeter` from `https://github.com/soulde/soma-retargeter.git` at `cv0.1.0`; `uv.lock` records the resolved commit.
- Keep the base application compatible with Python >=3.11; the optional retarget extra requires Python >=3.12.
- The worker process is the only runtime layer that imports `soma_retargeter`, Newton, or Warp.
- Do not vendor or modify the retargeter source.
- Do not change `.rmsproj` format; retain source BVH files as read-only.
- Render target robot as a skeleton in the existing Qt Quick viewport; no robot mesh or second renderer.
- Use the existing master playback clock; stale request/config results must not replace current preview state.
- Before optional dependency installation or GPU integration smoke tests, inspect `nvidia-smi`, `free -h`, and `pueue status`; do not launch full-dataset retargeting as a test.

## Review Focus

- Python 3.11 can launch and browse without the Python >=3.12 retarget extra — test base imports and startup with the optional module absent.
- A Clip with multiple non-contiguous source ranges is retargeted in playback order without including deleted frames — pin with a sequence mapping test.
- A worker result from a prior motion, Clip, target, or config revision cannot replace the current preview — pin each stale-result key in the service tests.
- A missing target/config or worker crash leaves the previous valid preview intact and clears the busy state — test adapter errors and abnormal worker exit.
- Closing RMS while a worker is idle or processing does not hang the UI or orphan the child process — test bounded worker shutdown.

---

### Task 1: Optional fork dependency and retarget domain data

**Files:**
- Modify: `pyproject.toml`
- Modify: `uv.lock`
- Create: `src/robot_motion_studio/core/retarget.py`
- Create: `tests/test_retarget_models.py`
- Modify: `tests/test_app_startup.py`

**Interfaces:**
- Produce frozen `RetargetRequest` with fields `request_id: int`, `config_revision: int`, `motion_path: str`, `clip_id: str`, `source_frame_indices: tuple[int, ...]`, `timeline_frame_indices: tuple[int, ...]`, `sample_rate: float`, `target: str`, `config: dict[str, object]`, and `operation: Literal["fit_frame", "retarget_clip"]`.
- Produce frozen `RetargetResult` with matching request/revision/motion/Clip identity, `source_frame_indices: tuple[int, ...]`, `timeline_frame_indices: tuple[int, ...]`, `joint_names: tuple[str, ...]`, `parent_indices: tuple[int, ...]`, `joint_values: np.ndarray`, `joint_positions: np.ndarray`, and `sample_rate: float`.
- Produce frozen `RetargetFailure` with `request_id: int`, `config_revision: int`, and `message: str`.
- These types validate positive sample rate, nonempty target/frame sequences, source/timeline frame alignment, aligned result dimensions, and a valid parent array. They must not import the fork or Qt.

- [x] **Step 1: Add failing model tests** for valid requests/results, empty frame sequences, nonpositive sample rate, mismatched result dimensions, and invalid parent indices.
- [x] **Step 2: Run** `uv run --locked pytest tests/test_retarget_models.py -q`; confirm the module/types are missing.
- [x] **Step 3: Implement the frozen data types** in `core/retarget.py`, using NumPy only for numeric result arrays and copying result arrays on construction.
- [x] **Step 4: Add an optional `retarget` extra** in `pyproject.toml` pointing to the Git URL at `cv0.1.0`; resolve and record the tag commit in `uv.lock` without installing the extra yet.
- [x] **Step 5: Test optionality** by confirming base app startup/import does not import `soma_retargeter`; run the model and startup tests.
- [x] **Step 6: Commit** as `feat(retarget): add optional fork dependency and data types`.

### Task 2: Clip-to-source frame assembly

**Files:**
- Create: `src/robot_motion_studio/retarget/__init__.py`
- Create: `src/robot_motion_studio/retarget/sequence.py`
- Create: `tests/test_retarget_sequence.py`

**Interfaces:**
- Produce `source_frames_for_clip(state: MotionEditState, clip_id: str) -> tuple[int, ...]`, preserving the Clip's ordered `source_ranges` and excluding all deleted spans.
- Produce `location_for_playhead(sequence: TimelineSequence, global_frame: int) -> TimelineLocation`, returning the Clip ID, global frame, Clip-local frame, and source frame for Fit Current Frame.
- `source_frames_for_clip` returns ordered source indices; request construction also records each corresponding global timeline index. `location_for_playhead` wraps the existing `TimelineSequence.locate_frame()` result.
- These helpers are pure Python and do not import PySide6, Newton, or the fork.

- [x] **Step 1: Write failing tests** for a whole-motion Clip, split Clips, a Clip with two non-contiguous source ranges, first/last valid frames, and `location_for_playhead` at a Clip boundary.
- [x] **Step 2: Run** `uv run --locked pytest tests/test_retarget_sequence.py -q`; confirm the mapping functions are missing.
- [x] **Step 3: Implement the two mapping functions** using existing `Clip.source_ranges`, `Clip.source_frame_at`, and `TimelineSequence` mappings; do not duplicate timeline arithmetic.
- [x] **Step 4: Run** the focused tests and `uv run --locked pytest tests/test_editing.py tests/test_timeline_sequence.py tests/test_retarget_sequence.py -q`.
- [x] **Step 5: Commit** as `feat(retarget): map clips to source frames`.

### Task 3: Fork adapter and robot FK conversion

**Files:**
- Create: `src/robot_motion_studio/retarget/soma_adapter.py`
- Create: `tests/test_soma_retarget_adapter.py`
- Modify: `pyproject.toml` only if the pinned fork's package source requires a resolver index.

**Interfaces:**
- Produce `SomaRetargetAdapter` with `run(request: RetargetRequest) -> RetargetResult`; its constructor accepts injected `load_bvh`, `pipeline_factory`, and `robot_fk` callables for isolated tests.
- This module is imported only inside the spawned worker. It loads the source BVH and robot registry from the fork, constructs `SomaRetargetingPipeline(skeleton, "soma", target, config)`, calls `add_input_motions()` then `execute()`, and returns RMS-owned NumPy arrays.
- Fit Current Frame supplies exactly one source pose; Retarget Clip supplies the selected Clip's ordered frames at its original sample rate.
- Convert the returned `CSVAnimationBuffer` frames through the target robot model's FK into joint world positions, names, and parents. Do not call the fork's viewer or write CSV/BVH files.

- [x] **Step 1: Write adapter tests** with injected fake loader, fork pipeline, and robot-FK callable; assert target/config forwarding, one-frame versus Clip frame order, sample rate, output frame count, FK hierarchy conversion, and typed errors for missing targets/config.
- [x] **Step 2: Run** `uv run --locked pytest tests/test_soma_retarget_adapter.py -q`; confirm `SomaRetargetAdapter` is missing.
- [x] **Step 3: Implement `SomaRetargetAdapter`** with a `from_installed_fork()` factory that lazily imports fork/Newton/Warp collaborators; keep those types inside this module and convert outputs before returning.
- [x] **Step 4: Run** the mocked adapter tests without importing or initializing Warp/Newton in the parent process.
- [x] **Step 5: Commit** as `feat(retarget): adapt the pinned SOMA pipeline`.

### Task 4: Spawned worker lifecycle and IPC

**Files:**
- Create: `src/robot_motion_studio/retarget/worker.py`
- Create: `tests/test_retarget_worker.py`

**Interfaces:**
- Produce `RetargetWorker` with `start() -> None`, `submit(request: RetargetRequest) -> None`, `poll() -> list[RetargetResult | RetargetFailure]`, and `stop(timeout_seconds: float = 2.0) -> None`.
- Use multiprocessing `spawn`. The worker imports `soma_adapter` only after entering the child target function. Parent-side IPC carries only RMS dataclasses and numeric arrays.
- Allow the worker's adapter factory to be injected as a module-level, spawn-picklable callable for tests; production defaults to `SomaRetargetAdapter.from_installed_fork()`.
- `RetargetFailure` must not expose a traceback as UI copy.

- [x] **Step 1: Write failing worker tests** for lazy startup, request/result round-trip using an injected fake adapter, adapter failure, unexpected child exit, and bounded shutdown while idle and busy.
- [x] **Step 2: Run** `uv run --locked pytest tests/test_retarget_worker.py -q`; confirm the worker API is missing.
- [x] **Step 3: Implement spawn-safe worker startup, command/result queues, exit monitoring, and bounded stop** in `retarget/worker.py`.
- [x] **Step 4: Run** worker tests and assert `soma_retargeter`, `newton`, and `warp` are absent from parent imports.
- [x] **Step 5: Commit** as `feat(retarget): isolate Newton in worker process`.

### Task 5: Qt retarget service and revision safety

**Files:**
- Create: `src/robot_motion_studio/app/retarget_service.py`
- Create: `tests/test_retarget_service.py`
- Modify: `src/robot_motion_studio/app/controller.py`

**Interfaces:**
- Produce `RetargetService(QObject)` with signals `stateChanged`, `resultChanged`, and `errorChanged`; properties `available`, `busy`, `status`, `error`, and `currentResult`; slots `fit_current_frame()`, `retarget_selected_clip()`, `set_target(name: str)`, `set_config_value(path: str, value: object)`, and `shutdown()`.
- `RetargetService` starts one worker on the first valid request. A `QTimer` polls worker messages without blocking Qt. Each motion/Clip/target/config change invalidates prior request and config revisions.
- Controller exposes service status, robot skeleton data, target names, and view mode to QML; project dirty state is not changed by retarget operations.

- [x] **Step 1: Write failing service/controller tests** for no-extra availability, request payload construction, busy/status signals, successful result, errors, stale result rejection after motion/Clip/config changes, and unchanged project/source state.
- [x] **Step 2: Run** `uv run --locked pytest tests/test_retarget_service.py tests/test_controller.py -q`; confirm the service and controller forwarding are missing.
- [x] **Step 3: Implement `RetargetService`** against an injected worker interface; poll asynchronously and discard any result with an obsolete request or revision.
- [x] **Step 4: Integrate the service into `AppController`** and shut it down during application close without changing existing playback/project behavior.
- [x] **Step 5: Run** service and controller tests; ensure fake worker tests never start a real process.
- [x] **Step 6: Commit** as `feat(retarget): coordinate async retarget requests`.

### Task 6: Skeleton layers and shared-clock viewport

**Files:**
- Modify: `src/robot_motion_studio/viewport/controller.py`
- Modify: `src/robot_motion_studio/qml/SkeletonViewport.qml`
- Modify: `tests/test_viewport_data.py`
- Create: `tests/test_retarget_viewport.py`

**Interfaces:**
- Extend viewport state to expose source, scaled-source, and robot `SkeletonDefinition`/`SkeletonMotion` layers sampled at the current master-clock frame.
- Keep the existing source skeleton properties and default appearance unchanged when no retarget result exists.
- View modes are `source`, `scaled`, `robot`, `overlay`, and `side_by_side`; side-by-side renders two instances of the existing Qt Quick skeleton Canvas, not a second rendering technology.

- [x] **Step 1: Write failing viewport tests** for layer replacement/clear, clamped frame sampling, shared-clock synchronization, missing retarget result, and all view-mode visibility combinations.
- [x] **Step 2: Run** `uv run --locked pytest tests/test_viewport_data.py tests/test_retarget_viewport.py -q`; confirm layer APIs are missing.
- [x] **Step 3: Implement layer state in `ViewportController`** and map the current global timeline frame to each accepted retarget result's Clip frame.
- [x] **Step 4: Update `SkeletonViewport.qml`** to render robot/scaled layers in source, scaled, robot, overlay, and side-by-side modes using the same skeleton Canvas implementation.
- [x] **Step 5: Run** focused viewport tests and the offscreen QML integration test.
- [x] **Step 6: Commit** as `feat(viewport): render retargeted robot skeleton`.

### Task 7: Inspector, preferences, and user feedback

**Files:**
- Create: `src/robot_motion_studio/qml/RetargetInspector.qml`
- Create: `src/robot_motion_studio/app/retarget_preferences.py`
- Modify: `src/robot_motion_studio/qml/Main.qml`
- Modify: `src/robot_motion_studio/app/retarget_service.py`
- Modify: `tests/test_qml_ui_tuning.py`
- Create: `tests/test_retarget_preferences.py`

**Interfaces:**
- `RetargetPreferences` stores target selection and only the supported fork-config overrides using `QSettings`; it never writes `.rmsproj` data.
- The Inspector binds to controller properties for target list, config values, busy/status/error state, and view mode. It does not import or construct fork objects.

- [x] **Step 1: Write failing preference tests** for default values, round-trip persistence, per-target overrides, and invalid/missing settings falling back to the fork's current defaults.
- [x] **Step 2: Run** `uv run --locked pytest tests/test_retarget_preferences.py -q`; confirm the preference API is missing.
- [x] **Step 3: Implement `RetargetPreferences`** with a stable QSettings group and explicit supported config key paths.
- [x] **Step 4: Add the Retarget Inspector** with target selection, scaler/solver controls, joint-limit/smoothing weights, match targets, position/rotation weights, Fit Current Frame, Live Fit (debounced 75 ms), Retarget Clip, and clear progress/error state; test that a burst of config edits submits one Live Fit request.
- [x] **Step 5: Extend QML tests** to cover dependency-missing feedback, controls, action enablement, busy/error status, Live Fit debounce, and view-mode binding.
- [x] **Step 6: Run** preference and QML integration tests; verify editing preferences does not set `projectDirty`.
- [x] **Step 7: Commit** as `feat(ui): add retarget inspector and controls`.

### Task 8: Optional integration smoke test and release checks

**Files:**
- Modify: `README.md`
- Modify: `docs/robot_motion_studio_codex_pack/docs/ROADMAP.md`
- Create: `tests/test_retarget_integration.py` (skip unless the retarget extra and explicit integration-test flag are enabled)

- [x] **Step 1: Document** `uv sync --extra retarget`, Python >=3.12 for the extra, supported robot targets, config location, skeleton view modes, and source-data immutability.
- [x] **Step 2: Add an opt-in integration smoke test** that loads a tiny local SOMA BVH, fits one frame, retargets a short Clip, validates output dimensions/FPS, and verifies the source file hash is unchanged.
- [x] **Step 3: Inspect** `nvidia-smi`, `free -h`, and `pueue status`; an active GPU training task was present, so the opt-in smoke remained disabled.
- [x] **Step 4: Run** `uv run --locked pytest -q`, `uv run --locked ruff check src tests`, `uv run --locked ruff format --check src tests`, `uv build`, and `git diff --check`.
- [x] **Step 5: Launch** the QML app through offscreen `create_engine()` and verify the inspector loads. Defer manual one-frame/Clip retarget checks because the optional backend is absent and GPU training is active.
- [x] **Step 6: Commit** as `docs(retarget): document v0.1.1 retarget workflow`.
