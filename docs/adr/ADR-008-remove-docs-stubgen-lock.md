# ADR-008：移除文档子系统、stubgen 与 stitcher.lock

## 状态

Accepted · 2026-12-05

## 背景

ADR-002 曾把 sidecar 文档冻结为可选插件，理由是下游仓库的 215 个 sidecar 仍在使用。P3 完成后，这条约束不再成立：

- 没有真实仓库继续运行 `check / pump / strip / inject / generate`；
- `stitcher-docs` 让 CLI 硬依赖文档包，增加了安装面与认知成本；
- `stitcher.lock` 只服务于文档一致性检查，检查移除后没有消费者；
- 索引 schema 中的签名/文档列让 `SymbolRecord` 与适配器承担了不必要的职责。

继续保留会把“代码地图 + 重构”重新拖回文档流水线。

## 决策

1. 删除 `packages/stitcher-docs`，不归档；git 历史是唯一归档。
2. 删除 CLI 命令：`init`、`generate`、`check`、`pump`、`strip`、`inject`、`cov`。
3. 不再生成、读取或更新 `stitcher.lock`；目标仓库中的旧文件应删除。
4. 索引 `symbols` 表删除 `signature_hash`、`signature_text`、`docstring_hash`、`docstring_content`。
5. 包数 6 → 5：`core`、`python`、`analysis`、`cli`、`test-utils`。
6. 索引是派生数据；`DatabaseManager` 通过 `PRAGMA user_version` 检测 schema 变化并重建 `.stitcher/index`。
7. 版本提升到 `0.2.0`。

## 后果

- Stitcher 收敛为“索引 → 状态 → 重构计划 → 独立脚本”。
- `stitcher status` 仍报告依赖环；`check` 的架构环输出不再是独立命令。
- 生成脚本不再需要说明 sidecar/lock 例外，产物只包含代码编辑与文件移动。
- 旧 sidecar 与 `stitcher.lock` 成为惰性文件；升级说明建议从目标仓库删除。
- 测试从 290 降到 107；`uv.lock` 依赖从 39 降到 37。
- 旧版本仍可从 git 历史恢复文档功能。

## 备选方案

- **归档保留**：增加一个长期不维护的分支，认知成本仍在；git 历史已足够。
- **只隐藏 CLI 命令**：代码与依赖仍在，违背“移除”的目标。
- **保留 sidecar 只读**：没有消费者，且会继续污染索引 schema。
