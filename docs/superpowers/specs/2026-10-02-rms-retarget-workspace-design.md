# Robot Motion Studio Retarget Workspace Design

## Goal

Replace the current right-side Retarget drawer with a dedicated native
retarget-tuning workspace. The workspace lets a user compare the current
scaled SOMA pose with the selected robot's MJCF-derived skeleton, manipulate
per-joint local offsets visually, and immediately inspect the single-frame
retarget result while stepping through the source motion.

## Confirmed scope

- Keep the Dataset browser, project bar, master playback clock, and Timeline.
- Add top-level `Viewport` and `Retarget` tabs to the central workspace.
- In the Retarget tab, pause continuous playback. Seeking and single-frame
  stepping remain available; do not introduce another clock.
- The left Retarget viewport overlays only the scaled source skeleton and the
  selected robot's articulated MJCF-derived skeleton. The raw source skeleton
  is not shown in this workspace.
- Show source-to-robot IK correspondence points. Selecting a correspondence
  highlights both endpoints and displays a local transform manipulator on the
  scaled-source endpoint.
- Allow mouse manipulation of that mapped point's local translation offset
  and rotation. Translation handles follow the point's local coordinate frame;
  rotation handles change that frame and its orientation offset. Numeric values
  may be shown in the Scale & Offset tab and stay synchronized with the
  manipulator.
- The global/root XYZ transform is automatic and is not an editable
  configuration parameter. Do not add a global root-offset field or gizmo.
- Keep the target preset's scaler joint offsets as the initial values. Edited
  per-joint transforms are user overrides scoped to the selected robot.
- The right panel has two tabs: `Scale & Offset` and `IK Mapping & Parameters`.
- Add `Save Config` to export the selected robot's complete effective
  retargeter and scaler configuration as JSON. Existing local preferences keep
  saving automatically; the exported JSON is an explicit portable backup and
  is not written into `.rmsproj`.
- Preserve the existing explicit `Retarget Clip` operation. Automatic fitting
  is a separate current-frame operation.
- Source BVH and project data remain unchanged by tuning, fitting, or export.

## Workspace layout

The central content switches between the existing Viewport and the new
Retarget workspace. The Dataset browser remains at the left and the transport
and Timeline remain below both workspaces. Entering Retarget pauses playback;
the play action is unavailable while the Retarget workspace is active, while
previous/next frame, time/frame entry, and Timeline seek continue to operate.

The Retarget workspace has a comparison viewport on the left and a configuration
panel on the right. A target selector and fit status are visible without
scrolling. The configuration panel's Scale & Offset tab edits the target's
`human_scale_ratio` and exposes the selected correspondence's local transform.
The IK Mapping & Parameters tab edits source-to-MJCF body mappings, translation
and rotation weights, and supported solver settings. It uses the selected
target's fork-provided configuration as the source of truth; it must not invent
missing fork fields.

## Viewport and manipulator

Reuse the existing Qt Quick skeleton renderer and its camera controls; do not
add a second rendering technology or robot mesh renderer. Add a Retarget
comparison mode that renders the scaled effectors and robot body hierarchy in
one shared coordinate view. Distinct colors identify the two skeletons and
correspondence markers identify the mapped endpoints. Translation and rotation
matches are distinguishable when their MJCF body names differ.

The user selects a mapped human/robot correspondence by clicking a mapped
scaled-skeleton marker. The renderer highlights its robot target and draws a
local XYZ translation gizmo and rotation rings at the scaled point. Dragging a
translation axis changes the selected entry in the target scaler's
`human_joint_offsets`; dragging a rotation ring updates its quaternion. The
gizmo axes rotate with that local transform. The right panel reflects the same
values. Clicking empty viewport space retains camera orbit/pan/zoom behavior.

The gizmo only edits per-joint scaler transforms. Root/world placement follows
the existing automatic source/target coordinate handling and has no manual
global XYZ control. Any existing fork-provided root coordinate behavior remains
authoritative.

## Retarget data flow and scheduling

The existing master clock remains authoritative. When the Retarget workspace is
entered, RMS pauses continuous playback and schedules a fit of the current
source frame. A frame seek/step or a supported config edit schedules another
single-frame CPU fit after a short debounce. Mouse-drag updates are coalesced
and fitting starts after manipulation settles; the viewport can still reflect
the local gizmo value immediately.

The GUI process never imports or runs Newton/Warp operations. The persistent
spawned retarget worker owns the optional fork pipeline. The service permits at
most one in-flight single-frame fit and one replaceable latest pending request.
Rapid seeking or manipulation replaces the pending request instead of
accumulating obsolete work. Results are accepted only when motion, source
frame, target, request ID, and configuration revision match the current
workspace state. Stale results are discarded. The explicit Retarget Clip
operation continues to use the existing sequence mapping and does not change
the automatic single-frame tuning behavior.

## Configuration persistence and export

Target selection, scale ratio, and per-joint translation/quaternion overrides
are stored in user-local preferences, scoped by target. IK mappings and
supported solver overrides continue to use the same target-scoped preference
store. These changes do not dirty the project and are not saved in `.rmsproj`.

`Save Config` writes the complete effective target configuration, including
fork defaults plus current overrides, to a user-selected JSON file. The JSON
contains the target identifier and distinct `retargeter` and `scaler` objects,
so it can be inspected and reused without RMS-specific runtime objects. Export
failure leaves preferences and the current preview untouched and reports an
actionable error. Importing configs is outside this scope.

## Failure behavior

- If the optional retarget dependency is absent, keep playback and the normal
  Viewport functional; the Retarget workspace explains how to install the
  extra.
- If a selected target, mapped body, or configuration entry is invalid, report
  the problem and do not silently substitute invented defaults.
- A failed fit preserves the last valid preview and shows which frame it
  represents; the status makes clear when that preview is stale for the current
  frame.
- Worker or IPC failure clears loading/busy state, reports an error, and leaves
  RMS responsive. New edits continue to replace stale pending work.
- JSON export failure does not modify the project or source motion.

## Verification

- Preference tests cover per-target scale and local transform overrides,
  quaternion validation/round-trip, and separation from project state.
- Adapter tests confirm local translation/quaternion values reach the fork's
  scaler config and root XYZ is not exposed as a user override.
- Service/worker tests cover automatic fit on Retarget activation, frame and
  config changes, debounce, one-in-flight/latest-pending behavior, stale result
  rejection, CPU single-frame execution, and explicit Clip retarget preservation.
- Viewport/QML tests cover parallel workspace tabs, scaled/robot-only overlay,
  correspondence highlighting, selecting a point, local translation and
  rotation manipulation, synchronized value display, camera gestures,
  paused-but-seekable transport, and visible busy/error/stale status.
- Config export tests validate the JSON target, effective retargeter/scaler
  content, file-dialog cancellation, and write failures.
- Run the full test suite, Ruff lint/format checks, package build, offscreen QML
  load, and native startup check. Optional backend verification remains a small
  local single-frame CPU smoke test; do not start full-dataset processing.

## Acceptance criteria

- The Retarget tab is a peer of Viewport and does not open as a drawer.
- It shows only the scaled source and selected robot skeleton, with visible
  correspondence points in the same comparison view.
- A selected correspondence has a mouse-operable local translation/rotation
  manipulator whose changes update the scaler offset and trigger a latest-frame
  fit. There is no editable global root XYZ parameter.
- Continuous playback is paused/disabled in Retarget, while Timeline seeking
  and single-frame stepping automatically refit the newly selected frame.
- Scale, mapping, and solver edits trigger an automatic current-frame refit;
  stale work cannot replace a result for a newer frame or config.
- `Save Config` exports the complete effective target config to JSON; normal
  per-user preference saving remains automatic and all tuning remains outside
  `.rmsproj` and the original BVH.
- Retarget Clip remains an explicit operation separate from current-frame
  interactive tuning.
