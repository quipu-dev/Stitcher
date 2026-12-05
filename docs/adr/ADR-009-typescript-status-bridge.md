# ADR-009：TypeScript 状态桥接（stitcher-ts）

## 状态

Accepted · 2026-12-05

## 背景

`stitcher status` 的 TypeScript 路径最初是一个早期探针：

- 依赖 cwd 向上查找脚本，安装后不可用；
- 必须显式传 `--ts-script` 与 `--ts-morph-from`；
- 把 JSON/CSS/`?raw` 资源与外部 JSX 组件算成 unresolved，仓库 A 的解析率被噪声拉低；
- 没有版本化输出契约与测试。

P4 的第一目标是让仓库 A 根目录下的 `stitcher status` 零参数跑通。

## 决策

1. 新增 `stitcher-ts` 包（Python 发行包），内部包含生产化 Node 桥接：
   - `src/stitcher/ts/service.py`：解析 Node、tsconfig、ts-morph，调用 Node；
   - `src/stitcher/ts/snapshot.py`：把 `stitcher.ts.v1` JSON 归一化为 `StatusSnapshot`；
   - `src/stitcher/ts/node/`：project / symbols / references / classify / output。
2. `stitcher-ts` 依赖 `stitcher-core` 与 `stitcher-analysis`；CLI 依赖 `stitcher-ts`。
3. `stitcher status` 自动选择语言：
   - `--lang ts` 强制 TypeScript；
   - `auto`：存在 `tsconfig.json` / `jsconfig.json` 且无 `pyproject.toml` 时选 TS。
4. ts-morph 解析优先级：
   - `--ts-morph-from`；
   - `STITCHER_TS_MORPH_FROM` / `TS_MORPH_FROM`；
   - 目标仓库 `node_modules/ts-morph`（向上查找）；
   - 失败时提示 `pnpm add -D ts-morph`。
5. 运行时不自动安装依赖；不把 ts-morph 打进 Python wheel。
6. 输出契约 `stitcher.ts.v1`：`files.json` / `symbols.json` / `references.json` / `meta.json`，路径仓库相对、数组排序确定。
7. 分类修正：
   - `?raw` / `?url` / `?worker` / JSON / CSS 标为 `asset`；
   - `preact`、`lucide-preact` 等外部声明标为 `external`；
   - `resolution_rate` 只统计 internal 引用，排除 external 与 asset。
8. 版本提升到 `0.3.0`；CI 增加 Node 测试 job。
9. 本阶段只做 `status`；TS `plan/scaffold` 与 TS 索引留到后续。

## 后果

- 仓库 A 零参数跑通 `stitcher status`，冷启动约 2.5 s。
- 解析率口径更可信：仓库 A 引用解析率 76.0%、模块解析率 100.0%；asset 68、external 1,120。
- 仍能发现 11 文件 mixed 环与 `registry ↔ queries` value 环。
- 目标仓库需要 Node.js 20+ 与 `ts-morph`；这是显式的运行时依赖。
- `stitcher-ts` 与 Python 索引解耦，未来可复用到 TS `plan/scaffold`。

## 备选方案

- **继续使用早期探针路径**：安装后不可用，且资产/外部分类错误。
- **把 ts-morph 打进 wheel**：体积与 TypeScript 版本耦合，升级困难。
- **运行时自动安装**：不可复现，CI 与离线环境失败。
