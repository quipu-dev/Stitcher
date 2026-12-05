# ADR-002：sidecar 冻结为插件，文档建模为符号绑定

## 状态

Superseded by ADR-008 · 2026-12-05

## 背景

sidecar 是 Stitcher 第一代的核心：`.stitcher.yaml` 作为文档唯一事实来源，配合 `stitcher.lock` 与四状态哈希对账。它已经产生真实用户：本仓库 84 个 sidecar、11 个 lock；下游仓库 215 个 sidecar。

但它也是复杂度的主要来源：文档覆盖率只有 26.2%，而 `DocumentManager` 有 28 个成员，`check / pump` 构成一整套状态机。更关键的是抽象层次放错了：`.stitcher.yaml` 被实现为一种 `LanguageAdapter`，迫使索引把它当“语言”，迫使重构为它写 `SidecarUpdateIntent` 特例。

## 决策

1. 冻结 `stitcher-docs`：只修 bug，不加功能。
2. 不立即删除。下游仓库的 215 个 sidecar 是硬约束；删除会破坏一个真实在用的仓库。
3. 文档模型改为“符号的属性/绑定”，不是独立语言：
   - `symbols.docstring_content` 是主存储；
   - sidecar 是可选后端；
   - 重构通过 SURI 更新绑定，不走 sidecar 专用意图。
4. 退出条件：连续 90 天无使用则归档。
5. 保留 `inject` 作为回退路径，直到新核心稳定。

## 后果

- P2 只做“抽出 + 冻结”，不做功能迁移。
- 文档子系统不再影响 `files / symbols / references` 的核心 schema。
- 如果未来恢复文档能力，它必须以插件形式依赖 core，而不是被 core 依赖。

## 备选方案

- **立即删除**：最干净，但破坏下游仓库，且丢失 215 个 sidecar 的迁移窗口。
- **继续作为核心**：保留现有能力，但把四状态机、lock、i18n 继续留在主路径上，违背 ADR-001。
