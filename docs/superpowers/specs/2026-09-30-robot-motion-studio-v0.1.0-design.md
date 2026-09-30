# Robot Motion Studio v0.1.0 Design

## Goal

Deliver the v0.1.0 native desktop SOMA BVH dataset browser and motion player described by `docs/robot_motion_studio_codex_pack`.

## Scope and constraints

- Python 3.11+, Qt 6, PySide6, QML / Qt Quick, and NumPy.
- Native desktop application launched with `python -m robot_motion_studio`; no browser, HTTP server, Electron, React, or Three.js.
- SOMA BVH is the only supported motion format in this release.
- Dataset scanning, search, reload, hierarchy browsing, and previous/next selection are included.
- BVH parsing produces typed core motion and skeleton models, including local poses and global forward kinematics.
- A single monotonic `PlaybackClock` owns time, frame, speed, direction, and playing state. Controls, timeline, and viewport derive their displayed frame from it.
- The player includes time/frame entry, speed selection, transport controls, keyboard shortcuts, and a seekable, pannable, zoomable timeline.
- The viewport renders the source skeleton, ground grid, and world axes, with orbit, pan, zoom, reset, and follow-root interaction.
- Editing, retargeting, robot rendering, Newton, and SOMA configuration are outside this release.

## Architecture

The application is split into core models and playback, a SOMA BVH dataset adapter, an application controller exposing Qt signals and slots, and a QML interface. QML owns presentation and pointer/keyboard interaction; Python owns file access, parsing, dataset state, frame/time conversion, and playback. Dataset selection requests motion loading through the controller and never addresses the viewport directly. The viewport and all time displays observe the same controller clock state.

The QML UI remains native Qt Quick. Skeleton drawing will use Qt's native 3D-capable rendering path where practical; if Qt Quick 3D proves unavailable or unsuitable in the installed Qt environment, use an embedded native Qt OpenGL widget with the same controller-facing viewport interface. No browser-based rendering path is allowed.

## Data flow and failure behavior

Selecting a dataset root asks the dataset adapter to recursively index BVH paths and lightweight metadata. Selecting a motion loads and parses it once, resets playback to frame zero, and publishes its skeleton and timing metadata. Parsing and filesystem errors are surfaced in the UI as readable status messages; invalid user-entered time/frame values do not crash the application and leave the prior valid position intact. Playback clamps at clip boundaries, and seek operations publish one consistent frame used by time text, timeline, and skeleton rendering.

## Verification

Automated tests cover model validation, BVH hierarchy/channels/frames/FK, time parsing and conversion, playback seek/speed/reverse/bounds, and recursive dataset scanning. The release gate also includes starting the native app and manually checking a real SOMA BVH for correct axes and synchronization. No real training or external dataset download is part of this work.

## Acceptance mapping

The implementation must address tasks T01–T13 and acceptance sections A–N in `docs/robot_motion_studio_codex_pack/docs/ACCEPTANCE.md`, with the scope exclusions above enforced. The existing task pack remains the detailed source for control labels, shortcuts, time formats, speed presets, and acceptance behavior.
