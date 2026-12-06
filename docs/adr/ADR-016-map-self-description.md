# ADR-016：地图自描述、影响面与范围语义

## 状态

Accepted · 2026-12-06

## 背景

对 `stitcher.map.v1` 的一次盲测（5 个项目、16 份只看地图的答案）显示：结构、符号与直接引用可以仅凭地图回答，但三类问题持续失分：

- “改这个符号会影响哪些文件”出现直接引用、模块边与传递闭包三种口径，地图没有定义哪一种；
- 构建/包管理信息不在产物里，代理只能从 `pyproject.toml` / `package.json` 文件名猜；
- `symbols.range` 是名字 token 的范围，`scopes` 才是声明体范围，字段名没有区分；
- 字段语义只存在于仓库文档，地图脱离仓库后无法自我解释。

## 决策

### 1. manifest 内嵌 `contract`

`manifest.json` 新增 `contract`，包含字段说明、`resolution` 枚举语义与跨表不变量。不引入外部 `$schema` URL：地图保持 self-contained，离线消费方读 manifest 即得到语义。`contract.version` 独立于 `schema` 演进。

### 2. 影响面物化为 `impact_files`

新增 `exports/impact_files.jsonl` 与 SQLite `impact_files` 表：

- `distance = 1`：文件含有一条 `references`，`target_id` 为该符号且 `resolution = internal`；
- `distance > 1`：沿 `file_imports` 反向 BFS，每层加一；
- `via` 为 `reference` 或 `import`。

新增 `file_imports`（`edges_unique` 中 `imports`/`reexports` 的文件级投影）。结果为保守上界，不承诺符号级数据流精度。`edges` 不参与影响面计算。

### 3. 范围字段拆分

`symbols` 新增：

- `name_range`：标识符 token 范围；
- `declaration_range`：声明首 token 到声明体结束（含修饰符，不含前置注释与装饰器），无法确定时等于 `name_range`。

`range` 保留为 `name_range` 的兼容别名并标记 deprecated。Python 与 TypeScript profile 升到 `v3`。

### 4. manifest 记录 `workspace_info`

新增 `workspace_info`：`package_manager`、`build_backend`、`language_version`、`test_framework`、`config_files`、`entrypoints`、`detection`（`declared` / `inferred` / `unknown`）。检测不到的字段为 `null`，不塞进 `unsupported`；`unsupported` 只保留语义能力缺口。

## 影响

- `stitcher.map.python.v3` 与 `stitcher.map.typescript.v3` 是加字段升级；旧 `range` 仍可使用。
- `manifest.counts`、`exports`、`exports_meta` 增加 `file_imports` 与 `impact_files`。
- SQLite 增加两张表；`symbols` 增加四列 `declaration_*`。
- 消费方若把 `counts` 全量相等作为校验，需要接受新增键。
