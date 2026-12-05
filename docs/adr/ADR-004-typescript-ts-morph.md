# ADR-004：TypeScript 使用 ts-morph，暂不引入 SCIP

## 状态

Accepted · 2026-12-05

## 背景

TypeScript 是日常代码的主体之一：约 154k 行、1,049 个文件、15+ 个仓库；栈高度同质（Vite + React/Preact + tsconfig paths + pnpm workspace）。已有 4 个项目使用 ts-morph，多个项目已用手写脚本做架构检查与一次性重构。

早期探针结论：

- 仓库 A（330 文件 / 3,111 符号 / 7,510 引用）：冷跑 2.45 s，峰值 385 MB；
- 仓库 B（85 文件 / 966 符号 / 2,624 引用）：1.59 s / 225 MB；
- 非外部模块解析率 99.9% / 96.7%；非外部绑定解析率 96.4% / 98.0%；
- barrel、default export、`@/` 别名均可解析；`?raw` 与 JSON 需要按 asset 处理。

## 决策

1. TS 的“眼”使用 `ts-morph`，不引入 SCIP。
2. 保留 `IndexSource` 接缝，未来可把 SCIP 作为替代索引源（用于超大仓库、多语言、CI 快照）。
3. 范围限定为 Vite + React/Preact + tsconfig paths + pnpm workspace；不支持 Next/Vue/Svelte/Angular。
4. 先做只读 `status` / `map`，refactor 后置。
5. 必须区分：value / type 边、asset / symbol、test / production；interface 与 class 分开统计。

## 后果

- 只需一套 TS 工具链；生成的脚本可直接 import ts-morph。
- 需要工作区级生命周期（`prepare/close`），不能沿用逐文件 `parse`。
- 版本耦合：脚本使用目标仓库的 TypeScript / ts-morph 版本。
- 验收：40k LOC < 5 s；非资产解析率 > 95%；两次运行字节级一致。

## 备选方案

- **SCIP 现在**：批处理快照、跨语言，但与重构脱节，且引入第二套工具链。
- **tree-sitter / 正则**：快，但无法做跨文件解析；现有手写脚本已经证明其上限。
- **直接用 TS Compiler API**：可控，但重复实现 ts-morph 已封装的能力。
