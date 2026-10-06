# Independent Viewport Workspace Models Design

## Goal

Make the top-level `Viewport` and `Retarget` workspaces independent views with
separate data models. The normal viewport must remain a source-motion viewer;
the retarget workspace must own its scaled skeleton, target robot, comparison
points, and local transform gizmo. Neither workspace's rendering state should
depend on the other's mode or data.

## Current issue

The QML creates a separate `SkeletonViewport` item for each top-level tab, but
both items receive the same `appController.viewport` model. That model combines
source motion, retarget layers, correspondences, and a `viewMode` switch. Thus
the canvases are separate, but their view data and mode are coupled. This also
makes source scene dimensions and retarget comparison framing easier to mix up.

## Confirmed design

- Keep two peer top-level tabs: `Viewport` and `Retarget`.
- Give the normal `Viewport` its own source-only viewport model. It owns source
  skeleton/motion display state and keeps its existing camera and follow-root
  controls.
- Give the `Retarget` workspace a dedicated retarget viewport model. It owns
  the scaled-source and robot layers, correspondence points, selected
  correspondence, transform values, and retarget-specific rendering state.
- Keep each `SkeletonViewport` instance's camera state independent. Reset,
  pan, orbit, zoom, and framing in one workspace must not affect the other.
- Share only the playback clock/current timeline frame and the retarget service
  configuration/result that are required to coordinate the application.
- On frame changes, update the retarget view from the selected source frame and
  latest accepted retarget result. Retarget remains seekable but does not
  continuously play.
- Retarget point selection and manipulator edits update the retarget
  configuration and request a fit; they do not change the source viewport
  model.
- Keep the existing right-side `Scale & Offset` and `IK Mapping & Parameters`
  tabs inside the Retarget workspace. They are configuration panels, not
  alternate viewport modes.
- Do not change project format, source dataset data, or retarget configuration
  persistence as part of this separation.

## Design boundary

The two workspaces may use the same `SkeletonViewport.qml` renderer component,
but must be bound to different model instances with explicit responsibilities.
This is model/data separation, not a requirement to duplicate rendering code.
The source view must not render scaled/robot layers; the retarget view must not
show raw source motion as a comparison layer.

## Verification

- QML tests assert the two workspace viewports bind to distinct model objects.
- Source viewport model tests verify it receives source motion without retarget
  layers or retarget mode state.
- Retarget viewport model tests verify it receives scaled/robot layers,
  correspondences, and selected-frame updates.
- Camera state tests verify reset and navigation state are isolated between
  workspace viewports.
- Integration tests seek frames while Retarget is active and verify the
  retarget model tracks the shared timeline without continuous playback.
- Existing source playback, retarget fit, mapping/config editing, and viewport
  rendering tests remain green.
