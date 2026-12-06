# Stitcher

![License](https://img.shields.io/badge/License-Apache_2.0-blue.svg)

**为 AI 重构而生的、确定性的 Python / TypeScript / JavaScript 代码库地图引擎。**

[English](./README.md) | [中文](./README.zh.md)

---

## 什么是 Stitcher?

Stitcher 为工作区建立索引，并导出版本化、自包含的地图：文件、符号、词法作用域、引用、解析状态与通用边。Python 与 TypeScript/JavaScript family 共享稳定信封与协议不变量，但各自拥有独立的 payload profile。它回答“代码里有什么、谁引用了谁、在哪个位置”，不决定“怎么改”。

目标工作流：

```text
Stitcher：索引 -> stitcher.map.v1
AI：读地图 -> 计算爆炸范围 -> 写 apply.py -> 测试 -> 修正
```

## 核心功能

-   **地图导出：** `stitcher map export` 为 Python / TypeScript / JavaScript 输出 `manifest.json`、可查询的 `index.sqlite` 与确定的 JSONL 表。
-   **resolution-complete：** 每条引用都带 `internal` / `external` / `unresolved` / `asset` / `internal-not-loaded`。
-   **edit-complete：** 精确 range（行从 1 开始、列从 0 开始、end 排他）、内容哈希，以及导入元数据（`module_specifier`、`imported_name`、`local_name`、`is_relative`、`is_type_only`）。
-   **作用域与绑定：** 区分模块级符号与同名局部变量。
-   **通用边：** `contains`、`exports`、`imports`、`references`、`aliases`、`inherits`、`calls`、`type_ref`。
-   **确定性：** 两次导出除 `generated_at` 外完全一致。
-   **可移植：** 全部使用 workspace 相对 POSIX 路径；不写主机路径、用户名或主机名。
-   **可丢弃索引：** schema 变化时安全重建 `.stitcher/index`。

## 安装

```bash
git clone https://github.com/doucx/stitcher-python.git
cd stitcher-python
python -m venv .venv
source .venv/bin/activate
uv sync --extra dev
```

## 使用方法

所有命令都在工作区根目录（`pyproject.toml` 所在位置）运行。

### 构建索引

```bash
stitcher index build
```

构建或增量更新 `.stitcher/index/`。语义索引只覆盖 Python；TypeScript 与
JavaScript 工作区请使用 `stitcher status` 或 `stitcher map export`。
混合仓库若只需 Python 索引，请加 `--lang python`。

选项：`--root DIR`、`--lang auto|python|ts|js`。

### 导出地图

```bash
stitcher map export
```

TypeScript 工作区使用同一个命令：

```bash
stitcher map export --lang ts --tsconfig tsconfig.json
```

JavaScript 项目可以没有 tsconfig：

```bash
stitcher map export --lang js
```

输出：

```text
.stitcher/map/
  manifest.json
  index.sqlite
  exports/
    files.jsonl
    symbols.jsonl
    references.jsonl
    scopes.jsonl
    edges.jsonl
    file_imports.jsonl
    impact_files.jsonl
```

选项：`--format both|sqlite|jsonl`、`--out DIR`、`--root DIR`、
`--lang auto|python|ts|js`、`--tsconfig FILE`、`--ts-morph-from PACKAGE_JSON`。

默认的 `.stitcher/map` 输出会自带 `.gitignore`；自定义 `--out` 目录保持原样。

manifest 包含 `profile`（例如 `stitcher.map.typescript.v3`）、语言特有的
`profile_options`、显式的 `capabilities` / `unsupported`，以及内嵌的
`contract`（字段词汇表与跨表不变量）和 `workspace_info`（构建/测试形态）。

### 查询地图

```bash
sqlite3 .stitcher/map/index.sqlite
```

```sql
SELECT source_file_id, start_line, start_col, local_name
FROM "references"
WHERE target_id = 'py://src/pkg/mod.py#OldHelper'
  AND resolution = 'internal';
```

也可以用任意语言流式读取 `exports/*.jsonl`。地图不依赖 `libcst`，也不依赖 Stitcher。

### 状态报告

```bash
stitcher status --format md|json --out report.md
```

Python 工作区使用本地索引；TypeScript 工作区通过 `stitcher-ts` 与 `ts-morph` 分析。TypeScript 需要 Node.js 20+ 与 `ts-morph`：

```bash
pnpm add -D ts-morph
```

之后在 TypeScript 仓库根目录直接运行 `stitcher status` 即可。只有自动发现失败时才需要 `--lang ts`、`--tsconfig <file>` 或 `--ts-morph-from <package.json>`。

`auto` 先看工作区根目录（`tsconfig.json`、`jsconfig.json`、`package.json`、
`pyproject.toml`）。根目录没有配置时，由 git 跟踪的源码文件决定语言。根目录
没有配置且同时存在 Python 与 TypeScript/JavaScript 源码时，输出 Python 报告
并给出警告；没有任何源码时直接报错。可用 `--lang` 显式选择分析范围。

## 地图契约

`stitcher.map.v1` 包含：

-   `files`：路径、模块 FQN、包名、内容哈希、字节数、行数、测试标记；
-   `symbols`：稳定 SURI、kind、canonical FQN、精确 range、作用域、导出与别名信息；
-   `scopes`：module / class / function 作用域及名字绑定；
-   `references`：range、导入元数据与五种解析状态；
-   `edges`：带相同 range 与解析状态的通用图边。

未解析与外部目标都会显式标记，不会被静默丢弃。动态导入、`getattr` 与运行时生成代码记录在 `manifest.unsupported`。

## 配置

Stitcher 通过 `pyproject.toml` 中的 `[tool.stitcher]` 配置。

```toml
[tool.stitcher]
scan_paths = ["src"]
```

-   `scan_paths`：要扫描的目录或文件。
-   `peripheral_paths`：额外纳入索引、但不作为可导入包处理的文件或目录。

当 `scan_paths` 为空时，Stitcher 从工作区自动发现包。

Python 地图与 AI 重构指南：[docs/python-map.md](docs/python-map.md)
TypeScript / JavaScript 地图指南：[docs/typescript-map.md](docs/typescript-map.md)
架构决策记录：[docs/adr](docs/adr/README.md)

## 许可证

本项目采用 Apache License, Version 2.0 许可证。详情请参阅 [LICENSE](./LICENSE) 文件。
