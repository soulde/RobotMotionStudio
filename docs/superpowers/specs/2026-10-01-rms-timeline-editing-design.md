# Robot Motion Studio v0.1.1 Timeline Editing Design

## Goal

Extend the v0.1.0 SOMA BVH dataset player into a non-destructive timeline editor. Users can edit multiple motions from one dataset, save the edit state in an RMS project, reopen it later, and export selected clips as ordinary BVH files without changing source data.

## Scope and constraints

- Keep the application native desktop with Python 3.11+, Qt 6, PySide6, QML / Qt Quick, and NumPy.
- One `.rmsproj` project references one dataset root and can hold edit states for multiple BVH motions in that dataset.
- A project stores references and edit state, not copies of source BVH data or parsed pose arrays.
- Source BVH files are immutable from RMS. Save and Save As write project files; Export Clip writes a new BVH file.
- No Workspace/WS container is introduced.
- Undo/Redo is available for edits during the current application session. The project stores the resulting edit state, not the undo history.
- Keep the v0.1.0 playback clock as the only time source. The active editable segment is presented to the existing player, viewport, and timeline through the controller.
- Do not implement retargeting, robot rendering, cross-motion compositing, multitrack editing, batch export, or persistent undo history.

## User workflow

1. New Project asks the user to choose a dataset root and creates an unsaved project bound to that dataset.
2. Open Project loads a `.rmsproj`, restores its dataset and per-motion edit states, scans the dataset, and restores the last active motion/segment when they still exist.
3. Save writes the current project; when it has no project path yet, Save behaves as Save As. Save As writes the same project state to a user-selected `.rmsproj` path.
4. The dataset browser remains the source-motion browser. Each source motion may own multiple editable clip segments. Selecting a segment previews it through the existing playback and viewport.
5. Export Clip writes the currently selected segment to a user-selected `.bvh` path. Export does not mutate the project or source motion.
6. New, Open, and window Close prompt to Save, Discard, or Cancel if the project has unsaved changes. Cancel leaves the current project and window unchanged.

## Project document

The `.rmsproj` format is versioned JSON. Its logical contents are:

- `format_version`: integer schema version.
- `dataset_root`: canonical absolute path to the referenced dataset root.
- `active_motion`: dataset-relative POSIX path of the last active source motion, or null.
- `active_segment`: identifier of the last active segment, or null.
- `motions`: sparse map keyed by dataset-relative POSIX BVH path. Each edited entry records source timing metadata, its ordered segments, and the active segment/selection when useful for resuming work.
- Each segment has a stable project-local identifier, optional display name, and an ordered list of source-frame ranges.
- Each source-frame range is zero-based and half-open: `[start_frame, end_frame)`. It must satisfy `0 <= start_frame < end_frame <= source_frame_count`.

An unedited motion is implicit: it has one segment containing `[0, source_frame_count)`. Only motions with saved edits need entries in the project, keeping project files small for large datasets. Segment ranges preserve the exact order of source frames and may be non-contiguous after ripple deletion. Splitting divides the active segment's current sequence into two segments without duplicating or removing frames. Editing operations apply to the selected segment only.

Opening a project validates the schema, resolves the dataset root, scans the dataset, and applies edit state only to matching relative paths whose source timing metadata remains compatible. If the dataset root is missing, the user is prompted to locate it; invalid projects or missing/mismatched source motions are reported without replacing the currently open project. Project writes use an atomic replacement so an interrupted save does not leave a partial project file.

## Editing model and behavior

Edit state is represented as ordered source-frame ranges grouped into independently addressable segments. Editing commands operate on the selected segment's logical sequence and translate logical selection boundaries back to source-frame ranges.

- In Point and Out Point define a half-open selected range `[in_frame, out_frame)`. The start is inclusive and the end is exclusive. Both boundaries clamp to valid sample boundaries, and an empty or reversed range cannot be committed as an edit.
- The timeline shows a shaded selection range with draggable In/Out handles. Drag boundaries snap to frame boundaries; `I` and `O` set the corresponding boundary at the playhead.
- Trim Left removes frames before the In Point from the selected segment.
- Trim Right removes frames after the Out Point from the selected segment.
- Trim To Selection retains only the selected range in the selected segment.
- Delete Selected Range removes the selected range and ripples later frames in that segment to close the gap. Adjacent retained source ranges are coalesced when they are contiguous in source order.
- Split At Playhead divides the selected segment at the current frame boundary into two selectable segments. Splitting at either endpoint is rejected as a no-op.
- Previous/Next Frame and playback in the viewport operate within the selected segment. Segment boundaries clamp and stop playback like clip boundaries.
- `I` sets the In Point; `O` sets the Out Point; Delete removes the selected range; Ctrl+Z undoes; Ctrl+Shift+Z redoes. Editing shortcuts are disabled while a text input has focus.
- Undo/Redo commands restore the affected motion's prior edit state and active segment selection. A new edit after Undo clears the Redo stack. Loading another project starts with empty undo/redo stacks.
- Any edit marks the project dirty. Saving clears the dirty state only after a successful atomic write.

The timeline header exposes the current motion's selectable segments with stable generated names (for example, `Clip 1`, `Clip 2`). Editing toolbar actions are enabled only when the required selection or selected segment exists.

## Export behavior

Export Clip exports the currently selected segment. The exporter reads the referenced source BVH and emits its original hierarchy and the original raw channel-value rows selected by the segment's ordered source-frame ranges. It updates the `Frames` count and preserves the source `Frame Time` and declared channel order. This avoids converting through quaternions and introducing Euler-angle round-trip error. Export rejects missing or invalid source files and never overwrites a source BVH path.

## UI and window chrome

The current top strip becomes a consistent RMS project title bar containing:

- RMS branding, project filename, and a dirty-state indicator.
- New, Open, Save, and Save As actions.
- Custom minimize, maximize/restore, and close buttons on the right.

The QML `ApplicationWindow` uses a frameless native window so the operating-system title bar and its minimize/maximize/close buttons are hidden. The custom title bar provides a drag region, double-click maximize/restore, and system-backed edge resizing and moving. Window controls use Qt window APIs and remain consistent with the existing dark UI. The close action follows the unsaved-project prompt; standard OS close shortcuts continue to work.

## Architecture

- Add a project document/model layer responsible for schema validation, dataset/motion references, serialization, atomic save, and dirty state.
- Add a timeline editing model responsible for segment/range invariants and mapping logical timeline positions to source frames.
- Add typed edit commands for trim, ripple delete, and split. A session command stack owns undo/redo and emits state changes; QML never edits project data directly.
- Extend the application controller with project lifecycle, selected segment, edit operations, and export slots. It remains the bridge from project/edit state to `PlaybackClock`, viewport, and timeline.
- Keep file parsing and writing in the SOMA BVH adapter. QML owns presentation, menu/window interaction, range handles, and segment selection only.
- Keep the dataset root singular per project and use relative paths for motion keys so a project can be relinked if the dataset root moves.

## Failure behavior

- Invalid project schema/version, unwritable project path, and malformed source BVH produce readable status/dialog feedback and do not crash the app.
- Failed Open leaves the previously open project and its dirty state intact.
- Save failure keeps the project dirty and does not discard in-memory edits.
- A missing dataset root prompts for relinking; a missing or timing-incompatible motion is skipped with a visible warning while other motions remain usable.
- Export to a source BVH path is rejected. Failed export leaves the project and source unchanged.
- Window close with dirty state is blocked until the user chooses Save or Discard; Cancel keeps the window open.
- Platform window move/resize is delegated to Qt's system-backed APIs; if a window manager rejects an operation, the app remains usable through ordinary window controls.

## Verification

Automated tests cover range/segment invariants, edit operations and their inverse behavior, logical-to-source-frame mapping, project round-trip and version/path validation, dirty state and failed save/open behavior, raw-row BVH export and source immutability, controller synchronization with the active segment, and QML project/window controls. Existing v0.1.0 tests remain green.

Manual acceptance checks include creating/opening/saving a project, switching among multiple motions while retaining each edit state, selecting and previewing split segments, export followed by reparsing the generated BVH, unsaved prompts, and custom window move/resize/minimize/maximize/close on the target desktop session.

## Acceptance criteria

- A project can be created for one dataset and reopened with edit state restored for multiple motions.
- New/Open/Save/Save As are available from the custom title bar and handle dirty state without data loss.
- The OS title bar's minimize/maximize/close buttons are hidden and matching app buttons work; window drag, maximize/restore, and resize remain usable.
- In/Out selection, Trim Left, Trim Right, Trim To Selection, ripple Delete, and Split At Playhead use frame-accurate half-open ranges.
- Split segments are independently selectable, previewable, editable, undoable/redone during the session, and exportable.
- Editing never changes source BVH files. Exported BVH contains exactly the selected segment's source rows in order and reparses to the expected frame count and timing.
- Project references are dataset-relative per motion; unavailable roots can be relinked and stale/missing motions are reported without crashing.
- All automated checks pass, and the native UI is manually checked in the target desktop session.
