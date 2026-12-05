# Stitcher

![License](https://img.shields.io/badge/License-Apache_2.0-blue.svg)

**缝合动态代码与静态分析之间的鸿沟。**

[English](./README.md) | [中文](./README.zh.md)

---

## 什么是 Stitcher?

Stitcher 为 Python 工作区建立符号/引用索引，输出工作区状态报告，并把重构操作解析成可审查的计划；计划由生成的、零 Stitcher 依赖的脚本执行。

它现在是代码智能工具，不再承担文档流水线：

-   **索引：** 扫描工作区，把符号、引用、别名与文件哈希写入可丢弃的 SQLite 索引。
-   **状态：** 把索引转换成 JSON 或 Markdown 报告，包含指标、发现与依赖环。
-   **重构：** 解析跨包重命名与文件移动，生成 `plan.json` 和可独立执行的脚本。

## 核心功能

-   **🔎 语义索引：** Python 工作区的符号、引用、别名与跨包解析。
-   **📊 状态报告：** 机器可读的 JSON 与人类可读的 Markdown。
-   **🧭 可审查重构：** `plan.json` 冻结操作、编辑站点与内容哈希。
-   **📦 零 Stitcher 依赖：** 生成脚本只依赖 `libcst`；默认 dry-run，执行前校验哈希。
-   **🏗️ Monorepo 支持：** uv workspace、多包、相对/绝对导入。
-   **🧹 可丢弃索引：** schema 变化时安全重建 `.stitcher/index`。

## 安装

```bash
git clone https://github.com/doucx/stitcher-python.git
cd stitcher-python
python -m venv .venv
source .venv/bin/activate
uv sync --extra dev
```

## 使用方法 (CLI 命令)

所有命令都在工作区根目录（`pyproject.toml` 所在位置）运行。

-   `stitcher index build`
    构建或增量更新 `.stitcher/index/` 下的语义索引。

-   `stitcher status [--format md|json] [--out FILE]`
    分析工作区并输出状态报告。Python 工作区使用本地索引；TypeScript 工作区通过 `stitcher-ts` 与 `ts-morph` 分析。

    TypeScript 需要 Node.js 20+ 与 `ts-morph`。在目标仓库安装一次：

    ```bash
    pnpm add -D ts-morph
    ```

    之后在 TypeScript 仓库根目录直接运行 `stitcher status` 即可，无需额外参数。只有自动发现失败时才需要 `--lang ts`、`--tsconfig <file>` 或 `--ts-morph-from <package.json>`。

-   `stitcher refactor apply <migration.py> [--dry-run] [--yes]`
    从 Python 迁移脚本执行重构。

-   `stitcher plan rename <old> <new> [--out plan.json]`
    把符号重命名解析成可审查计划，不写源文件。

-   `stitcher plan move <src> <dst> [--out plan.json]`
    把文件移动及受影响的导入解析成计划。

-   `stitcher scaffold <plan.json> [--out-dir DIR] [--name NAME]`
    生成 `scripts/refactor/<timestamp>_<name>/`，包含 `README.md`、`plan.json`、`core.py` 与 `apply.py`。生成的脚本不 import Stitcher；默认 dry-run，执行前校验内容哈希，只有加 `--apply` 才写文件。运行时需要 `libcst`。

报告是生成物：它们只描述某一个 commit，并会随代码变化而过期。报告不进入版本库；`reports/` 已被 gitignore。

## 配置

Stitcher 通过 `pyproject.toml` 中的 `[tool.stitcher]` 配置。

**最小示例：**

```toml
[tool.stitcher]
scan_paths = ["src"]
```

**配置项：**

-   `scan_paths`：要扫描的目录或文件。
-   `peripheral_paths`：额外纳入索引、但不作为可导入包处理的文件或目录。

当 `scan_paths` 为空时，Stitcher 从工作区自动发现包。

Python 重构指南：[docs/python-refactoring.md](docs/python-refactoring.md)
架构决策记录：[docs/adr](docs/adr/README.md)

## 许可证

本项目采用 Apache License, Version 2.0 许可证。详情请参阅 [LICENSE](./LICENSE) 文件。
