# Robot Motion Studio

Robot Motion Studio is a native desktop browser, player, and non-destructive timeline editor for SOMA BVH motion datasets. Project edits are saved separately from the source BVH files. Optional SOMA-to-robot retargeting is available through the `retarget` extra.

## Install and run

Python 3.11 or newer and [uv](https://docs.astral.sh/uv/) are required. From the repository root:

```bash
uv sync --extra dev
uv run python -m robot_motion_studio
```

`uv sync` creates the project-local `.venv`, installs the package in editable mode, and installs the test and lint tools. On Linux without a desktop session, `QT_QPA_PLATFORM=offscreen` can be used to check startup without opening a visible window.

## Dataset format

Choose a folder containing SOMA BVH files. The browser searches recursively and groups files by their relative directory. File extensions are case-insensitive. A valid motion needs a BVH `HIERARCHY`, `MOTION`, `Frames`, and positive `Frame Time` entry followed by one row of channel values per frame.

The parser follows the channel order declared for each joint and computes global forward kinematics. BVH End Sites are retained as synthetic leaf points so the final bone segment is visible. Dataset scanning reads timing metadata from file headers; a motion's pose arrays are parsed when that motion is selected.

## Player controls

| Key | Action |
| --- | --- |
| Space | Play or pause |
| Left / Right | Previous or next frame |
| Shift+Left / Shift+Right | Jump −5 or +5 seconds |
| J / K / L | Reverse, pause, or play forward |
| Home / End | First or last frame in the full sequence |
| Alt+Q / Alt+W | Trim Left / Trim Right at the playhead's Tag Range |
| Alt+E | Keep only the playhead's Tag Range in its Clip |
| Delete | Delete the playhead's Tag Range |
| Ctrl+Z / Ctrl+Shift+Z | Undo / Redo |

The player also provides frame stepping, reverse playback, time and zero-based frame entry, and speeds from 0.1× to 4×. Time entry accepts seconds (`12.5`) or minutes and seconds (`00:12.500`). Invalid input leaves the current position unchanged.

In the viewport, left-drag orbits, right-drag pans, and the wheel zooms. Follow Root keeps the root joint centered. The timeline seeks on click or drag, pans with Shift+drag or the middle mouse button, and zooms with the wheel or the −/+ buttons. **Fit Timeline** shows the whole sequence; **Fit Clip** frames the selected Clip without changing its position in that sequence.

## SOMA retargeting (optional)

The base application runs on Python 3.11+. The Newton-backed retarget extra requires Python 3.12 or newer and is installed separately:

```bash
uv sync --extra dev --extra retarget
```

Open **Retarget** beside the viewport to discover configured SOMA robot targets from the pinned `soma-retargeter` fork (`cv0.1.0`). The fork's built-in targets include `unitree_g1`, `unitree_h2`, `booster_t1`, `agibot-a3t3`, and `agibot_x2ultra`; installed target plugins may add more. Use **Import Robot Subpackage** to add a local Python package that declares a `soma_retargeter.targets` entry point (the same contract used by `soma-chocolate`). Its absolute source path is stored with the current project and reloaded when that project opens. RMS does not copy or install the package, so the folder and its dependencies must remain available. Default solver and scaler configs are read from the selected target's assets. RMS stores supported user overrides and target selection in user-local Qt settings, not in `.rmsproj` files.

Use **Fit Current Frame** for a one-pose preview or **Retarget Clip** for the selected timeline Clip. Single-frame fits use the CPU so parameter tuning does not occupy the GPU; Clip retargeting uses Warp's default device (the available GPU by default). Live Fit reruns the current pose after config changes with a 75 ms debounce. The viewport can show `source`, `scaled`, `robot`, `overlay`, or `side_by_side` layers. Retargeting runs in a separate spawned process so Newton work does not block the UI. Source BVH data remains read-only; retargeting does not rewrite or export over source files.

## Projects and timeline editing

Choosing a dataset automatically creates a dirty **New Project** bound to that folder. You can also use **New** in the custom title bar to start another project. Each `.rmsproj` project refers to one dataset root, can store edits for multiple motions, and records imported robot-subpackage paths for automatic rediscovery. Use **Open**, **Save**, and **Save As** in the title bar to manage project files. If the dataset has moved, Open asks you to locate its new folder. New, Open, and closing the app offer Save / Discard / Cancel when the project has unsaved changes. Project files use format version 3; earlier development formats are reported as unsupported and are not migrated.

Editing is non-destructive: the project stores ordered references to source-frame spans and clip-local Tags; it never rewrites or copies source BVH pose data. All Clips play as one continuous sequence, and the ruler, playhead, frame counter, and Clip blocks share the same global frame coordinate. The Clip selected for Delete/Export is independent of the Clip currently under the playhead.

Each Clip has implicit start/end boundaries. Adding a Tag at an interior playhead boundary divides that Clip into half-open Tag Ranges; Tags and Ranges never cross Clip boundaries. Use the playback-row **+ Tag**, **Previous Tag**, and **Next Tag** controls to create or navigate Tags. Range actions operate on the Tag Range containing the playhead: Trim Left keeps that range and later frames, Trim Right keeps earlier frames and that range, Trim to Selection keeps only that range, and Delete removes it and ripples later frames left. If a range edit would empty its Clip, use Delete Clip instead.

**Split** divides the Clip under the playhead at that frame boundary. The left result keeps the original Clip ID; the right result gets a new ID and becomes selected. Click a Clip block to select it and seek into it. **Delete Clip** and **Export Clip** act on the selected block, not necessarily the Clip under the playhead. At least one Clip must remain. Undo and Redo cover edits in the current session; this history is not persisted when the project closes.

Use **Export Clip** to write the selected Clip to a separate BVH file. Export preserves the source hierarchy, channel layout, frame time, and referenced raw motion rows. The source motion remains unchanged, and exporting over the source file is rejected.

Editing shortcuts are disabled while a text field has focus:

| Key | Action |
| --- | --- |
| Alt+Q | Trim Left at the playhead's Tag Range |
| Alt+W | Trim Right at the playhead's Tag Range |
| Alt+E | Trim to Selection at the playhead's Tag Range |
| Delete | Delete the playhead's Tag Range |
| Ctrl+Z / Ctrl+Shift+Z | Undo / Redo |

## Development checks

```bash
uv run pytest
uv run ruff check src tests
uv run ruff format --check src tests
```
