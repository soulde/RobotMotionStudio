# Retarget Workspace Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the retarget drawer with a seekable, auto-fitting workspace for scaled-source/robot comparison, editable local correspondence transforms, and portable target-config export.

**Architecture:** Keep Qt Quick rendering and the existing spawned CPU worker. Extend worker results with scaled-frame orientations and correspondence metadata, keep target-scoped transforms in user preferences, and have the service coalesce current-frame requests while rejecting stale results. Main QML presents peer Viewport/Retarget workspaces and two retarget configuration tabs; the viewport emits manipulator edits through the controller/service boundary.

**Tech Stack:** Python 3.11+, PySide6, Qt Quick/QML, NumPy, pytest, Ruff, uv.

**Spec:** `docs/superpowers/specs/2026-10-02-rms-retarget-workspace-design.md`

## Global Constraints

- Preserve CPU-only single-frame fitting in the persistent spawned retarget worker; the GUI process does not run Newton/Warp.
- Retarget mode pauses continuous playback but preserves seeking and frame stepping on the master timeline.
- Do not expose an editable global/root XYZ offset; only per-joint `scaler.human_joint_offsets` are editable.
- Keep settings user-local and target-scoped; do not write tuning into `.rmsproj` or source BVH.
- Keep explicit Retarget Clip separate from automatic current-frame fits.
- Export the selected target's complete effective `retargeter` and `scaler` config as JSON; do not invent unsupported fork fields.
- Preserve unrelated existing worktree changes; stage only files belonging to each task.

## Review Focus

- Scrubbing or editing while a fit is active must retain only the latest pending request; test latest-wins behavior and request identity.
- A result for another frame/config/target must not replace the displayed preview; test stale-result rejection and frame attribution.
- Missing/invalid fork config fields must not be synthesized; test unsupported offsets/mappings are rejected without preference mutation.
- Retarget mode must pause playback without disabling seek/step; test workspace transitions and transport bindings.
- Cancelled or failed config export must leave preferences, project, and current preview unchanged; test cancel and filesystem failure paths.

---

### Task 1: Model scaled orientations and target-local transform preferences

**Files:**
- Modify: `src/robot_motion_studio/core/retarget.py`
- Modify: `src/robot_motion_studio/retarget/soma_adapter.py`
- Modify: `src/robot_motion_studio/app/retarget_preferences.py`
- Create or modify: `src/robot_motion_studio/app/retarget_config_export.py`
- Test: `tests/test_retarget_models.py`
- Test: `tests/test_soma_retarget_adapter.py`
- Test: `tests/test_retarget_preferences.py`
- Test: `tests/test_retarget_config_export.py`

**Interfaces:**
- `RetargetResult.scaled_joint_orientations: np.ndarray | None` has shape `[frames, scaled_joints, 4]`, finite XYZW quaternions; it is present with the scaled hierarchy fields.
- `RetargetPreferences.set_override(target, path, value, defaults) -> bool` accepts `scaler.human_joint_offsets.<human_joint>` in the fork-native shape `[[tx, ty, tz], [qx, qy, qz, qw]]`; validate finite translation, finite non-zero quaternion, and normalize quaternion on storage/read.
- `build_target_config_export(target: str, effective_config: Mapping[str, object]) -> dict[str, object]` returns `{"target": target, "retargeter": ..., "scaler": ...}` after validating both sections; no fork defaults are fabricated.

- [x] Add failing tests for scaled orientation dimensions/finite validation and preference round-trip of one translation+quaternion offset; assert zero quaternion and unsupported keys are rejected.
- [x] Run `uv run pytest tests/test_retarget_models.py tests/test_retarget_preferences.py -q` and confirm the new assertions fail.
- [x] Add scaled orientations to `RetargetResult`; derive scaled skeleton world orientations from the same fork scaler/FK frame used to generate scaled joint positions in `SomaRetargetAdapter`, preserving XYZW order.
- [x] Implement transform validation/normalization and `build_target_config_export()` in the owned preference/export modules; export copies only the existing complete `retargeter` and `scaler` sections.
- [x] Add adapter tests proving configured joint translation and quaternion reach the scaler and returned orientation aligns with returned positions.
- [x] Run the four focused test modules and Ruff on changed Python files; commit as `feat(retarget): expose local transform data`.

### Task 2: Add latest-wins automatic fit scheduling and JSON export service

**Files:**
- Modify: `src/robot_motion_studio/app/retarget_service.py`
- Modify: `src/robot_motion_studio/app/controller.py`
- Modify: `src/robot_motion_studio/retarget/worker.py` only if required by protocol
- Test: `tests/test_retarget_service.py`
- Test: `tests/test_controller.py`
- Test: `tests/test_retarget_integration.py`

**Interfaces:**
- `RetargetService.set_workspace_active(active: bool) -> None` pauses/cancels continuous behavior outside Retarget; activation schedules the current frame when context and target config are ready.
- `RetargetService.schedule_current_frame_fit() -> None` debounces a single-frame request; at most one fit is submitted/in flight and one replaceable latest request is retained.
- `RetargetService.export_config(path: str) -> bool` writes UTF-8 JSON from `build_target_config_export()` and reports errors without changing settings or result state.
- `MainController.set_retarget_workspace_active(active: bool) -> None` forwards workspace lifecycle; `MainController.save_retarget_config(path: str) -> bool` exposes export.

- [x] Add service tests for activation, frame seek, target/config edits, rapid scrubs, one active plus one latest pending request, stale frame/config rejection, and explicit clip operation independence.
- [x] Run focused service/integration tests to verify failures before implementation.
- [x] Implement active-workspace state, debounced automatic scheduling, replaceable pending request, and poll completion handoff; do not invalidate the active worker process merely to supersede a frame request.
- [x] Ensure accepted `fit_frame` results match request ID, config revision, motion, clip, and source/timeline frame; retain the prior result with stale-frame status on failure.
- [x] Add controller wrappers and service JSON export with atomic file replacement; cancellation is handled by the QML caller by not invoking export.
- [x] Run focused service/controller/integration tests and Ruff; commit as `feat(retarget): coalesce live frame fits`.

### Task 3: Add comparison viewport correspondence selection and local gizmo

**Files:**
- Modify: `src/robot_motion_studio/viewport/controller.py`
- Modify: `src/robot_motion_studio/qml/SkeletonViewport.qml`
- Modify: `src/robot_motion_studio/app/controller.py` for point/transform slots if not already added in Task 2
- Test: `tests/test_retarget_viewport.py`
- Test: `tests/test_qml_ui_tuning.py`

**Interfaces:**
- `ViewportController.set_retarget_comparison(result: RetargetResult | None, config: Mapping[str, object]) -> None` publishes only scaled-source and robot layers, scaled orientations, and valid source/robot correspondence records.
- QML selection emits `retargetPointSelected(human_joint: str)`; transform edits emit `retargetTransformEdited(human_joint: str, transform: list[list[float]])` in fork-native translation/quaternion shape.
- Translation and rotation drag deltas are applied in the selected point's current local frame; empty-space drags continue to orbit/pan/zoom.

- [x] Add tests for scaled+robot-only layer visibility, correspondence matching/highlighting, selecting a source point, and preserving camera gestures outside the hit area.
- [x] Add tests for axis translation and rotation-ring edits producing valid local transforms, updating numeric state, and emitting config changes without a global/root offset path.
- [x] Run `uv run pytest tests/test_retarget_viewport.py tests/test_qml_ui_tuning.py -q` and confirm new cases fail.
- [x] Implement comparison data publication and render correspondence markers with selected source/robot endpoints highlighted.
- [x] Implement a lightweight Qt Quick gizmo: local XYZ translation axes and rotation rings; route edits through controller to `scaler.human_joint_offsets` and refresh from the effective config.
- [x] Run focused viewport/QML tests and offscreen QML load; commit as `feat(viewport): add retarget transform gizmo`.

### Task 4: Replace the drawer with parallel workspace tabs and retarget inspector tabs

**Files:**
- Modify: `src/robot_motion_studio/qml/Main.qml`
- Modify: `src/robot_motion_studio/qml/RetargetInspector.qml`
- Modify: `src/robot_motion_studio/qml/SkeletonViewport.qml` as needed for workspace mode
- Modify: `src/robot_motion_studio/app/controller.py` for file dialog/export wiring
- Test: `tests/test_qml_ui_tuning.py`
- Test: `tests/test_controller.py`

**Interfaces:**
- Central workspace has peer `Viewport` and `Retarget` tabs; Dataset browser, transport, and Timeline stay shared.
- Retarget inspector has `Scale & Offset` and `IK Mapping & Parameters` tabs; target/status remain visible, scale ratio and selected local transform appear in the first tab, mappings/weights/supported solver controls in the second.
- Entering Retarget pauses playback and disables Play while preserving seek, previous/next frame, and time/frame entry; each seek/step automatically requests fit.
- `Save Config` opens a JSON save dialog; initial directory follows the dataset directory when available, and cancel performs no write.

- [x] Update QML contract tests for top-level peer tabs, no drawer, two inspector tabs, visible target/status/save action, and shared transport/timeline.
- [x] Add controller tests for workspace pause/seek behavior and save-dialog cancellation/export routing.
- [x] Run focused QML/controller tests to confirm the new contract fails.
- [x] Replace the drawer with the central workspace switcher and right-side inspector tabs; retain Retarget Clip as a distinct explicit control.
- [x] Wire workspace activation and transport state to Task 2 service API; wire point/transform edits to Task 3 signals and selected config values.
- [x] Add a JSON save dialog and call `save_retarget_config(path)` only for a non-empty accepted path.
- [x] Run `uv run pytest tests/test_qml_ui_tuning.py tests/test_controller.py -q` and offscreen QML load; commit as `feat(ui): add retarget tuning workspace`.

### Task 5: End-to-end verification and integration cleanup

**Files:**
- Modify only files from Tasks 1–4 as required by failing integration checks.
- Test: `tests/test_retarget_integration.py`, full test suite.

**Interfaces:**
- No new public interfaces; verify the interfaces defined above as a complete user flow.

- [x] Add or complete an integration test that activates Retarget, seeks a frame, observes one current-frame fit, changes a local transform, observes a newer fit, exports complete JSON, and confirms the explicit Clip action remains available.
- [x] Run the focused integration test and fix only failures in the agreed scope.
- [x] Run `uv run pytest -q`, `uv run ruff check .`, changed-Python-file format checks, and `uv build`.
- [x] Run an offscreen QML startup/load check and the application's native startup smoke check without launching full-dataset retarget processing.
- [x] Review `git diff` and `git status`; ensure unrelated pre-existing changes remain unstaged and untouched; commit remaining scoped fixes as `test(retarget): verify workspace flow`.
