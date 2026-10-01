# Robot Motion Studio

Robot Motion Studio is a native desktop browser, player, and non-destructive timeline editor for SOMA BVH motion datasets. The package version remains 0.1.0; project edits are saved separately from the source BVH files. Retargeting is not supported.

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
| Home / End | First or last frame |

The player also provides frame stepping, reverse playback, time and zero-based frame entry, and speeds from 0.1× to 4×. Time entry accepts seconds (`12.5`) or minutes and seconds (`00:12.500`). Invalid input leaves the current position unchanged.

In the viewport, left-drag orbits, right-drag pans, and the wheel zooms. Follow Root keeps the root joint centered. The timeline seeks on click or drag, pans with Shift+drag or the middle mouse button, zooms with the wheel or the −/+ buttons, and returns to the full active segment with Fit Segment.

## Projects and timeline editing

Choose **New** in the custom title bar and select a dataset folder to create a project. Each `.rmsproj` project refers to one dataset root and can store edits for multiple motions in that dataset. Use **Open**, **Save**, and **Save As** in the title bar to manage project files. If the dataset has moved, Open asks you to locate its new folder. New, Open, and closing the app offer Save / Discard / Cancel when the project has unsaved changes.

Editing is non-destructive: the project stores frame ranges into the original BVH files, and does not modify those files. Select a motion, mark an In and Out point with the timeline handles or the I/O keys, then use Trim Left, Trim Right, Trim to Selection, or Delete Range. Delete Range ripple-removes the selected frames from the active segment. Split divides the active segment at the playhead while retaining all frames; the clip lane displays the resulting rounded clip blocks separately. Click a block (or use the segment selector) to make it active. Delete Clip removes the selected block (at least one segment is kept), and Export Clip writes that active block. Selecting a segment starts its local playback at frame 0; use Fit Segment to frame its full duration. Undo and Redo cover edits in the current session; this history is not persisted when the project closes.

Use **Export Clip** to write the active segment to a separate BVH file. Export preserves the source hierarchy, channel layout, frame time, and selected raw motion rows. The source motion remains unchanged, and exporting over the source file is rejected.

Editing shortcuts are disabled while a text field has focus:

| Key | Action |
| --- | --- |
| I / O | Set In / Out at the playhead |
| Delete | Remove the selected frame range |
| Ctrl+Z / Ctrl+Shift+Z | Undo / Redo |

## Development checks

```bash
uv run pytest
uv run ruff check src tests
uv run ruff format --check src tests
```
