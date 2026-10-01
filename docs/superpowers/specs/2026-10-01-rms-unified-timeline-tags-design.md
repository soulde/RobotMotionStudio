# RMS Unified Timeline and Clip Tags Design

## Goal

Replace per-segment playback with one native timeline that plays the ordered clip sequence continuously. Keep clip selection and tag-delimited edit ranges distinct, and keep every source BVH immutable.

## Confirmed behavior

- Opening a dataset when no project is open automatically creates a new unsaved **New Project** bound to that dataset. Existing New/Open project workflows remain available.
- Playback uses one logical frame sequence made by concatenating the ordered clips. The playhead, ruler, clip blocks, seeking, and duration all use this same sequence coordinate system. Playback crosses clip boundaries and stops only at the sequence end.
- A **Clip** is a selectable, stable-ID block that references one or more ordered source-frame spans. Split at the playhead divides the clip under the playhead without changing source data.
- A clip owns its own ordered Tag positions, stored as clip-local logical frame boundaries. A clip's start and end are implicit boundaries. Consecutive boundaries define a **Tag Range**; no Tag Range crosses a Clip boundary.
- The selected Clip is independent from the Clip and Tag Range currently under the playhead. Delete Clip and Export Clip operate on the selected Clip. Trim Left, Trim Right, Trim to Selection, and Delete Range operate on the Tag Range containing the playhead.
- Clicking a Clip selects it and seeks to the clicked timeline position. Playback does not silently change the selected Clip as it crosses boundaries.
- Adding a Tag marks the playhead boundary in its current Clip. Previous/Next Tag navigation jumps among explicit tags in timeline order (including tags in other Clips) and is a no-op if no tag exists in that direction. Add Tag and Previous/Next Tag controls appear in the playback row near frame stepping.
- The timeline displays all clips on one track against one ruler. Fit Timeline shows the full sequence; Fit Clip focuses the selected Clip without changing its sequence position.
- Range operations are available by keyboard shortcut and do not occupy toolbar buttons. Keep the existing text-input focus guard so shortcuts do not fire while typing.
- The source BVH files remain read-only. Edits update only project metadata containing references to source frames. Export writes a separate BVH file.

## Range edit semantics

Tag positions are integer boundaries in `[0, clip.frame_count]`. Duplicate tags and tags at implicit clip endpoints are no-ops. The active range is the half-open logical interval `[previous_tag, next_tag)` containing the playhead in the Clip under the playhead; missing neighbors are the implicit start/end boundaries.

- **Trim Left:** remove the Clip under the playhead's logical frames before the active range start; retain that range and everything after it.
- **Trim Right:** remove the Clip under the playhead's logical frames after the active range end; retain everything before it and that range.
- **Trim to Selection:** retain only the active Tag Range in the Clip under the playhead.
- **Delete Range:** remove the active Tag Range from the Clip under the playhead and ripple its later content left. The edited Clip remains addressable if it still contains frames. If the operation would empty a Clip, reject it with guidance to use Delete Clip.
- A successful edit re-bases surviving clip-local tags to the resulting logical frame positions. Tags made redundant by a new implicit Clip edge are removed; tags inside removed content are removed. Delete Range removes its two bounding tags as well, so the retained frames around the splice form one range. An edit that would leave the whole timeline empty is rejected; at least one Clip with source frames remains.
- **Split:** split the Clip under the playhead at its local frame boundary. Tags on either side stay with their corresponding new Clip and are re-based locally; the split boundary becomes an implicit edge in each new Clip. A split at a Clip endpoint is a no-op.
- The original Clip ID stays with the left result; the right result gets a new ID and becomes selected, with the playhead at its first frame.
- **Delete Clip:** remove the explicitly selected Clip and ripple later clips left. Do not allow deleting the final remaining Clip.
- **Export Clip:** export the explicitly selected Clip's referenced source rows in order, preserving the original BVH hierarchy, channels, and frame time.

## Project format and lifecycle

- Update the current project JSON shape directly and set `format_version` to `2`; do not implement a v1 migration path. A v1/development project is reported as an unsupported format rather than partially loaded.
- Persist the selected Clip ID and ordered Clips for each edited motion. Each Clip stores its stable ID, ordered source-frame spans, and sorted unique local Tag boundaries. In/Out selection fields are removed.
- Undo/Redo snapshots include clip order, source spans, tags, and selected Clip. Tag creation and all range/clip edits are undoable. The project stores the resulting state, not undo history.
- Creating/opening a project still binds one dataset root and can store edits for multiple source motions. Untouched motions remain implicit full-source Clips.

## Architecture

- Keep `PlaybackClock` as the only clock. Give it the total logical frame count for the assembled sequence; reuse the parsed source motion arrays and map each logical frame through the ordered Clip/source-span model to one source frame for viewport display.
- Keep pure editing and sequence mapping in the Python core. QML renders and interacts with controller properties/slots; it does not mutate project/edit state.
- Add a pure sequence mapping unit that resolves sequence frame to `(clip_id, clip_local_frame, source_frame)` and provides Clip start/end offsets for rendering and Fit Clip.
- The controller owns the selected Clip separately from the playhead location, creates the auto-project when a dataset is opened without one, and keeps playback, viewport, project state, and timeline range in sync.

## UI details

- Remove the segment/clip dropdown. Click rounded clip blocks directly to select a Clip.
- Place clip blocks, Tag markers/ranges, ruler, selection visualization, and playhead in the same timeline coordinate space. Preserve pan/zoom and direct seek/drag behavior.
- Keep Split, Delete Clip, Export Clip, Undo, Redo, Fit Timeline, and Fit Clip accessible as appropriate. Remove the visible Trim and Delete Range buttons.
- Add Tag and previous/next Tag controls to the playback row. Proposed range shortcuts: `Alt+Q` Trim Left, `Alt+W` Trim Right, `Alt+E` Trim to Selection, `Delete` Delete Range. These remain disabled while text input has focus. The exact shortcut proposal is included for review before implementation.

## Failure behavior and invariants

- Invalid/duplicate/out-of-clip Tag positions are rejected or treated as a no-op without corrupting edit state.
- Sequence seeking and playback clamp to valid frame boundaries. Seeking at a Clip boundary resolves deterministically to the frame visible at that boundary; an interior split remains frame-accurate.
- A stale or missing source motion continues to use the current project's existing warning behavior; no edit may write to its source BVH.
- Unsupported project format, malformed tag positions, or invalid source ranges produce a readable error and do not replace the currently open project.
- Failed save leaves the project dirty. Failed export leaves source and project state unchanged.

## Verification

- Core tests cover Tag ordering and bounds, implicit clip edges, local range selection, trim/delete behavior, split/tag redistribution, and non-empty Clip invariants.
- Sequence tests prove cross-Clip logical-to-source mapping for contiguous and non-contiguous source spans, including boundaries and ripple edits.
- Project tests cover v2 round-trip, tags/selected Clip persistence, unsupported v1 rejection, and malformed state rejection.
- Controller tests cover automatic New Project creation, single-clock playback across clips, playhead-range versus selected-Clip behavior, source-frame/viewport synchronization, undo/redo, Delete Clip, and selected-Clip export.
- Offscreen QML tests cover unified clip/ruler geometry, direct Clip selection, Tag creation/navigation, hidden range controls and shortcut focus guards, Fit Timeline/Fit Clip, and absence of a dropdown.
- Run formatting, lint, the complete offscreen pytest suite, package build, and launch the native desktop application for manual acceptance.

## Acceptance criteria

- A dataset opened without a project immediately has a bound New Project and permits editing shortcuts after a motion loads.
- Multiple Clips share one ruler and playhead; playback and viewport sampling continue correctly across Clip boundaries.
- Tag Ranges stay within their owning Clip. Range operations affect the playhead's range, while Delete/Export affect the explicitly selected Clip.
- All edits remain non-destructive to source BVH files, are undoable, and persist in the new v2 project format.
- The timeline has no Clip dropdown; its Tag, Clip, range, selection, and playhead interactions are usable at the native app's normal window size.
