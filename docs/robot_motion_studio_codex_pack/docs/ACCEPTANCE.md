# Acceptance Criteria

## v0.1.0 Release Gate

以下全部满足后才标记 `v0.1.0`。

## A. 启动

```bash
python -m robot_motion_studio
```

能够打开原生桌面窗口。

不启动浏览器，不启动 HTTP 服务。

## B. Dataset

用户可以选择 SOMA BVH dataset root。

程序能够：

- 递归发现 `.bvh`
- 展示目录层级
- 展示 motion 列表
- 搜索 motion
- Reload
- Previous / Next
- 显示当前位置 `N / Total`

## C. BVH

至少验证多个 SOMA BVH：

- hierarchy 正确
- frame count 正确
- fps 正确
- root translation 正确
- skeleton FK 正确
- 播放时无明显骨架散架或轴向错误

## D. Viewport

可看到：

- skeleton joints
- skeleton bones
- grid
- world axis

支持：

- orbit
- pan
- zoom
- reset
- follow root

## E. Player

以下全部可用：

```text
Play
Pause
Reverse
Previous frame
Next frame
-5s
+5s
Seek by time
Seek by frame
Playback speed
Home
End
J/K/L
```

## F. Time Input

以下输入至少应正确：

```text
12.5
00:12.5
00:12.500
```

非法输入不能导致崩溃。

## G. Frame Input

输入：

```text
0
1
100
last_frame
```

均正确跳转。

超过范围时 clamp 或给出明确验证反馈。

## H. Speed

至少：

```text
0.1x
0.25x
0.5x
1x
1.5x
2x
4x
```

播放中切换不需要重新播放或加载。

## I. Timeline

支持：

- playhead
- click seek
- drag seek
- zoom
- pan
- whole clip

Timeline playhead 与骨架帧同步。

## J. Synchronization

对于任意随机 seek：

```text
current_frame
timeline playhead
displayed time
viewport skeleton
```

必须对应同一个逻辑 frame。

## K. Playback Timing

连续播放过程中不能采用简单的：

```python
frame += 1
```

来决定真实播放速度。

必须由 elapsed monotonic time 推导位置。

普通动作连续播放至少数分钟后不得出现明显累计漂移。

## L. Loading

切换 Motion 时：

- 不需要重启应用
- 清理旧状态
- 新 duration / fps / total frame 正确刷新
- playback 自动停在合理位置（默认 frame 0）

## M. Tests

`pytest` 至少覆盖：

- BVH parse
- dataset scan
- time parse
- frame/time conversion
- playback boundaries
- playback seek

## N. Scope Control

如果实现中已经出现以下功能，应移除或隔离，不纳入 v0.1.0 主线：

- editing
- retarget
- robot
- Newton
- SOMA config
- live fit

保持 v0.1.0 单一目标。
