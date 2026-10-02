# Robot Motion Studio v0.1.1 SOMA Retargeting Design

## Goal

Add SOMA-to-robot retargeting to Robot Motion Studio while retaining its native
Qt Quick interface, existing unified playback clock, and non-destructive source
motion workflow. The target for the integration is the user's GitHub fork of
`soma-retargeter`, pinned to its stable `cv0.1.0` tag.

## Scope and constraints

- Install `soma-retargeter` as an optional Git dependency from
  `https://github.com/soulde/soma-retargeter.git` at `cv0.1.0`; let `uv.lock`
  record the resolved commit. Do not vendor or modify the retargeter source.
- The base application remains compatible with Python >=3.11. The retarget
  extra inherits the fork's Python >=3.12 requirement; Python 3.11 users can
  keep using playback without the extra. The current RMS environment is Python
  3.13 and satisfies the fork's requirement.
- Keep Newton/Warp work out of the GUI process. Start a retarget worker only
  when a retarget operation is requested, and shut it down cleanly with RMS.
- The retarget worker is the only layer that imports `soma_retargeter`, Newton,
  and Warp. Application and QML code communicate through RMS-owned request and
  result data structures.
- Do not change the `.rmsproj` format in this milestone. Retargeter settings
  are application preferences, not project edit state; source BVH files remain
  read-only.
- Show the target robot as an articulated skeleton in the existing native
  viewport. Mesh rendering and a second renderer are out of scope.
- Use the existing master playback clock for source, scaled-source, and robot
  skeleton views. Do not introduce a second playback clock.

## Integration architecture

An RMS adapter translates selected source frames and retarget settings into
the fork's public pipeline inputs. The adapter constructs
`SomaRetargetingPipeline`, calls `add_input_motions()` and `execute()`, and
converts the returned `CSVAnimationBuffer` data to RMS-owned numeric arrays.
The adapter also derives robot joint world positions and hierarchy from the
target robot model so that RMS can render a skeleton without depending on the
fork's viewer.

The application controller owns request IDs and configuration revisions. It
sends work to a persistent spawned process and receives structured results.
Every result carries its request ID and configuration revision; the controller
discards stale results rather than replacing a newer pose. Small command and
status messages use process IPC. Motion results are bounded to the requested
frame range and must not be copied into QML as per-joint objects; they remain
numeric frame arrays in the application layer.

The optional integration is detected at runtime. If the extra is absent, RMS
continues to launch normally and reports how to install the retarget feature
when the user requests it.

## Data flow

1. The controller resolves the active BVH and selected Clip's ordered source
   frame ranges using the existing timeline sequence model.
2. For **Fit Current Frame**, it resolves the playhead's source frame and
   submits a one-frame animation buffer. For **Retarget Clip**, it assembles
   the selected Clip's frames in their current logical order, including
   non-contiguous source spans created by range edits.
3. The worker loads or reuses the SOMA skeleton and selected robot target,
   applies the fork configuration, and runs the retargeting pipeline.
4. The worker returns the requested robot joint animation and per-frame robot
   skeleton positions. The controller accepts the result only when its request
   and configuration revisions still match current state.
5. The viewport samples source, scaled-source, or robot skeleton data at the
   current master-clock frame. Retargeted Clip playback is frame-aligned with
   the selected Clip and does not change source data or project edit state.

## User interface

- Add a Retarget Inspector with a target selector populated from the fork's
  robot registry and controls backed by that target's existing fork config.
- Expose the Roadmap's scaler and solver parameters, joint-limit and smoothing
  weights, match targets, and position/rotation weights without defining a
  second RMS configuration schema. Unsupported or missing config fields are
  reported and are not silently replaced with invented defaults.
- Add **Fit Current Frame**, **Live Fit**, and **Retarget Clip** actions with
  visible idle/running/succeeded/failed status. Worker computation must never
  block the GUI event loop.
- Provide Source Only, Scaled Skeleton Only, Robot Only, Overlay, and
  Side-by-side view modes. The robot is drawn as joints and bones; a mesh is not
  required.
- Debounce Live Fit by 50–100 ms. A setting change increments the config
  revision, and a result for an older revision is ignored.
- Persist target selection and supported config overrides as local application
  preferences. This must not dirty or change `.rmsproj` files.

## Failure behavior

- Missing optional dependency: preserve playback and show the `uv` command to
  install the retarget extra (`uv sync --extra retarget`).
- Unsupported robot target, missing robot assets/config, or invalid fork
  config: show an actionable error and keep the previous valid preview.
- Worker startup, execution, or IPC failure: report the failure, clear the busy
  state, and keep RMS responsive.
- Source motion or Clip changes while a task is running: invalidate or ignore
  the old result; never apply it to a different motion or Clip.
- Shutdown requests a graceful worker stop, with a bounded termination path
  if the worker has already failed.

## Verification

- Core/controller tests cover source-frame assembly from contiguous and
  non-contiguous Clip ranges, request/revision handling, stale result
  rejection, and preservation of project/source state.
- Adapter tests mock the fork pipeline and verify input skeleton, frame order,
  sample rate, target/config forwarding, output frame count, and readable error
  propagation.
- Worker tests cover startup, success, failure, and shutdown without requiring
  a GPU or the real retargeter package.
- Offscreen QML tests cover target/config controls, busy/error states, view
  modes, and absence of GUI-thread pipeline calls.
- An optional integration smoke test uses the pinned fork, a small local SOMA
  BVH, and one target robot. Before running it, inspect GPU and system memory
  availability; do not start a full-dataset retarget as a test.
- Run the complete RMS test suite, Ruff checks, format checks, package build,
  and native-app startup check. Do not install the optional dependency or run
  GPU work until the user reviews and approves the implementation plan.

## Acceptance criteria

- RMS launches and plays datasets with or without the optional retarget extra.
- With the extra installed, a user can select a robot and obtain an
  asynchronous current-frame fit and selected-Clip retarget result from the
  user's `cv0.1.0` fork tag.
- Robot skeleton preview follows the existing master clock and the selected
  Clip's source-frame mapping.
- Stale computations cannot overwrite a newer target/config/motion result.
- Source BVH files and `.rmsproj` state are unchanged by fitting or
  retargeting; user settings persist separately.
- Source, scaled-source, and robot skeleton display modes work in the native
  viewport without adding a second renderer or mesh dependency.
