# Roadmap

## v0.1.0 — Dataset Playback, Management & Timeline Editing

### 版本目标

实现一个真正可用的：

> SOMA BVH Dataset Browser + Motion Player + Non-destructive Motion Editor

本版本包含项目文件与非破坏性时间轴编辑：编辑状态保存在 `.rmsproj` 项目文件中，源 BVH 始终保持不变。此版本不实现 Retarget。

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

### Project-based Timeline Editing (included in v0.1.0)

当前版本在播放器时间轴上直接编辑多个 Clip，并用 Tag 定义 Clip 内的编辑范围。

### 功能

- 打开数据集时自动创建绑定该数据集的 New Project；`.rmsproj` 可记录同一数据集多个动作的编辑状态。
- 多个 Clip 共用一条时间轴与单一播放时钟，播放、帧号、时间和视口保持同步。
- Split 在播放头处分割当前 Clip，只记录源帧范围，不复制或改写 BVH 数据。
- 每个 Clip 的起止边界隐式形成范围；Tag 标记 Clip 内的范围边界，Tag 与范围不会跨 Clip。
- Trim Left、Trim Right、Trim to Selection 和 Delete Range 作用于播放头所在的 Tag Range；快捷键分别为 `Alt+Q`、`Alt+W`、`Alt+E` 和 `Delete`。
- Delete Clip 与 Export Clip 作用于当前选中的 Clip；Clip 选择与播放头所在 Clip 相互独立。
- 支持 Undo / Redo、项目 Save / Save As，以及所选 Clip 导出为独立 BVH。
- 源 BVH 始终只读；项目保存编辑引用与 Tag，不保存或覆盖源动作数据。

时间轴与播放栏提供 Split、Delete Clip、Export Clip、Undo、Redo、Fit Timeline、Fit Clip，以及 Add / Previous / Next Tag 操作。

---

## v0.1.1 — SOMA Retarget Backend & Live Preview

### 已实现

- 可选 `retarget` extra 固定使用用户 fork `soma-retargeter@cv0.1.0`；基础应用仍兼容 Python 3.11，retarget extra 要求 Python 3.12+。
- Newton、Warp 与 fork 仅在 spawned worker 中加载；Qt 主进程通过异步消息提交拟合请求并丢弃过期结果。
- Fit Current Frame 与 Retarget Clip 直接处理源 BVH 帧，保留帧率与时间轴映射，不修改源数据。
- Fit Current Frame 在 worker 中使用 CPU，避免调参占用 GPU；Retarget Clip 保持 Warp 默认设备策略，通常使用可用 GPU。
- 右侧 Inspector 从 fork 的机器人 registry 加载目标和默认配置；首批内置目标为 `unitree_g1`、`unitree_h2`、`booster_t1`、`agibot-a3t3`、`agibot_x2ultra`，插件可扩展。
- 用户目标选择与支持的配置覆盖保存在用户级 Qt 设置中，不写入 `.rmsproj`。
- 视口提供 Source、Scaled Skeleton、Robot、Overlay 和 Side-by-side 显示模式；Live Fit 对配置修改使用 75 ms debounce。
- 缺少可选依赖时显示安装提示并禁用拟合动作；主应用仍可启动和播放。

安装可选后端：

```bash
uv sync --extra dev --extra retarget
```

Fork 的 robot/scaler 默认配置保留在其已安装资产中。当前结果仅用于同步预览；批量导出、结果缓存和额外 retarget 后处理仍属于后续工作。

---

## v0.1.2+ Backlog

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
