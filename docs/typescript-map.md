# TypeScript / JavaScript 地图与 AI 重构指南

`stitcher-ts` 是 TypeScript / JavaScript 地图提供者，不是重构执行器。它把
tsconfig / jsconfig / 合成配置 + ts-morph 的解析结果导出为
`stitcher.map.v1` 地图；变换由 AI 使用 `ts-morph` / TypeScript Compiler
API 完成。

> 当前范围：单项目配置。项目引用、多 tsconfig、pnpm workspace package
> boundary 属于后续阶段，已在 `unsupported` 中声明。

## 1. 前置条件

- Node.js 20+；
- 目标仓库安装 `ts-morph`（Stitcher 不把它打进 Python wheel）；纯 JavaScript
  项目同样需要 `ts-morph`：

  ```bash
  pnpm add -D ts-morph
  ```

- 或通过 `--ts-morph-from <package.json>` / `STITCHER_TS_MORPH_FROM` 指向
  已包含 `ts-morph` 的 package.json。

## 2. 导出地图

```bash
# TypeScript
stitcher map export --lang ts \
  --root <ts-repo> \
  --out .stitcher/map \
  --tsconfig tsconfig.json \
  --format both

# JavaScript（可以没有 tsconfig）
stitcher map export --lang js \
  --root <js-repo> \
  --out .stitcher/map \
  --format both
```

选项：

- `--lang ts|js`：选择 TypeScript 或 JavaScript 分析模式；
- `--tsconfig`：入口 tsconfig / jsconfig；默认自动发现
  `tsconfig.json` / `jsconfig.json`，都没有时使用合成配置；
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

## 3. 配置发现

按顺序：

1. 显式 `--tsconfig`（也可以是 `jsconfig.json`）；
2. 项目根 `tsconfig.json`；
3. 项目根 `jsconfig.json`；
4. 都没有 -> 合成默认配置。

合成配置会根据 `package.json` 的 `"type"` 选择：

- `"module"` -> ESM，`moduleResolution: bundler`；
- 其他 / 无 -> CommonJS，`moduleResolution: node10`。

无论哪种模式都会启用 `allowJs`、`checkJs: false`、`noEmit`、
`resolveJsonModule`、`skipLibCheck`。

`profile_options` 会记录：

```json
{
  "config_source": "tsconfig | jsconfig | synthesized",
  "allow_js": true,
  "source_languages": ["javascript"],
  "module_resolution": "bundler",
  "tsconfig": null,
  "base_url": null,
  "paths": {}
}
```

## 4. manifest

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
    "dynamic_require",
    "export_equals",
    "project_references",
    "jsdoc_type_edges",
    "bundler_aliases"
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

## 5. files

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
  "is_generated": false,
  "module_kind": "esm"
}
```

- `module_fqn` 在 TypeScript profile 中是路径形态的模块标识；
- `is_declaration` 标记 `.d.ts`；
- `is_generated` 由 `@generated` / `DO NOT EDIT` 标记或生成目录/后缀判定；
- `package` 取最近的 `package.json` name；
- `module_kind` 为 `esm` / `commonjs` / `null`，由 `.mjs`、`.cjs` 或最近的
  `package.json` `"type"` 决定。

## 6. symbols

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

## 7. references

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

## 8. scopes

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

## 9. edges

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

## 10. JavaScript 语义

### 10.1 ESM

- `import` / `export` / `export *` / `export { X as Y }`；
- `import()` 动态导入会被收集，但标记在 `unsupported`；
- `import.meta` 不产生绑定。

### 10.2 CommonJS

- `require('./x')` 记为 `kind: "require"`、`import_kind: "require"`、
  `edge_kind: "imports"`；
- `const { OldHelper } = require('./a')` 会为每个解构绑定生成导入引用；
- `module.exports = { OldHelper }`、`module.exports.foo = foo`、
  `exports.foo = foo` 会生成 `exports` 引用与边；
- `exports = {...}` 是无效导出，标记 `unresolved`；
- CJS module scope 会加入隐式绑定：
  `require` / `module` / `exports` / `__filename` / `__dirname`。

### 10.3 文件扩展

支持 `.js`、`.jsx`、`.mjs`、`.cjs`、`.ts`、`.tsx`、`.mts`、`.cts`。

### 10.4 限制

- JSDoc 类型引用暂未生成 `type_ref` 边，已在 `unsupported` 写
  `jsdoc_type_edges`；
- bundler alias（vite/webpack）未在 tsconfig 中声明时不会解析，已在
  `unsupported` 写 `bundler_aliases`；
- prototype 动态赋值、`Object.defineProperty(exports, ...)` 等模式可能
  标记为 `unresolved`。

## 11. 当前限制

- 单 `tsconfig.json`；
- project references、多 tsconfig、pnpm workspace boundary 暂不解析；
- `export =` / `import =` 部分支持，`export_equals` 在 `unsupported` 中；
- 动态 `import()` / 动态 `require()` 会被收集为引用，但标记为
  `unsupported`；静态 `require('./x')` 正常解析；
- `.d.ts` 默认保留并标记 `is_declaration`；
- generated 文件默认保留并标记 `is_generated`；
- ts-morph 不随 Stitcher 分发。

## 12. AI 工作流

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

## 13. 测试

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
