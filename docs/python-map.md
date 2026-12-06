# Python 地图与 AI 重构指南

Stitcher 只构建并输出版本化地图。重构的爆炸范围、迁移脚本与验证由 AI（或人）完成。

```text
Stitcher：索引 -> stitcher.map.v1 + stitcher.map.python.v3
AI：读地图 -> 计算爆炸范围 -> 写 apply.py -> 测试 -> 修正
```

> 范围：Python。TypeScript / JavaScript 见 [docs/typescript-map.md](typescript-map.md)。

## 1. 快速开始

在 workspace 根目录（含 `pyproject.toml`）执行：

```bash
stitcher index build
stitcher map export
```

默认输出：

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
    edges_unique.jsonl
    scope_bindings.jsonl
    file_imports.jsonl
    impact_files.jsonl
```

`map export` 选项：

```bash
stitcher map export --format both|sqlite|jsonl --out DIR --root PROJECT_ROOT
```

- `both`（默认）：同时写 SQLite 与 JSONL；
- `sqlite`：只写 `index.sqlite`（manifest 不含额外 JSONL）；
- `jsonl`：只写 `exports/`。

## 2. manifest.json

```json
{
  "schema": "stitcher.map.v1",
  "profile": "stitcher.map.python.v3",
  "language": "python",
  "workspace": ".",
  "workspace_info": {
    "package_manager": "uv",
    "build_backend": "hatchling.build",
    "language_version": ">=3.12",
    "test_framework": "pytest",
    "config_files": ["pyproject.toml", "uv.lock"],
    "entrypoints": ["demo: demo.cli:main"],
    "detection": "declared"
  },
  "git": {"commit": "abc1234", "dirty": false},
  "generated_at": "2026-12-06T21:00:00+08:00",
  "tool_version": "0.4.0",
  "capabilities": [
    "references", "scopes", "aliases", "imports", "reexports",
    "type_edges", "nested_symbols", "unique_edges"
  ],
  "unsupported": [
    "dynamic_imports", "getattr", "runtime_generated_code",
    "local_type_inference", "builtin_calls"
  ],
  "counts": {
    "files": 0, "symbols": 0, "references": 0, "scopes": 0,
    "edges": 0, "edges_unique": 0, "scope_bindings": 0,
    "file_imports": 0, "impact_files": 0
  },
  "index": "index.sqlite",
  "exports": {
    "files": "exports/files.jsonl",
    "symbols": "exports/symbols.jsonl",
    "references": "exports/references.jsonl",
    "scopes": "exports/scopes.jsonl",
    "edges": "exports/edges.jsonl",
    "edges_unique": "exports/edges_unique.jsonl",
    "scope_bindings": "exports/scope_bindings.jsonl",
    "file_imports": "exports/file_imports.jsonl",
    "impact_files": "exports/impact_files.jsonl"
  },
  "exports_meta": {
    "files": {
      "path": "exports/files.jsonl",
      "rows": 0,
      "bytes": 0,
      "sha256": "..."
    }
  },
  "contract": {
    "version": "stitcher.map.contract.1",
    "fields": {
      "symbols.name_range": {"description": "标识符 token 的范围，不是声明体范围"},
      "symbols.declaration_range": {"description": "声明从首 token 到声明体结束的排他范围"},
      "references.resolution": {"enum": {"internal": "...", "external": "..."}}
    },
    "invariants": [
      "references 是站点级：一处源码位置一行",
      "edges 与 references 不能相加",
      "impact_files 仅由 references 与 file_imports 推导"
    ]
  },
  "profile_options": {}
}
```

`contract` 内嵌字段词汇表与跨表不变量，消费方无需仓库文档即可解释字段语义；`workspace_info` 记录构建/测试形态，检测不到的字段为 `null`，`detection` 为 `declared` / `inferred` / `unknown`。

同一输入两次导出的 JSONL 与 manifest 除 `generated_at` 外字节级一致。

`edges` 是**站点级**边：同一对 `(source, target, kind)` 在多个源码位置出现时会有多行，range 各不相同。`edges_unique` 按 `(source, target, kind)` 去重，是拓扑图查询的入口。`scope_bindings` 是 SQLite 同名表的 JSONL 投影。

## 3. 约定

- 路径一律是 workspace 相对 POSIX 路径；绝对路径与 `..` 会被拒绝。
- 行号从 1 开始，列号从 0 开始，`end` 排他。
- `files.lines` 是内容行数（`len(text.splitlines())`），以换行结尾不额外计行。
- `exports_meta` 给出每个 JSONL 的行数、字节数与 sha256，用于截断检测。
- 每个文件带 `sha256:<hex>`；脚本读写前后可用它校验文件未变化。
- 节点 ID 是稳定 SURI，例如 `py://src/pkg/mod.py#OldHelper`。
- 地图不输出主机绝对路径、用户名或主机名。
- 地图不依赖 `libcst`；消费方只需要 SQLite 或 JSON。
- 导入不再生成“前缀行”。`import a.b.c` 只有一条 `import_path`，避免前缀模块在多包命名空间下被错误归属。

## 4. files

```json
{
  "id": "file:src/pkg/mod.py",
  "path": "src/pkg/mod.py",
  "language": "python",
  "module_fqn": "pkg.mod",
  "package": "demo-dist",
  "distribution": "demo-dist",
  "top_level_module": "demo",
  "source_root": "src",
  "source_kind": "src",
  "content_hash": "sha256:...",
  "bytes": 1234,
  "lines": 56,
  "is_test": false
}
```

- `module_fqn` 由 workspace 源码根推导；
- `distribution` 是最近 `pyproject.toml` 的 `[project].name`；
- `package` 现在等于 `distribution`（找不到 distribution 时退回顶层模块名）；
- `top_level_module` 是 `module_fqn` 的第一段；
- `source_root` 是最深的 workspace 源码根；`source_kind` 为 `src` / `tests` / `workspace`。

多个 distribution 可能共享同一顶层包（例如 18 个 distribution 都提供 `shared_pkg`）；`module_fqn` 因此可能重复。用 `distribution` + `source_root` 区分，不要用 `package` 推断包级依赖。

## 5. symbols

```json
{
  "id": "py://src/pkg/mod.py#OldHelper",
  "file_id": "file:src/pkg/mod.py",
  "name": "OldHelper",
  "kind": "class",
  "canonical_fqn": "pkg.mod.OldHelper",
  "logical_path": "OldHelper",
  "range": {"start": [12, 6], "end": [12, 15]},
  "name_range": {"start": [12, 6], "end": [12, 15]},
  "declaration_range": {"start": [12, 0], "end": [20, 18]},
  "scope_id": "scope:src/pkg/mod.py:module",
  "exported": true,
  "is_type_only": false,
  "is_property": false,
  "alias_target_id": null,
  "alias_target_fqn": null,
  "declarations": null
}
```

- `kind`：`module`、`class`、`function`、`method`、`variable`、`alias`；
- 嵌套函数与嵌套类现在也进入 symbols，`logical_path` 形如
  `Outer.method.nested`；
- `@property` 记为 `kind="method"` 且 `is_property=true`；
- `@overload` 合并为一个逻辑符号；全部重载位置放在
  `declarations: [{file_id, range}]`，实现体仍保留在 `range`；
- `name_range` 指向定义名本身，可直接用于文本替换；
- `declaration_range` 指向完整声明（首 token 到声明体结束），用于判断声明边界；
- `range` 是 `name_range` 的兼容别名，已标记 deprecated。

## 6. scopes

```json
{
  "id": "scope:src/pkg/app.py:module",
  "file_id": "file:src/pkg/app.py",
  "parent_id": null,
  "kind": "module",
  "name": null,
  "logical_path": "",
  "range": {"start": [1, 0], "end": [56, 18]},
  "bindings": {
    "OldHelper": "py://src/pkg/mod.py#OldHelper",
    "helper": null
  }
}
```

作用域用于区分同名局部变量：

- `kind`：`module` / `class` / `function`；
- `bindings`：该作用域内的名字绑定；
- 绑定到已索引符号时值是 SURI；局部变量、参数、外部或未解析绑定为 `null`。

module scope 的 range 覆盖整个文件内容，不再是占位 `(0,0)`。装饰器与默认参数表达式可能落在被装饰函数 scope 的 `start_line` 之前；这是词法作用域的正常结果，消费方不要把它当作非法区间。

父作用域由 `parent_id` 连接。`symbols.scope_id` 指向定义所在作用域，`references.scope_id` 指向引用所在作用域。

## 7. references

```json
{
  "source_file_id": "file:src/pkg/app.py",
  "target_id": "py://src/pkg/mod.py#OldHelper",
  "target_fqn": "pkg.mod.OldHelper",
  "kind": "symbol",
  "edge_kind": "imports",
  "range": {"start": [1, 20], "end": [1, 29]},
  "module_specifier": "pkg.mod",
  "module_specifier_raw": ".mod",
  "relative_level": 1,
  "imported_name": "OldHelper",
  "local_name": "Helper",
  "resolution": "internal",
  "resolution_reason": null,
  "is_type_only": false,
  "is_relative": true,
  "scope_id": "scope:src/pkg/app.py:module"
}
```

- `module_specifier` 是绝对模块说明符，用于解析与跨文件分析；
- `module_specifier_raw` 是源码原样写法，包含相对导入的前导点；
- `relative_level` 是前导点数量；`is_relative` 是它的布尔投影；
- `imported_name` 是模块中导出的名字，`local_name` 是当前文件里的绑定名；
- `kind` 只有 `symbol` / `import_path` 两种基础值，具体关系由 `edge_kind` 区分；
- `resolution_reason` 只在 `internal-not-loaded` / `unresolved` 时填写；
- `target_fqn` 保留源码引用的名字，`target_id` 可能穿过 re-export alias 指向真实定义。

### resolution

| 值 | 含义 |
|---|---|
| `internal` | 已链接到索引内的符号（含穿透 re-export 与 alias） |
| `external` | 索引外的绝对模块（第三方/标准库） |
| `unresolved` | 相对导入、动态或无法解析的引用 |
| `asset` | 非 Python 资源（`?raw`、JSON、CSS 等） |
| `internal-not-loaded` | 属于内部包，但目标模块/符号未被索引 |

`resolution_reason`：

| 值 | 含义 |
|---|---|
| `module-not-indexed` | 模块本身不在索引中，或其 module 符号缺失 |
| `member-not-indexed` | 模块/类已在索引中，但成员（属性、字段、方法）没有符号 |
| `reexport-unresolved` | 命中了 re-export alias，但穿透后仍无定义 |
| `unresolved-symbol` | 相对导入或动态构造，无法静态解析 |

`unresolved` 不是错误，而是提示 AI 自行检查运行时行为。

## 8. edges

```json
{
  "source": "file:src/pkg/app.py",
  "target": "py://src/pkg/mod.py#OldHelper",
  "kind": "imports",
  "range": {"start": [1, 5], "end": [1, 29]},
  "resolution": "internal",
  "module_specifier": "pkg.mod",
  "imported_name": "OldHelper",
  "local_name": "Helper",
  "is_type_only": false,
  "scope_id": "scope:src/pkg/app.py:module"
}
```

边类型：

| kind | 含义 |
|---|---|
| `contains` | file -> symbol |
| `exports` | file -> 公开符号 |
| `imports` | file -> 模块 |
| `references` | 一般引用 |
| `aliases` | alias -> 目标 |
| `inherits` | class -> base |
| `calls` | 调用点 -> 被调符号 |
| `type_ref` | 类型注解 -> 符号 |

未解析或外部目标使用稳定的伪节点，例如 `module:os`、`symbol:pkg.mod.Gone`、`asset:styles.css`。

### 集合边 vs 站点边

- `edges` 按源码位置展开，适合“定位一次导入/调用”；同一对节点可能出现多行。
- `edges_unique` 按 `(source,target,kind)` 去重，适合 fan-in/fan-out、循环依赖与影响面。
- 两条边流都排序稳定；`edges_unique` 保留该拓扑第一次出现的 range。

### 影响面：file_imports 与 impact_files

`impact_files.jsonl`（SQLite 同名表）把“改这个符号会影响哪些文件”固化成一个确定口径：

- `distance = 1`：该文件含有一条 `references`，指向目标符号且 `resolution = internal`；
- `distance > 1`：从这些文件出发，沿 `file_imports` 反向传递（A 导入 B，B 受影响则 A 距离加一）；
- `via` 为 `reference` 或 `import`。

`file_imports.jsonl` 是 `edges_unique` 中 `imports` / `reexports` 的文件级投影，字段为 `source_file_id`、`target_file_id`、`kind`。影响面只使用这两张表，不要再用 `edges` 计数相加；结果是保守上界，不承诺符号级数据流精度。

## 9. scope_bindings

`exports/scope_bindings.jsonl`（以及 SQLite 同名表）逐行给出“作用域内名字 -> 目标”：

```json
{
  "scope_id": "scope:src/pkg/app.py:module",
  "name": "OldHelper",
  "kind": "import",
  "target_fqn": "pkg.mod.OldHelper",
  "target_id": "py://src/pkg/mod.py#OldHelper",
  "module_specifier": "pkg.mod",
  "imported_name": "OldHelper",
  "is_type_only": false,
  "lineno": 1,
  "col_offset": 20
}
```

`target_id` 只对已索引目标非空；参数、赋值与外部导入通常为 `null`，但 `target_fqn` 仍保留可读目标。

## 10. 查询

SQLite：

```bash
sqlite3 .stitcher/map/index.sqlite
```

```sql
-- 目标符号的全部内部引用
SELECT r.source_file_id, r.start_line, r.start_col, r.local_name
FROM "references" AS r
WHERE r.target_id = 'py://src/pkg/mod.py#OldHelper'
  AND r.resolution = 'internal';

-- 修改符号的受影响文件（直接 + 传递）
SELECT file_id, distance, via
FROM impact_files
WHERE symbol_id = 'py://src/pkg/mod.py#OldHelper'
ORDER BY distance, file_id;

-- 唯一拓扑的 fan-in（不要直接用 edges）
SELECT source, count(*) AS fan_in
FROM edges_unique
WHERE target = 'py://src/pkg/mod.py#OldHelper'
GROUP BY source;

-- 哪个文件导入了某个模块
SELECT DISTINCT source_file_id
FROM edges_unique
WHERE kind = 'imports' AND target = 'module:pkg.mod';

-- 同名局部变量检查
SELECT * FROM scope_bindings
WHERE name = 'OldHelper' AND target_id IS NULL;

-- 解析缺口按原因分组
SELECT resolution_reason, count(*)
FROM "references"
WHERE resolution IN ('internal-not-loaded', 'unresolved')
GROUP BY 1;
```

JSONL 只是每行一个 JSON 对象，可以直接用任意语言流式处理：

```python
import json

with open(".stitcher/map/exports/references.jsonl", encoding="utf-8") as f:
    refs = [json.loads(line) for line in f]
```

> 以上示例只展示一种消费方式，不是稳定接口，也不保证覆盖所有情况。

## 11. AI 工作流

```text
1. stitcher index build
2. stitcher map export
3. 读 manifest.json，确认 profile = stitcher.map.python.v3
4. 用 SQL / networkx / 任意脚本计算爆炸范围
5. 读源码 range
6. 自己写 apply.py（文本替换 / libcst / 任意方式）
7. dry-run + diff + 测试
8. 修正并重新导出地图
```

建议：

- 重命名时区分定义、导入名与本地别名：只改 `local_name` 等于旧名或 `imported_name` 等于旧名的站点。
- 移动文件时用 `module_specifier_raw` + `relative_level` 重写相对导入；`module_specifier` 只用于解析，不要直接把绝对路径写回源码。
- 需要图规模时用 `edges_unique`；需要定位编辑点时用 `edges` / `references`。
- 遇到 `unresolved` / `internal-not-loaded` 时先看 `resolution_reason`，不要静默跳过。
- 脚本读写前后用 `content_hash` 校验文件未被并发修改。
- 脚本不要 import Stitcher；它只需要地图与源码。

## 12. 验证

```bash
uv run pytest --no-cov -q
uv run ruff check .
python3 scripts/audit_map.py <repo-root> --strict
node --test packages/stitcher-ts/src/stitcher/ts/node/test/*.test.mjs
```

`scripts/audit_map.py` 用 Python `ast` 重建真值，检查导出完整性、覆盖、范围、边语义与解析原因；`--strict` 在出现 `ERR_*` 时退出非零。
