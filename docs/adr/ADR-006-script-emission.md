# ADR-006：变更计划生成独立脚本，不在 Stitcher 内直接执行

## 状态

Partially superseded by ADR-010 · 2026-12-05

## 背景

现有 `stitcher refactor apply` 通过 migration 脚本 import `stitcher.refactor.migration`，再由 Planner 直接改文件。它把“解析”和“执行”绑在同一个运行时里：

- 产物依赖 Stitcher，无法独立审查或复用；
- 一次性重构脚本被放进目标仓库后，仍需要 Stitcher 才能运行；
- AI 很难在不理解 Stitcher 内部结构的情况下修改脚本。

外部方法论（脚本套件、源码分发、零运行时依赖）与“高保真诊断 + 路线图”的结论都指向同一方向：Stitcher 负责解析，执行交给独立脚本。

## 决策

1. 引入 `EditPlan` IR（JSON）：操作 + 已解析的编辑站点 + 内容哈希。
2. Stitcher 只负责：解析引用、生成计划、生成脚本。
3. 产物落到目标仓库的 `scripts/refactor/<timestamp>_<name>/`：
   - `README.md`：计划、影响面、审查要点；
   - `plan.json`：冻结的解析结果；
   - `core.py` / `core.ts`：哈希校验、dry-run、diff；
   - `apply.py` / `apply.ts`：具体变换（libcst / ts-morph）。
4. 产物不得 import stitcher；默认 dry-run；哈希不一致即中止。
5. Stitcher 自身的 `refactor apply` 保留为 dogfood 路径，不是唯一执行方式。

## 后果

- 重构从“框架执行”变为“代码生成”，产物可提交、可删除、可交给 AI 改写。
- 解析正确性仍是 Stitcher 的责任；脚本只做机械变换。
- 需要在 P3 定义 IR、emitter、模板与哈希校验。
- 验收：一个不 import stitcher 的脚本完成真实重构并通过测试。

## 备选方案

- **只保留直接执行**：实现简单，但违背零依赖与可审查目标。
- **纯 AI 编辑**：没有确定性解析，跨包重命名容易漏改。
