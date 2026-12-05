# ADR-005：保留 monorepo，收缩为 5 个发行包

## 状态

Accepted · 2026-12-05

## 背景

当前 12 个发行包、约 22,000 行代码（源码 11,265 / 测试 10,695）。包边界与概念边界不一致：

- `stitcher-application` 5,727 行，主要是文档/检查/泵送编排；
- `stitcher-refactor` 3,926 行，混合了解析、计划、CST 变换与 sidecar 特例；
- `analysis` 反向依赖 `lang-python`；
- 12 个 `pyproject.toml` 对人与 AI 都是额外的阅读成本。

monorepo 本身不是问题；问题是发行包粒度。

## 决策

1. 保留 monorepo 与 workspace。
2. 发行包收缩为 5 个：
   - `stitcher-core`：spec / workspace / index / linker / 协议；
   - `stitcher-python`：griffe + libcst；
   - `stitcher-analysis`：semantic / status；
   - `stitcher-cli`：命令与渲染；
   - `stitcher-test-utils`：仅开发依赖。
3. 依赖方向固定：`core <- python`、`core <- analysis`、`python -> analysis`、`cli -> core, python, analysis`。
4. 先移动文件、修 import、跑测试；不重写实现。

## 后果

- `stitcher-application` 消失，编排回到 cli/core。
- `stitcher-refactor` 拆为“解析/计划”（core/analysis）与“CST 变换”（python/ts）。
- 包图必须无环；CI 增加依赖方向检查（可在 P2 加）。
- 单包内部用目录表达边界，而不是继续拆发行包。

## 备选方案

- **保留 12 包**：边界清晰但认知成本高，且与“AI 能一次读完核心”冲突。
- **拆成多个仓库**：增加发布与联动成本，不符合当前单人维护模式。
