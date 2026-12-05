# TypeScript 地图与 AI 重构指南

`stitcher-ts` 是 TypeScript 地图提供者，不是重构执行器。它把 tsconfig +
ts-morph 的解析结果导出为 `stitcher.map.v1` 地图；变换由 AI 使用
`ts-morph` / TypeScript Compiler API 完成。

> 当前范围：单 `tsconfig.json`。项目引用、多 tsconfig、pnpm workspace
> package boundary 属于后续阶段，已在 `unsupported` 中声明。

## 1. 前置条件

- Node.js 20+；
- 目标仓库安装 `ts-morph`（Stitcher 不把它打进 Python wheel）：

  ```bash
  pnpm add -D ts-morph
  ```

- 或通过 `--ts-morph-from <package.json>` / `STITCHER_TS_MORPH_FROM` 指向
  已包含 `ts-morph` 的 package.json。

## 2. 导出地图

```bash
stitcher map export --lang ts \
  --root <ts-repo> \
  --out .stitcher/map \
  --tsconfig tsconfig.json \
  --format both
```

选项：

- `--lang ts`：使用 TypeScript 地图提供者；
- `--tsconfig`：入口 tsconfig；默认自动发现 `tsconfig.json` /
  `jsconfig.json`；
- `--ts-morph-from`：包含 `ts-morph` 的 package.json；
- `--format both|sqlite|jsonl`；
- `--out`：默认 `.stitcher/map`。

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
```

## 3. manifest

```json
{
  "schema": "stitcher.map.v1",
  "profile": "stitcher.map.typescript.v1",
  "language": "typescript",
  "workspace": ".",
  "git": {"commit": "abc1234", "dirty": false},
  "generated_at": "2026-12-05T21:00:00+08:00",
  "tool_version": "0.3.0",
  "capabilities": [
    "references",
    "scopes",
    "aliases",
    "imports",
    "reexports",
    "type_edges",
    "jsx"
  ],
  "unsupported": [
    "dynamic_imports",
    "require",
    "export_equals",
    "project_references"
  ],
  "counts": {
    "files": 0,
    "symbols": 0,
    "references": 0,
    "scopes": 0,
    "edges": 0
  },
  "exports": {
    "files": "exports/files.jsonl",
    "symbols": "exports/symbols.jsonl",
    "references": "exports/references.jsonl",
    "scopes": "exports/scopes.jsonl",
    "edges": "exports/edges.jsonl"
  },
  "index": "index.sqlite",
  "profile_options": {
    "module_resolution": "bundler",
    "tsconfig": "tsconfig.json",
    "base_url": ".",
    "paths": {"@/*": ["src/*"]}
  }
}
```

`schema` 是稳定信封；`profile` 是 TypeScript payload 的独立版本。
`profile_options` 由 TypeScript profile 定义，其他语言不解释它。

## 4. files

```json
{
  "id": "file:src/app.ts",
  "path": "src/app.ts",
  "language": "typescript",
  "module_fqn": "src/app",
  "package": "my-app",
  "content_hash": "sha256:...",
  "bytes": 1234,
  "lines": 56,
  "is_test": false,
  "is_declaration": false,
  "is_generated": false
}
```

- `module_fqn` 在 TypeScript profile 中是路径形态的模块标识；
- `is_declaration` 标记 `.d.ts`；
- `is_generated` 由 `@generated` / `DO NOT EDIT` 标记或生成目录/后缀判定；
- `package` 取最近的 `package.json` name。

## 5. symbols

```json
{
  "id": "ts://src/app.ts#run",
  "file_id": "file:src/app.ts",
  "name": "run",
  "kind": "function",
  "canonical_fqn": "src/app#run",
  "logical_path": "run",
  "range": {"start": [2, 9], "end": [2, 12]},
  "scope_id": "scope:src/app.ts:module",
  "exported": true,
  "is_default": false,
  "is_type_only": false,
  "alias_target_id": null,
  "visibility": "public",
  "is_ambient": false,
  "is_declared": false,
  "is_optional": false
}
```

- `range` 指向定义名本身；
- `kind` 即声明种类（class / interface / type_alias / enum / function /
  variable / namespace / module / method / property / ...）；
- 声明合并与 overload 归并为一个逻辑符号；多于一个声明时附带
  `declarations: [{file_id, range}]`；
- `visibility` 默认 `public`；
- `is_ambient` 标记 `declare` / `.d.ts`；
- `is_declared` 标记仅声明实体（interface / type alias / ambient）。

## 6. references

```json
{
  "source_file_id": "file:src/app.tsx",
  "target_id": "ts://src/mod.ts#OldHelper",
  "target_fqn": "src/mod#OldHelper",
  "target_file": "src/mod.ts",
  "kind": "import",
  "edge_kind": "imports",
  "range": {"start": [1, 9], "end": [1, 18]},
  "resolution": "internal",
  "scope_id": "scope:src/app.tsx:module",
  "source_symbol_id": null,
  "module_specifier": "./mod",
  "module_specifier_range": {"start": [1, 36], "end": [1, 43]},
  "imported_name": "OldHelper",
  "local_name": "Helper",
  "import_kind": "named",
  "is_type_only": false,
  "is_relative": true,
  "is_reexport": false,
  "is_optional_chain": false
}
```

- `kind`：`import` / `export` / `call` / `instantiate` / `reference` /
  `type` / `heritage` / `jsx` / `dynamic_import` / `require`；
- `edge_kind`：图边类型；
- `import_kind`：`named` / `default` / `namespace` / `type_only` /
  `side_effect`；
- `range` 覆盖被编辑的名字/表达式，而不是整个语句：
  - import/export 覆盖导入/导出名；
  - call 覆盖被调函数名（属性调用只覆盖属性名）；
  - `instantiate` 覆盖 `new` 的构造器名；
  - type 覆盖类型名；
  - heritage 覆盖类型表达式；
  - JSX 覆盖标签名；
  - `reference` 覆盖其余普通标识符使用。
- `module_specifier_range` 覆盖模块说明符字符串（含引号），move 时用它
  重写 import/export 路径；
- `local_name` 是源码中的本地名字，用于区分 import alias。

### resolution

| 值 | 含义 |
|---|---|
| `internal` | 解析到地图内的符号 |
| `external` | 索引外模块（第三方 / 标准库） |
| `unresolved` | 动态或无法解析 |
| `asset` | CSS / JSON / `?raw` 等资源 |
| `internal-not-loaded` | 属于内部项目，但目标未加载 |

## 7. scopes

```json
{
  "id": "scope:src/app.ts:function:run",
  "file_id": "file:src/app.ts",
  "parent_id": "scope:src/app.ts:module",
  "kind": "function",
  "name": "run",
  "logical_path": "run",
  "range": {"start": [12, 0], "end": [20, 1]},
  "bindings": {
    "OldHelper": "ts://src/mod.ts#OldHelper",
    "tmp": null
  }
}
```

scope 类型：`module` / `namespace` / `class` / `function` / `block` /
`catch` / `for`。

- `var` 提升到最近的函数/模块 scope；
- `let` / `const` 绑定到当前 block；
- 参数、解构绑定、import 绑定、catch 变量都会进入 bindings；
- 绑定到已索引符号时值为 SURI，否则为 `null`。

## 8. edges

核心边：

`contains`、`exports`、`imports`、`references`、`aliases`、`inherits`、
`calls`、`type_ref`。

TypeScript 扩展边：

`implements`、`jsx`。

re-export 不新增边类型；使用 `exports` + `is_reexport` + `module_specifier`
表达。

```json
{
  "source": "file:src/app.tsx",
  "target": "ts://src/components/Button.tsx#Button",
  "kind": "jsx",
  "range": {"start": [8, 10], "end": [8, 16]},
  "resolution": "internal",
  "scope_id": "scope:src/app.tsx:function:App",
  "module_specifier": "../components/Button",
  "imported_name": "Button",
  "local_name": "Button",
  "is_type_only": false,
  "is_reexport": false,
  "import_kind": "named"
}
```

未解析 / 外部目标使用稳定伪节点：

```text
module:<specifier>
symbol:<fqn>
asset:<specifier>
```

## 9. 当前限制

- 单 `tsconfig.json`；
- project references、多 tsconfig、pnpm workspace boundary 暂不解析；
- `export =` / `import =` 部分支持，`export_equals` 在 `unsupported` 中；
- 动态 `import()` / `require()` 会被收集为引用，但标记为 `unsupported`；
- `.d.ts` 默认保留并标记 `is_declaration`；
- generated 文件默认保留并标记 `is_generated`；
- ts-morph 不随 Stitcher 分发。

## 10. AI 工作流

```text
1. stitcher map export --lang ts
2. 读 manifest，确认 profile = stitcher.map.typescript.v1
3. 用 SQL / JSONL / ts-morph 计算目标符号与引用
4. 自己写 apply.ts
5. tsc --noEmit + 测试 + diff
6. 修正
```

示例查询：

```sql
SELECT source_file_id, start_line, start_col, local_name, import_kind
FROM "references"
WHERE target_id = 'ts://src/mod.ts#OldHelper'
  AND resolution = 'internal';
```

```sql
SELECT id, kind, start_line, start_col
FROM scopes
WHERE file_id = 'file:src/app.ts';
```

> 示例只展示一种消费方式，不是稳定接口。

## 11. 测试

Node 单元测试：

```bash
node --test packages/stitcher-ts/src/stitcher/ts/node/test/*.test.mjs
```

带 ts-morph 的端到端测试：

```bash
STITCHER_TEST_TS_MORPH_FROM=/path/to/package.json \
  uv run pytest --no-cov -q packages/stitcher-ts/tests/integration
```

未设置该环境变量时，端到端测试会跳过。
