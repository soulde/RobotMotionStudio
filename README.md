# Robot Motion Studio

Robot Motion Studio is a native desktop browser and player for SOMA BVH motion datasets. Version 0.1.0 covers dataset browsing and playback; it does not edit or retarget motion data.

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

In the viewport, left-drag orbits, right-drag pans, and the wheel zooms. Follow Root keeps the root joint centered. The timeline seeks on click or drag, pans with Shift+drag or the middle mouse button, zooms with the wheel or the −/+ buttons, and returns to the full clip with Fit.

## Development checks

```bash
uv run pytest
uv run ruff check src tests
uv run ruff format --check src tests
```
