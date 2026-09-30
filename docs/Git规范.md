# Git 规范

# 适用对象与前置

本规范适用于使用git管理的项目开发

前置：掌握 git 基础操作，了解 Conventional Commits 概念。

**语言约定**：commit message 与 PR 标题一律英文；文档、PR 正文、代码注释用英文。

# Commit 规范

## 格式

```text
<type>(<scope>): <subject>

<body>          # 可选：解释「为什么」，而非「做了什么」
<footer>        # 可选
```

## type 清单

|type|用途|
|---|---|
|`feat`|新功能 / 新模块|
|`fix`|缺陷修复|
|`refactor`|重构（不改行为）|
|`docs`|文档变更|
|`test`|测试与 golden 变更|
|`build`|构建 / 依赖 / 工具链|
|`chore`|杂项（清理、退役、bump 指针）|

## scope 约定

scope 用于标识受影响的模块或组件，应简短、稳定，并与项目自身的模块划分保持一致。

## subject 规则

- 祈使句、小写开头、动词开头（`add`/`fix`/`remove`/`refactor`/`update`/`bump`）

- ≤50 字符，不加句号

## body 与 footer

- **body**：只写「为什么」，subject 一行讲不清时必写。

- **footer**：`BREAKING CHANGE:`（协议破坏性变更必须写，且要提升 version）。

# 分支策略

## 模型（Git Flow）

```text
main        ← 稳定发版分支：从 develop 或 release/hotfix 合入，打 tag
  ↑
develop     ← 开发集成分支：所有 feature 汇入，始终可构建
  ↑
feature/*   ← 从 develop 切出，完成合回 develop（squash）

release/vX.Y.Z  ← 需要发布准备提交时，从 develop 切出，合回 main
hotfix/<topic>  ← 紧急修复：从 main 切出，合回 main + develop
```

## 分支职责

|分支|职责|
|---|---|
|`main`|只含已发布版本，每次合入打 `v*` tag，可随时 checkout 出稳定版|
|`develop`|集成线，feature 合入点|
|`feature/*`|单一职责，合并后删除|
|`release/vX.Y.Z`|可选；用于升版本、更新 CHANGELOG、文档和打包配置等发布准备，不引入新功能|
|`hotfix/*`|生产紧急修复，合回 main（打 patch tag）\+ develop|

## 分支命名

格式：`<type>/<kebab-case 描述>`，描述为英文名词短语（2\-4 词，≤40 字符），不用动词开头。

|✅ 正确|❌ 错误|原因|
|---|---|---|
|`feat/devcontainer`|`feat/add-devcontainer`|冗余的 add|
|`fix/udp-port-clobber`|`fix-bug`|缺 `/` 分隔 type|
|`chore/update-dependency`|`文档规范`|中文 \+ 无 type 前缀|

不创建 `develop`/`release`/`hotfix` 之外的长期分支；`wip/*` 为草稿分支，不提交 PR，用完即删。

## 发布流程

- 无需发布准备提交时，从 `develop` 创建 PR，以 squash merge 合入 `main` 后打 `v*` tag，再通过 PR 将 `main` 以 merge commit 合回 `develop`。
- 需要补充版本号、CHANGELOG、文档或打包配置等非功能性提交时，从 `develop` 切出 `release/vX.Y.Z`，只在该分支提交发布准备改动；验证完成后通过 PR 以 squash merge 合入 `main`，在 `main` 的合并提交上打 `v*` tag，再通过 PR 将 `main` 以 merge commit 合回 `develop`，最后删除 release 分支。
- `hotfix/*` 仍从 `main` 切出，修复后通过 PR 合入 `main`、打 patch tag，并通过 PR 同步回 `develop`。

# PR 规范

## feature 流程

1. 从 `develop` 切出 feature 分支。

2. 开发 \+ 本地验证（构建/测试）。

3. 提 PR 前 `git rebase develop`（冲突用 rebase 解决）。

4. 创建 PR。

5. squash merge 回 develop。

6. 删除 feature 分支。

## 标题

用 commit subject 格式：`<type>(<scope>): <subject>`（英文）。squash merge 后 PR 标题即成为 commit message。

## 正文模板

```text
## 背景
（为什么做这个改动；相关需求 / 协议变更）

## 改动
- 要点 1
- 要点 2

## 验证
- 构建命令 + 测试结果

## 截图（UI 改动时，可选）
```

# 分支保护规则

|设置|`main`|`develop`|`feature/release/hotfix`|
|---|---|---|---|
|Require PR|✅|✅|❌|
|Required approvals|0|0|—|
|禁止 force push|✅|✅|❌|
|禁止删除分支|✅|✅|❌|
|Linear history|✅|❌|—|

# Force push 红线

**main 与 develop 一律禁止 force push**。已 push 到远程的历史不允许重写；如需撤销，用 `git revert`。

唯一豁免：未 push 的本地 commit、未合并的 feature 分支可自由 force push。

# 直接 push 的例外

main 与 develop 均设 Require PR，禁止一切直接 push（含原子 commit）。如需例外，必须由项目维护者明确授权并记录原因。
