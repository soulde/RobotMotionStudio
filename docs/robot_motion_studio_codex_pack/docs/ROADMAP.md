# Roadmap

## v0.1.0 — Dataset Playback & Management

### 版本目标

实现一个真正可用的：

> SOMA BVH Dataset Browser + Motion Player

本版本不修改数据，不实现 Retarget。

### Dataset Manager

支持选择数据集根目录，例如：

```text
dataset/
├── walk/
│   ├── motion_001.bvh
│   ├── motion_002.bvh
│   └── ...
├── run/
└── jump/
```

扫描所有 `.bvh`，构建索引。

每个 Motion 至少记录：

```python
MotionInfo:
    path
    name
    relative_path
    frame_count
    fps
    duration
```

Dataset Browser 需要支持：

- 树形目录浏览
- 搜索
- Previous Motion
- Next Motion
- Reload Dataset
- 当前序号，例如 `218 / 12642`

### BVH Loader

第一版只面向 SOMA skeleton。

内部标准结构建议：

```python
BVHMotion:
    fps: float
    frame_count: int
    joint_names: list[str]
    parent_indices: ndarray[J]
    local_positions: ndarray[T, J, 3]
    local_rotations: ndarray[T, J, 4]
    global_positions: ndarray[T, J, 3]
    global_rotations: ndarray[T, J, 4]
```

播放过程中禁止重复解析 BVH。

### 3D Viewport

v0.1.0 只显示 Source Skeleton。

需要：

- joint points
- bones
- ground grid
- world axis
- Orbit
- Pan
- Zoom
- Reset View
- Follow Root

可视开关建议：

- Ground
- Skeleton
- Joint Names
- World Axis

### Master Playback Clock

整个应用只能有一个播放状态源：

```python
PlaybackState:
    current_time: float
    current_frame: int
    duration: float
    total_frames: int
    fps: float
    speed: float
    playing: bool
    direction: int
```

所有模块监听该状态：

- Viewport
- Timeline
- 当前时间
- 当前帧
- 总时间
- 总帧数

禁止 Viewer、Timeline 分别维护自己的时间。

### Player Controls

必须一次性完成：

- `-5s`
- Previous Frame
- Play / Pause
- Next Frame
- `+5s`
- `current time / total time`
- `current frame / total frames`
- 倍速

时间输入支持：

```text
12.5
00:12.5
00:12.500
```

Frame 输入支持直接输入帧号后跳转。

### Playback Speed

至少支持：

```text
0.1x
0.25x
0.5x
1.0x
1.5x
2.0x
4.0x
```

播放过程中可即时切换。

### Keyboard

```text
Space       Play / Pause
Left        Previous frame
Right       Next frame
Shift+Left  -5s
Shift+Right +5s
J           Reverse playback
K           Pause
L           Forward playback
Home        Clip start
End         Clip end
```

J/L 连续按可按实现难度支持 1x -> 2x -> 4x。

### Timeline v1

v0.1.0 只实现播放器时间轴，不实现剪辑。

必须支持：

- Time ruler
- Playhead
- Click-to-seek
- Drag playhead
- Horizontal pan
- Zoom
- Home / End

Zoom 最终应能覆盖：

- Whole Clip
- 10 s
- 5 s
- 1 s
- frame-level

### 播放要求

播放依据 monotonic clock / elapsed time，而不是简单的 GUI tick + 1 frame。

必须避免：

- 累计时间漂移
- Skeleton 与 Timeline 不同步
- 时间显示与帧号不一致

---

## v0.1.1 — Timeline Editing

### 版本目标

把播放器升级为 Motion Editor。

### 功能

- In Point / Out Point
- 鼠标区间选择
- Trim Left
- Trim Right
- Trim To Selection
- Delete Selected Range
- 默认 Ripple Delete
- Split At Playhead
- Undo / Redo
- Save
- Save As
- Export Clip

快捷键：

```text
I             Set In
O             Set Out
Delete        Delete selection
Ctrl+Z        Undo
Ctrl+Shift+Z  Redo
```

### Non-destructive Editing

编辑过程中不要立即修改原始 BVH。

使用逻辑编辑状态，例如：

```python
EditState:
    trim_start
    trim_end
    deleted_ranges
    split_points
```

真正 Save / Export 时应用编辑。

---

## v0.1.2 — SOMA Retarget Backend & Live Preview

### 版本目标

接入用户 fork 的 `soma-retargeter`，使用 Newton 后端，将应用升级为 Retarget Studio。

### 依赖策略

优先：

```bash
pip install -e /path/to/user/soma-retargeter-fork
```

Robot Motion Studio 中直接：

```python
import soma_retargeter
```

不要复制 SOMA 源码进入本仓库。

### Retarget API

定义抽象接口：

```python
class RetargetEngine:
    def load_robot(self, ...): ...
    def load_config(self, ...): ...
    def set_source_motion(self, ...): ...
    def fit_frame(self, frame: int): ...
    def retarget_range(self, start: int, end: int): ...
    def retarget_motion(self): ...
```

实现：

```python
class SomaRetargetEngine(RetargetEngine):
    ...
```

### Viewer

同步显示：

- Scaled Skeleton
- Robot

支持：

- Source Only
- Scaled Skeleton Only
- Robot Only
- Overlay
- Side-by-side

默认推荐：

```text
Scaled Skeleton + Robot
```

### Retarget Inspector

右侧侧栏展示并可编辑：

- Robot
- Scaler parameters
- Solver parameters
- Joint Limit Weight
- Smooth Weight
- Match Targets
- Position Weight
- Rotation Weight

配置逻辑尽量直接映射用户 fork 中 SOMA config，不要在 GUI 内再造一份不同的数据模型。

### 单帧 Fit

加入按钮：

```text
Fit Current Frame
```

流程：

```text
Current frame
    ↓
Scaled Skeleton Targets
    ↓
Newton IK
    ↓
Robot Pose
    ↓
Viewport Update
```

### Live Fit

可选开关：

```text
Live Fit
```

配置值改变后 debounce 50–100 ms，只 Fit 当前帧。

GUI 不能因 Fit 阻塞。

### Full Clip Retarget

提供：

```text
Retarget Clip
```

完成后可以同步播放 Scaled Skeleton + Robot。

---

## v0.1.3+ Backlog

暂不冻结：

- 自动空白帧检测
- Invalid frame detection
- Foot sliding detection
- Contact Editor
- Curve Editor
- Batch Retarget
- Batch Clean
- SMPL / SMPL-X
- NPZ
- 多机器人对比
- Plugin System
