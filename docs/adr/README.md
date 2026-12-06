# Architecture Decision Records

本目录保存 Stitcher 的架构决策记录（ADR）。路线图不在本仓库维护；这里只记录已经接受或已被取代的决策。

| ADR | 标题 | 状态 |
|---|---|---|
| [ADR-001](ADR-001-product-definition.md) | 产品定义为“代码库地图 + 三个消费者” | Accepted |
| [ADR-002](ADR-002-sidecar-freeze.md) | sidecar 冻结为插件，文档建模为符号绑定 | Superseded by ADR-008 |
| [ADR-003](ADR-003-remove-bus-pyneedle.md) | 移除 message bus 与 pyneedle | Accepted |
| [ADR-004](ADR-004-typescript-ts-morph.md) | TypeScript 使用 ts-morph，暂不引入 SCIP | Accepted |
| [ADR-005](ADR-005-package-collapse.md) | 保留 monorepo，收缩发行包 | Partially superseded by ADR-009 |
| [ADR-006](ADR-006-script-emission.md) | 变更计划生成独立脚本 | Partially superseded by ADR-010 |
| [ADR-007](ADR-007-edit-plan-emission.md) | P3 用 EditPlan 冻结解析结果 | Partially superseded by ADR-010 |
| [ADR-008](ADR-008-remove-docs-stubgen-lock.md) | 移除文档子系统、stubgen 与 stitcher.lock | Accepted |
| [ADR-009](ADR-009-typescript-status-bridge.md) | TypeScript 状态桥接（stitcher-ts） | Accepted |
| [ADR-010](ADR-010-map-only-ai-refactoring.md) | Stitcher 只提供地图，重构由 AI 完成 | Accepted |
| [ADR-011](ADR-011-typescript-map-provider.md) | TypeScript 地图提供者与组合式地图契约 | Accepted |
| [ADR-012](ADR-012-javascript-map-support.md) | JavaScript 支持复用 TS/JS family profile | Accepted |
| [ADR-013](ADR-013-remove-legacy-refactor-paths.md) | 删除 legacy 重构路径 | Accepted |
| [ADR-014](ADR-014-typescript-map-v2-contract.md) | TypeScript 地图 v2 契约 | Accepted |
| [ADR-015](ADR-015-python-map-v2-contract.md) | Python 地图 v2 契约 | Accepted |
| [ADR-016](ADR-016-map-self-description.md) | 地图自描述、影响面与范围语义 | Accepted |
