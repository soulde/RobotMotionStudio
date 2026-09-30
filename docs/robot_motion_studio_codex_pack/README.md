# Robot Motion Studio

原生桌面机器人动作数据集播放器 / 编辑器 / 重定向工作站。

## 项目目标

本项目面向机器人动作数据集处理，前期以 **SOMA 数据集 / BVH** 为唯一输入目标，按三个版本递进：

- **v0.1.0**：SOMA BVH 数据集播放与管理，完成全部播放器功能。
- **v0.1.1**：加入剪辑能力：区间选择、Trim、Delete、Split、Undo/Redo、保存。
- **v0.1.2**：接入用户 fork 的 `soma-retargeter` 作为 Python 包；使用 Newton 后端，显示 Robot 与 Scaled Skeleton；右侧配置面板支持实时参数修改与单帧 Fit。

## 技术约束

- 原生桌面应用，不依赖浏览器。
- 不使用 Electron / React / Three.js / Flask / FastAPI / HTTP / WebSocket。
- GUI：Qt 6 + PySide6 + QML / Qt Quick。
- 计算核心：Python。
- v0.1.2：SOMA Retargeter + Newton + Warp。
- 播放器使用单一 Master Clock。
- GUI 线程不能阻塞在文件解析、IK、批量计算上。
- 数据层、播放器、GUI、Retarget 后端必须解耦。

## 第一阶段开发原则

Codex 首先完成 **v0.1.0**。不要提前实现 v0.1.1 / v0.1.2 的功能，只保留清晰接口。

最重要的目标：

1. 正确扫描 SOMA BVH 数据集。
2. 正确解析 BVH。
3. 正确显示骨架。
4. 完整实现播放器和时间轴。
5. 播放、时间轴、骨架、时间显示、帧号严格同步。
6. 后续可以无痛扩展剪辑与 Retarget。

详见：

- `docs/ROADMAP.md`
- `docs/ARCHITECTURE.md`
- `docs/CODEX_TASK.md`
- `docs/ACCEPTANCE.md`

## 建议启动方式

```bash
python -m robot_motion_studio
```

## 当前状态

这是工程任务包和初始骨架，不是已完成实现。
