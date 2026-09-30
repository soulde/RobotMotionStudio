# Architecture

## 1. 总体架构

本项目是原生桌面应用，不采用 Web 前后端。

逻辑分层：

```text
┌──────────────────────────────┐
│        Qt/QML GUI            │
│ Dataset / Timeline / Player  │
│ Viewport / Inspector         │
└──────────────┬───────────────┘
               │ Qt Signal/Slot
┌──────────────▼───────────────┐
│       Application Layer      │
│ Controller / State / Command │
└──────────────┬───────────────┘
               │
┌──────────────▼───────────────┐
│          Core Layer          │
│ Playback / Motion / Dataset  │
└──────────────┬───────────────┘
               │
    ┌──────────┴──────────┐
    │                     │
┌───▼────┐          ┌────▼────────┐
│ BVH IO │          │ Retarget    │
│ v0.1.0 │          │ v0.1.2     │
└────────┘          │ SOMA/Newton │
                    └─────────────┘
```

## 2. GUI

推荐：

```text
Qt 6
PySide6
QML / Qt Quick
```

QML 负责：

- 布局
- 显示
- 鼠标交互
- 键盘快捷键
- 时间轴绘制
- Inspector 控件

Python 负责：

- 数据
- 播放逻辑
- 文件 IO
- Motion 状态
- Dataset 管理
- Retarget
- Worker
- Cache

禁止将核心业务逻辑放入 QML JavaScript。

## 3. 核心状态

建议统一：

```python
class EditorState:
    dataset
    active_motion
    playback
    selection
    edit_stack
    retarget_config
    robot_motion
```

## 4. PlaybackClock

播放器状态必须是单一真值。

```python
class PlaybackClock:
    current_time: float
    current_frame: int
    fps: float
    duration: float
    speed: float
    direction: int
    playing: bool
```

帧号建议由时间推导：

```python
frame = round(current_time * fps)
```

并做范围 clamp。

播放时应使用高精度 monotonic timer。

不要使用：

```python
frame += 1
```

作为唯一时基。

## 5. Dataset Layer

接口建议：

```python
class MotionDatasetAdapter:
    def scan(self, root): ...
    def load_motion(self, motion_id): ...
    def metadata(self, motion_id): ...
```

v0.1.0 只实现：

```python
SomaBVHDatasetAdapter
```

后续才能增加 NPZ / SMPL-X 等。

## 6. Motion Model

建议：

```python
@dataclass
class SkeletonDefinition:
    joint_names: list[str]
    parents: np.ndarray
    rest_offsets: np.ndarray

@dataclass
class SkeletonMotion:
    fps: float
    local_positions: np.ndarray
    local_rotations: np.ndarray
    global_positions: np.ndarray
    global_rotations: np.ndarray
```

## 7. Viewport

第一版只需要 Skeleton Renderer。

建议不要一开始追求复杂 Mesh Renderer。

接口：

```python
class ViewportController:
    def set_motion(self, motion): ...
    def set_frame(self, frame): ...
    def reset_camera(self): ...
    def set_follow_root(self, enabled): ...
```

Viewport 必须由 PlaybackClock 驱动。

## 8. Timeline

建议逻辑上拆分：

```text
Timeline
├── TimeRuler
├── MotionTrack
├── Playhead
└── Scroll/Zoom Model
```

v0.1.1 再加入：

```text
├── SelectionOverlay
├── InPoint
├── OutPoint
└── Edit Handles
```

## 9. Command Pattern

从 v0.1.1 开始所有数据编辑使用 Command：

```python
class EditorCommand:
    def execute(self): ...
    def undo(self): ...
```

例如：

```text
TrimCommand
DeleteRangeCommand
SplitCommand
```

## 10. Retarget Worker

v0.1.2 后 Newton / Warp 不应在 GUI 主线程执行。

推荐：

```text
GUI Process
   │
   │ multiprocessing IPC
   ▼
Retarget Worker Process
   │
   ▼
soma-retargeter
   │
   ▼
Newton / Warp
```

大块数组后续可使用：

```python
multiprocessing.shared_memory
```

小命令可用：

```python
multiprocessing.Queue
```

## 11. Revision 防止旧结果覆盖

Retarget 配置每次变化：

```python
config_revision += 1
```

Worker 返回结果必须携带 revision。

如果：

```text
result.revision != current_revision
```

直接丢弃。

## 12. 依赖方向

必须保持：

```text
GUI
 ↓
Application
 ↓
Core
 ↓
Dataset / Retarget
```

禁止：

```text
Core import GUI
Dataset import GUI
Retarget import QML
```

## 13. 推荐目录

```text
src/robot_motion_studio/
├── app/
│   ├── controller.py
│   └── state.py
├── gui/
│   └── qml/
├── core/
│   ├── motion.py
│   └── playback.py
├── dataset/
│   ├── manager.py
│   └── adapters/
│       └── soma_bvh.py
├── viewport/
│   ├── controller.py
│   └── renderer.py
└── retarget/
    ├── interface.py
    ├── worker.py
    └── soma_engine.py
```
