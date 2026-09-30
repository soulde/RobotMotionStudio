# Codex Task

## 当前唯一目标

请从空骨架开始实现 **Robot Motion Studio v0.1.0**。

不要提前实现 v0.1.1 / v0.1.2，只需要保证架构可扩展。

## 必须阅读

开始编码前阅读：

1. `README.md`
2. `docs/ROADMAP.md`
3. `docs/ARCHITECTURE.md`
4. `docs/ACCEPTANCE.md`

## 技术栈

固定：

```text
Python 3.11+
Qt 6
PySide6
QML / Qt Quick
NumPy
```

允许根据实际需要加入轻量 BVH parser / math 依赖，但避免大型 GUI 框架叠加。

禁止：

```text
Electron
Browser
React
Three.js
Flask
FastAPI
WebSocket
HTTP local server
```

## v0.1.0 Task Breakdown

### T01 — Project Bootstrap

- 配置 `pyproject.toml`
- 包名 `robot_motion_studio`
- `python -m robot_motion_studio` 可启动
- 创建 Qt Application
- 加载 Main.qml
- 创建基础窗口布局

### T02 — Core Data Models

实现：

```python
MotionInfo
SkeletonDefinition
SkeletonMotion
PlaybackState
```

带类型注解与基本校验。

### T03 — SOMA BVH Parser

完成：

- hierarchy parse
- channels parse
- motion frame parse
- frame time
- FPS
- local pose
- global FK

要求测试：

- frame count
- fps
- joint count
- root translation
- FK shape

如果使用第三方 parser，需要封装到 adapter 内，不让第三方类型泄漏到 core。

### T04 — Dataset Scanner

输入一个 dataset root：

- 递归扫描 `.bvh`
- 建立 MotionInfo
- 保留相对目录
- 支持 refresh
- 支持 name/path 搜索

### T05 — Dataset Browser

QML 左侧面板：

- 目录树或分组列表
- Motion 列表
- 搜索
- Previous
- Next
- `index / total`
- 双击/单击加载

### T06 — PlaybackClock

实现：

- play
- pause
- seek_time
- seek_frame
- step_frame
- jump_seconds
- set_speed
- reverse

要求：

- monotonic clock
- no cumulative drift
- frame clamp
- signal 更新 GUI

### T07 — Skeleton Viewport

显示：

- joints
- bones
- ground grid
- world axis

交互：

- orbit
- pan
- zoom
- reset camera
- follow root

如果 QML 3D 集成实现成本过高，可以采用 Qt OpenGL / QQuickFramebufferObject / QOpenGLWidget 与 Qt Quick 混合方案，但必须保持原生桌面。

### T08 — Player Controls

实现：

- -5 s
- previous frame
- play/pause
- next frame
- +5 s
- editable current time
- total time
- editable current frame
- total frames
- speed dropdown

时间输入：

```text
12.5
00:12.5
00:12.500
```

### T09 — Keyboard Shortcuts

至少：

```text
Space
Left
Right
Shift+Left
Shift+Right
J
K
L
Home
End
```

### T10 — Timeline

实现：

- ruler
- playhead
- click seek
- drag seek
- pan
- zoom
- current viewport range
- whole-clip fit

Timeline 必须使用 PlaybackClock。

### T11 — Synchronization

验证同一个 frame：

- skeleton
- playhead
- current time
- current frame

全部一致。

### T12 — Tests

至少覆盖：

- BVH parsing
- time parsing
- frame/time conversion
- playback seek
- speed
- boundary clamp
- dataset scan

### T13 — Documentation

补充：

```text
README:
- install
- run
- keyboard
- dataset format
```

## Codex 实施要求

- 每完成一个 Task 保持项目可启动。
- 不要一次性生成大量不可运行代码。
- 优先形成最小闭环。
- 所有公共 Python API 使用类型注解。
- 核心逻辑不要写在 QML JavaScript。
- QML 不直接读写 BVH 文件。
- Dataset Browser 不直接控制 Viewer。
- 所有播放状态通过 Controller / PlaybackClock 统一管理。
- 若某技术细节需要调整，优先保持架构约束与验收标准，而不是机械遵循建议实现。

## 当前明确不做

v0.1.0 不做：

- Trim
- Delete
- Split
- Undo
- Save edited BVH
- Robot model
- Newton
- SOMA Retarget
- Scaled Skeleton
- Config Inspector
- Live Fit
- Curve Editor
- Auto invalid detection
- Batch processing

仅保留接口扩展点。
