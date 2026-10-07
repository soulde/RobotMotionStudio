# Independent Workspace Viewports Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Separate the top-level Viewport and Retarget tabs into independent view models while keeping the application playback clock shared.

**Architecture:** Keep `ViewportController` as the source-motion-only model and add a dedicated `RetargetViewportController` for scaled/robot layers, correspondences, selection, and transform state. `AppController` owns both and sends the same current timeline frame to the retarget model; QML binds each `SkeletonViewport` and the Retarget inspector to the appropriate model. Camera state remains local to each existing QML viewport instance.

**Tech Stack:** Python 3.11+, PySide6, Qt Quick/QML, NumPy, pytest, Ruff, uv.

**Spec:** `docs/superpowers/specs/2026-10-06-rms-independent-workspace-viewports-design.md`

## Global Constraints

- Keep peer `Viewport` and `Retarget` top-level tabs.
- Share only playback clock/current timeline frame and retarget service configuration/result needed to coordinate the application.
- The source viewport must not render scaled/robot layers; Retarget must not show raw source motion as a comparison layer.
- Retarget remains seekable but does not continuously play.
- Do not change project format, source dataset data, or retarget configuration persistence.
- Preserve unrelated existing worktree changes; stage only files belonging to each task.

## Review Focus

- Switching tabs must not make the source scene scale drive retarget framing; assert their bound model objects and layer inventories are distinct.
- Seeking at sequence boundaries or across clips must sample the correct retarget result frame; test mapped timeline frames including an unmapped frame.
- A missing or failed retarget result must leave the source viewport usable and show no stale robot/scaled layer as current; test result clear/failure handoff.
- Camera reset/navigation must not leak across workspaces; test independent QML camera properties and reset actions.
- Correspondence selection/config edits must affect only Retarget state; assert source model signals/data remain unchanged.

---

### Task 1: Split source and retarget viewport models

**Files:**
- Modify: `src/robot_motion_studio/viewport/controller.py`
- Create: `src/robot_motion_studio/viewport/retarget_controller.py`
- Test: `tests/test_retarget_viewport.py`

**Interfaces:**
- `ViewportController` remains the source-only QObject model. It exposes source `jointNames`, `jointParents`, `jointPositions`, `frameIndex`, `sceneSpan`, and follow-root state; `set_motion(skeleton, motion)` and `set_frame(frame)` update only source data.
- `RetargetViewportController(QObject)` exposes `scaledLayer`, `robotLayer`, `visibleLayers`, `viewMode` (always `"retarget"`), `timelineFrame`, `correspondences`, `selectedHumanJoint`, `selectedTransform`, and `correspondenceError`.
- `RetargetViewportController.set_comparison(result: RetargetResult | None, config: Mapping[str, object]) -> None` publishes the accepted result/config and rebuilds correspondence state.
- `RetargetViewportController.set_timeline_frame(frame: int) -> None` samples both layers at the same application timeline frame; `select_correspondence(human_joint: str) -> None` remains local to this model.

- [x] **Step 1: Write failing model separation tests** asserting `ViewportController` has no retarget layers/mode/correspondence state, while the dedicated model publishes only `scaled` and `robot`, selects correspondences, and reflects offset transforms.
- [x] **Step 2: Run `uv run pytest tests/test_retarget_viewport.py -q -k 'not qml_loaders'` and confirm the new separation assertions fail.**
- [x] **Step 3: Move retarget-only layer, result, correspondence, and selected-transform ownership into `RetargetViewportController`; keep reusable `SkeletonLayerView` behavior and its timeline-frame mapping.**
- [x] **Step 4: Add tests for result clearing, unmapped timeline frames, and updates to one model not emitting/changing the other model's state.**
- [x] **Step 5: Run `uv run pytest tests/test_retarget_viewport.py -q -k 'not qml_loaders'` and `uv run ruff check src/robot_motion_studio/viewport/controller.py src/robot_motion_studio/viewport/retarget_controller.py tests/test_retarget_viewport.py`; commit as `refactor(viewport): separate retarget view model`.**

### Task 2: Own and synchronize both models in AppController

**Files:**
- Modify: `src/robot_motion_studio/app/controller.py`
- Test: `tests/test_controller.py`
- Test: `tests/test_retarget_integration.py`

**Interfaces:**
- `AppController.viewport` continues to expose the source-only model.
- Add constant QObject property `AppController.retargetViewport` exposing the dedicated model.
- Source motion loading calls only `viewport.set_motion(...)`; accepted retarget results/config call only `retargetViewport.set_comparison(...)`.
- Every playback/timeline frame change sends the same timeline frame to `retargetViewport.set_timeline_frame(...)`, while source display continues to use the sequence-mapped source frame.

- [x] **Step 1: Write failing controller tests** asserting distinct `viewport` and `retargetViewport` instances, source motion updates only the source model, and seeking updates retarget timeline sampling without enabling continuous play.
- [x] **Step 2: Run the focused controller/integration tests and confirm they fail because the retarget model/property is absent or frames are not synchronized.**
- [x] **Step 3: Construct `RetargetViewportController` in `AppController`, expose `retargetViewport`, and route service result/config refreshes and timeline frame changes to it without changing the single playback clock.**
- [x] **Step 4: Test target/result clear, clip/sequence seeking, and active/inactive workspace transitions; ensure only Retarget changes on correspondence/config interaction.**
- [x] **Step 5: Run `uv run pytest tests/test_controller.py tests/test_retarget_integration.py -q` and Ruff on changed Python files; commit as `refactor(app): synchronize independent viewport models`.**

### Task 3: Bind each QML workspace to its own model

**Files:**
- Modify: `src/robot_motion_studio/qml/Main.qml`
- Modify: `src/robot_motion_studio/qml/RetargetInspector.qml`
- Modify: `tests/test_retarget_viewport.py`
- Modify: `tests/test_qml_ui_tuning.py`

**Interfaces:**
- `skeletonViewport.viewportModel` binds to `appController.viewport`.
- `retargetSkeletonViewport.viewportModel` binds to `appController.retargetViewport`.
- Retarget point selection calls `appController.retargetViewport.select_correspondence(humanJoint)`; transform edits still call `appController.set_retarget_config_value(...)`.
- `RetargetInspector` reads correspondence, selected joint, transform, and error state from `controller.retargetViewport`.
- Source camera reset/follow-root controls continue to target `appController.viewport`; Retarget camera state stays local to its `SkeletonViewport` instance.

- [x] **Step 1: Add failing offscreen QML assertions** for the two model object identities, source-only vs scaled/robot-only layers, inspector binding, and independent camera zoom/reset state.
- [x] **Step 2: Run `uv run pytest tests/test_retarget_viewport.py tests/test_qml_ui_tuning.py -q` and confirm the new assertions fail on the shared-model bindings.**
- [x] **Step 3: Rebind the Retarget viewport and inspector to `retargetViewport`; remove any source-view dependency on retarget mode while preserving the reusable renderer and its retarget-specific rendering path.**
- [x] **Step 4: Run focused tests and an offscreen QML load; verify the selected correspondence and gizmo still update config and that source camera actions stay isolated.**
- [ ] **Step 5: Commit as `fix(ui): bind workspaces to independent view models`.**

### Task 4: Verify the complete workspace flow

**Files:**
- Modify only files from Tasks 1–3 if integration failures require it.
- Test: `tests/test_controller.py`, `tests/test_retarget_viewport.py`, `tests/test_retarget_integration.py`, full suite.

**Interfaces:**
- No new public interfaces. Validate the APIs from Tasks 1–3 through the complete QML/application flow.

- [x] **Step 1: Add/complete an integration test** that loads source motion, activates Retarget, seeks across a clip boundary, observes correct scaled/robot frame data, then returns to Viewport and confirms its source model/camera are unchanged.
- [x] **Step 2: Run the focused integration test and repair only failures within this spec.**
- [x] **Step 3: Run `uv run pytest -q`, `uv run ruff check .`, `uv run ruff format --check` on changed Python files, `uv build`, and the offscreen QML startup check.**
- [ ] **Step 4: Review the scoped diff and `git status`; confirm no unrelated dirty files were staged or changed. Commit remaining scoped fixes as `test(viewport): verify independent workspace flow`.**
