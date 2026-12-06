# ADR-015：Python 地图 v2 契约

## 状态

Accepted · 2026-12-06

## 背景

`stitcher.map.python.v1` 的抽取层已经可靠，但聚合层会让下游得出错误结论：

- `import a.b` 为每个前缀生成一行 `import_path`，且所有前缀行复用整段 alias 的 range。它们不能用于“只改前缀”，却把 2,019 条导入放大成 4,644 行，并让多 distribution 共享的顶层包被静默归到某一个 `__init__.py`（974 条假 fan-in）。
- `edges` 按站点展开；消费者把它当拓扑图时 fan-in 被重复计数。`DISTINCT *` 无法去重，因为每行 range 不同。
- 421/421 个 module scope 的 range 是 `(0,0)`。
- 闭包与嵌套类只进 `scopes` 不进 `symbols`；`@property` 被归为 `variable`；`@overload` 只保留实现。
- 相对导入只存绝对说明符与 `is_relative` 布尔，move 时无法还原前导点。
- `internal-not-loaded` 把“模块缺失”“成员未索引”“re-export 未穿透”混成一个桶。
- `files.package` 是顶层模块名（测试里甚至是 `unit`/`integration`），不是 distribution。

## 决策

### 1. profile 升到 `stitcher.map.python.v2`

信封 `stitcher.map.v1` 不变；TS profile 独立演进。

### 2. 删除 import 前缀行

`import a.b.c` 只产生一条 `import_path`（完整模块路径）。前缀行没有独立 range，
不能支持前缀级编辑，只会制造重复与歧义。

### 3. `edges` 保留站点语义，新增 `edges_unique`

- `edges`：每个源码位置一行，用于定位；
- `edges_unique`：按 `(source,target,kind)` 去重，用于 fan-in/fan-out 与图算法；
- manifest 的 `counts` 同时给出两者。
- SQLite 增加 `edges_unique` 表；JSONL 增加同名导出。

### 4. module scope range 覆盖文件

module scope 的 range 从第一行第一个字符到最后一行行尾；不再输出占位 `(0,0)`。

### 5. 文件身份增加 distribution 与 source_root

`files` 新增：

- `distribution`：最近 `pyproject.toml` 的 `[project].name`；
- `package`：等于 `distribution`（找不到时退回顶层模块名）；
- `top_level_module`：`module_fqn` 第一段；
- `source_root`：最深的 workspace 源码根；
- `source_kind`：`src` / `tests` / `workspace`。

### 6. 上下文感知的歧义消解

Linker 在多个 `canonical_fqn` 相同的候选之间，优先选择与源文件共享最长 workspace
路径前缀的目标；仍相同才回退到最小 SURI。测试从 `packages/x/tests` 导入同名顶层包时
应命中 `packages/x/src`，而不是任意 distribution。

### 7. 相对导入保真

`references` 新增：

- `module_specifier_raw`：源码原样写法，包含前导点；
- `relative_level`：前导点数量。

`module_specifier` 继续是绝对模块说明符。move 时用 raw + level 重写，不要写回绝对路径。

### 8. 符号补全

- 嵌套函数/嵌套类从已有 scopes 生成 symbols；
- `@property` 的 kind 为 `method`，并带 `is_property=true`；
- `@overload` 合并为一个符号，所有重载位置进入 `declarations`；
- symbols 表新增 `is_property` 与 `declarations_json`。

### 9. 解析原因分层

`references` 新增 `resolution_reason`：

- `module-not-indexed`
- `member-not-indexed`
- `reexport-unresolved`
- `unresolved-symbol`

`resolution` 枚举不变。Linker 会穿透 re-export alias，并对“re-exported class 的成员”
做最长前缀 + alias 一跳解析。

### 10. 导出 scope_bindings

`scope_bindings` 同时写 JSONL 与 SQLite；`target_id` 只对已索引目标非空，
`target_fqn` 保留可读目标。

### 11. 审计脚本入库

`scripts/audit_map.py` 用 `ast` 重建真值，检查导出完整性、覆盖、范围、边语义、
解析原因与命名空间冲突；`--strict` 在 `ERR_*` 时退出非零。

## 后果

### 正面

- 421 文件样例仓库：references 21,752 → 19,127；import_path 4,644 → 2,019；
  974 条假 fan-in 消失；module scope `(0,0)` 421 → 0；函数/类覆盖 100%；
  `internal-not-loaded` 1,692 → 820，且可按原因分组。
- 图查询有明确的 `edges_unique` 入口。
- 相对导入 move 可还原源码写法。
- 测试根与多 distribution 不再被压成一个 `package` 桶。

### 负面

- Python profile 破坏性升级到 v2；`files.package` 语义改变；新增导出与字段。
- `edges_unique` 保留第一次出现的 range，不能用于定位所有站点。
- module FQN 仍可能重复（18 个 distribution 提供同名顶层包）；消费者必须用 distribution/source_root 或上下文解析结果。
- 嵌套符号使 symbols/contains/exports 计数增加。
- `@overload` 的实现位置仍是主 range，重载位置在 declarations 中。

## 备选方案

- **保留前缀行，只禁止其参与 target_id**：仍保留 2,625 行无编辑价值的噪声；拒绝。
- **把 edges 直接改成集合**：会丢掉站点 range，破坏定位；改用 `edges_unique` 并存。拒绝。
- **改 `package` 为顶层模块名并新增 distribution**：`package` 与 TS profile 的
  distribution 语义继续分裂；拒绝。
- **为相对导入存绝对路径并在 move 时反推层级**：反推不可靠；存 raw + level。拒绝。

## 验收

1. 421 文件样例仓库副本：references 19,127，import_path 2,019，amplification 1.00x；
2. 顶层前缀假 fan-in 为 0；`packages/a/tests` 中的 `shared_pkg.sub` 导入
   命中 `packages/a/src` 自己的模块；
3. module scope `(0,0)` 为 0；
4. symbols 覆盖 classes 316/316、functions 1,617/1,617（含 declarations）；
5. `internal-not-loaded` 降至 820，并输出 reason；
6. `edges_unique` 与拓扑计数一致；
7. 两次导出逐字节一致；
8. `scripts/audit_map.py --strict` 仅剩内部悬空 alias 警告。
