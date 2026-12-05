# Python 地图与 AI 重构指南

Stitcher 只构建并输出版本化地图。重构的爆炸范围、迁移脚本与验证由 AI（或人）完成。

```text
Stitcher：索引 -> stitcher.map.v1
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
```

`map export` 选项：

```bash
stitcher map export --format both|sqlite|jsonl --out DIR --root PROJECT_ROOT
```

- `both`（默认）：同时写 SQLite 与 JSONL；
- `sqlite`：只写 `index.sqlite`；
- `jsonl`：只写 `exports/`。

## 2. manifest.json

```json
{
  "schema": "stitcher.map.v1",
  "profile": "stitcher.map.python.v1",
  "language": "python",
  "workspace": ".",
  "git": {"commit": "abc1234", "dirty": false},
  "generated_at": "2026-12-05T21:00:00+08:00",
  "tool_version": "0.4.0",
  "capabilities": ["references", "scopes", "aliases", "imports", "reexports", "type_edges"],
  "unsupported": ["dynamic_imports", "getattr", "runtime_generated_code"],
  "counts": {"files": 0, "symbols": 0, "references": 0, "scopes": 0, "edges": 0},
  "index": "index.sqlite",
  "exports": {
    "files": "exports/files.jsonl",
    "symbols": "exports/symbols.jsonl",
    "references": "exports/references.jsonl",
    "scopes": "exports/scopes.jsonl",
    "edges": "exports/edges.jsonl"
  },
  "exports_meta": {
    "files": {
      "path": "exports/files.jsonl",
      "rows": 0,
      "bytes": 0,
      "sha256": "..."
    }
  },
  "profile_options": {}
}
```

同一输入两次导出的 JSONL 与 manifest 除 `generated_at` 外字节级一致。

## 3. 约定

- 路径一律是 workspace 相对 POSIX 路径；绝对路径与 `..` 会被拒绝。
- 行号从 1 开始，列号从 0 开始，`end` 排他。
- `files.lines` 是内容行数（`len(text.splitlines())`），以换行结尾不额外计行。
- `exports_meta` 给出每个 JSONL 的行数、字节数与 sha256，用于截断检测。
- 每个文件带 `sha256:<hex>`；脚本读写前后可用它校验文件未变化。
- 节点 ID 是稳定 SURI，例如 `py://src/pkg/mod.py#OldHelper`。
- 地图不输出主机绝对路径、用户名或主机名。
- 地图不依赖 `libcst`；消费方只需要 SQLite 或 JSON。

## 4. files

```json
{
  "id": "file:src/pkg/mod.py",
  "path": "src/pkg/mod.py",
  "language": "python",
  "module_fqn": "pkg.mod",
  "package": "pkg",
  "content_hash": "sha256:...",
  "bytes": 1234,
  "lines": 56,
  "is_test": false
}
```

`module_fqn` 由 workspace 的源码根推导；`package` 是顶层包名。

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
  "scope_id": "scope:src/pkg/mod.py:module",
  "exported": true,
  "is_type_only": false,
  "alias_target_id": null,
  "alias_target_fqn": null
}
```

`range` 指向定义名本身，可直接用于文本替换。`kind` 包括 `module`、`class`、`function`、`method`、`variable`、`alias`。

## 6. scopes

```json
{
  "id": "scope:src/pkg/app.py:module",
  "file_id": "file:src/pkg/app.py",
  "parent_id": null,
  "kind": "module",
  "name": null,
  "logical_path": "",
  "range": {"start": [0, 0], "end": [0, 0]},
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
  "imported_name": "OldHelper",
  "local_name": "Helper",
  "resolution": "internal",
  "is_type_only": false,
  "is_relative": false,
  "scope_id": "scope:src/pkg/app.py:module"
}
```

`module_specifier` 是绝对模块说明符；`is_relative` 记录源码是否使用相对导入。`imported_name` 是模块中导出的名字，`local_name` 是当前文件里的绑定名。`kind` 只有 `symbol` / `import_path` 两种基础值，具体关系由 `edge_kind` 区分。

### resolution

| 值 | 含义 |
|---|---|
| `internal` | 已链接到索引内的符号 |
| `external` | 索引外的绝对模块（第三方/标准库） |
| `unresolved` | 相对导入、动态或无法解析的引用 |
| `asset` | 非 Python 资源（`?raw`、JSON、CSS 等） |
| `internal-not-loaded` | 属于内部包，但目标模块/符号未被索引 |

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

## 9. 查询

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

-- 哪个文件导入了某个模块
SELECT DISTINCT source_file_id
FROM edges
WHERE kind = 'imports' AND target = 'module:pkg.mod';

-- 同名局部变量检查
SELECT * FROM scope_bindings
WHERE name = 'OldHelper' AND target_id IS NULL;
```

JSONL 只是每行一个 JSON 对象，可以直接用任意语言流式处理：

```python
import json

with open(".stitcher/map/exports/references.jsonl", encoding="utf-8") as f:
    refs = [json.loads(line) for line in f]
```

> 以上示例只展示一种消费方式，不是稳定接口，也不保证覆盖所有情况。

## 10. AI 工作流

```text
1. stitcher index build
2. stitcher map export
3. 读 manifest.json
4. 用 SQL / networkx / 任意脚本计算爆炸范围
5. 读源码 range
6. 自己写 apply.py（文本替换 / libcst / 任意方式）
7. dry-run + diff + 测试
8. 修正并重新导出地图
```

建议：

- 重命名时区分定义、导入名与本地别名：只改 `local_name` 等于旧名或 `imported_name` 等于旧名的站点。
- 移动文件时按 `module_specifier` + `is_relative` 重写导入，不要盲目替换路径文本。
- 遇到 `unresolved` / `internal-not-loaded` 时单独检查，不要静默跳过。
- 脚本读写前后用 `content_hash` 校验文件未被并发修改。
- 脚本不要 import Stitcher；它只需要地图与源码。

## 11. 验证

```bash
uv run pytest --no-cov -q
uv run ruff check .
node --test packages/stitcher-ts/src/stitcher/ts/node/test/*.test.mjs
```
