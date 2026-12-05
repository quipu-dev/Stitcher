# ADR-013：删除 legacy 重构路径

## 状态

Accepted · 2026-12-05

## 背景

ADR-010 已把 Stitcher 收敛为地图引擎，并明确：

- `stitcher plan` / `stitcher scaffold` / `stitcher refactor apply` 不再是产品接口；
- `PlanResolver` / `ScaffoldEmitter` / `EditPlan` 属于技术债；
- 应在后续版本删除，避免“工具还在但没人维护”的误导。

Python / TypeScript / JavaScript 的 `stitcher map export` 已经稳定，AI 工作流
不再依赖 `resolve` / `plan` / `scaffold`。继续保留 legacy 代码会扩大维护面，
并让 CLI 与文档同时表达两套产品模型。

## 决策

### 1. 删除公共命令

移除：

```text
stitcher plan rename|move
stitcher scaffold
stitcher refactor apply
```

CLI 只保留：

```text
stitcher index build
stitcher status
stitcher map export
```

### 2. 删除 legacy 实现

移除：

- `stitcher-python` 的整个 `stitcher.refactor` 包；
- `stitcher-python/lang/python/transform`；
- `stitcher-core` 的 `EditPlan` / `PlanOperation` 模型与 `TransactionManager`；
- `stitcher-analysis` 的 `SemanticGraph`；
- `PlanResolver`、`ScaffoldEmitter`、`RefactorRunner`；
- 只服务于上述路径的测试与测试辅助。

`TOOL_VERSION` 不随 `EditPlan` 删除：迁移到
`stitcher.spec.version`，继续供 map / status 使用。

### 3. 不做兼容 shim

不保留“命令存在但只打印 deprecated”的 shim，也不保留可选的 legacy 包。
历史留在 git；需要旧行为的用户应固定旧版本。

### 4. 文档与测试同步

- `docs/python-refactoring.md` 重命名为 `docs/python-map.md`；
- 删除文档中的 legacy 章节；
- 保留并移动真正测试 `Workspace` 的测试；
- 新增本 ADR，历史 ADR 不改写。

### 5. 版本

删除公共命令与公共 `EditPlan` 是 breaking change；版本提升到 `0.4.0`。

## 后果

### 正面

- 公共产品面收敛为 index / status / map；
- 删除大量不再维护的 resolver / planner / emitter / transaction 代码；
- 测试与依赖减少，CI 更快；
- 文档只描述当前地图工作流；
- 不再误导用户认为 Stitcher 内置重构执行器。

### 负面

- `stitcher plan/scaffold/refactor apply` 的用户会 break；
- 直接 import `stitcher.refactor.*` 或 `stitcher.spec.EditPlan` 的 migration
  脚本会 break；
- 历史上由 `scaffold` 生成且已落盘的独立 `apply.py` 不受影响；
- 需要同步更新版本、依赖与 `uv.lock`。

### 风险

- 删除 `TOOL_VERSION` 所在模块时遗漏 map 导入；
- 把实际测试 `Workspace` 的测试误删；
- 文档重命名后 README 链接断裂；
- 依赖裁剪与锁文件不同步导致 `uv sync --frozen` 失败。

## 备选方案

- **保留 deprecated 命令一个版本**：兼容性更好，但继续保留完整 resolver /
  emitter / transaction 代码，维护成本不变。拒绝。
- **只删 CLI，保留内部 refactor 引擎**：内部代码仍会被误用，且测试与依赖
  无法收缩。拒绝。
- **把 legacy 移到 `legacy/` 目录**：仍然需要维护与测试，只是换位置。拒绝。

## 验收

1. `stitcher --help` 只显示 `index` / `status` / `map`；
2. 仓库中不再有 `stitcher.refactor`、`PlanResolver`、`ScaffoldEmitter`、
   `EditPlan`、`SemanticGraph`、`TransactionManager` 的引用；
3. `docs/python-map.md` 存在，旧文件名不再被 README 引用；
4. 保留的 workspace 测试通过；
5. `uv run pytest --no-cov -q`、`uv run ruff check .`、Node 测试全绿；
6. 版本与 `uv.lock` 一致。
