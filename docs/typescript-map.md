# TypeScript / JavaScript 地图与 AI 重构指南

`stitcher-ts` 是 TypeScript / JavaScript 地图提供者，不是重构执行器。它把
tsconfig / jsconfig / 合成配置 + ts-morph 的解析结果导出为
`stitcher.map.v1` 信封 + `stitcher.map.typescript.v3` profile 的地图；
变换由 AI 使用 `ts-morph` / TypeScript Compiler API 完成。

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
    file_imports.jsonl
    impact_files.jsonl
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

`profile_options` 记录地图的输入范围与口径：

```json
{
  "config_source": "tsconfig | jsconfig | synthesized",
  "allow_js": true,
  "source_languages": ["typescript"],
  "module_resolution": "bundler",
  "tsconfig": "tsconfig.json",
  "base_url": null,
  "paths": {},
  "scope": {
    "source": "tsconfig",
    "include": ["src"],
    "exclude": [],
    "include_defaulted": false
  },
  "call_scope": "all",
  "call_coverage": {
    "rows": 8906,
    "internal": 3451,
    "external": 5445,
    "unresolved": 10,
    "glob": 7
  }
}
```

- `scope` 来自入口 tsconfig/jsconfig 的 `include` / `exclude`；合成配置时为
  `{"source": "synthesized", "include": ["."], "exclude": []}`。它回答
  “这张图覆盖了哪些文件”，`workspace` 本身不回答这个问题。
- `call_scope: "all"` 表示每个调用表达式都至少有一行记录；`call_coverage`
  按 `resolution` 给出计数。`rows` 只统计 `kind="call"`，不含 `glob`。

## 4. manifest

```json
{
  "schema": "stitcher.map.v1",
  "profile": "stitcher.map.typescript.v3",
  "language": "typescript",
  "workspace": ".",
  "workspace_info": {
    "package_manager": "pnpm",
    "build_backend": "vite",
    "language_version": ">=20",
    "test_framework": "vitest",
    "config_files": ["package.json", "tsconfig.json", "pnpm-lock.yaml"],
    "entrypoints": ["src/index.ts"],
    "detection": "declared"
  },
  "git": {"commit": "abc1234", "dirty": false},
  "generated_at": "2026-12-05T21:00:00+08:00",
  "tool_version": "0.4.0",
  "capabilities": [
    "references",
    "scopes",
    "imports",
    "reexports",
    "type_edges",
    "jsx",
    "glob_dependencies"
  ],
  "unsupported": [
    "dynamic_imports",
    "dynamic_require",
    "export_equals",
    "project_references",
    "jsdoc_type_edges",
    "bundler_aliases",
    "glob_expansion",
    "external_call_identity"
  ],
  "counts": {
    "files": 0,
    "symbols": 0,
    "references": 0,
    "scopes": 0,
    "edges": 0,
    "file_imports": 0,
    "impact_files": 0
  },
  "exports": {
    "files": "exports/files.jsonl",
    "symbols": "exports/symbols.jsonl",
    "references": "exports/references.jsonl",
    "scopes": "exports/scopes.jsonl",
    "edges": "exports/edges.jsonl",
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
    "fields": {"references.resolution": {"enum": {"internal": "...", "asset": "..."}}},
    "invariants": ["impact_files 仅由 references 与 file_imports 推导"]
  },
  "index": "index.sqlite",
  "profile_options": {}
}
```

`schema` 是稳定信封；`profile` 是 TypeScript payload 的独立版本。
`profile_options` 由 TypeScript profile 定义，其他语言不解释它。

`exports_meta` 是与 `exports` 等长的校验表：`bytes`、行数与
`sha256`（不含 `sha256:` 前缀）。文件被截断或混入其他版本时，消费方可
在第一行读取前就发现，而不是靠数行。

`capabilities` 只列实际产生数据的边与能力；`aliases` 不在列表中，因为 TS
profile 不生成 alias 节点或 `aliases` 边。

## 5. 共享约定

这些规则同时适用于 JSONL 与 SQLite 投影：

| 项 | 约定 |
|---|---|
| 路径 | workspace 相对 POSIX 路径，不含绝对路径、`..`、反斜杠 |
| 行 | 1-based |
| 列 | 0-based |
| range 终点 | 排他（`end` 指向最后一个字符之后） |
| `files.lines` | 内容行数，等于 Python 的 `len(text.splitlines())`；以换行结尾不会多出一行空行 |
| 名字切片 | `line[start_col:end_col] == 名字`（见第 8 节） |
| ID | 文件 / 符号 / scope 使用稳定 SURI 或等价稳定 ID |
| 排序 | 按路径、位置、ID 的码点序；两次导出除 `generated_at` 外逐字节一致 |

`range` 的行列基准在同一行记录里混用两种基准是刻意的，不是 bug：行与
编辑器一致，列与 TypeScript 的 `line[col]` 切片一致。消费方不要统一减一。

## 6. files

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
- `module_kind` 为 `esm` / `commonjs` / `null`：
  - `.mjs` / `.mts` -> `esm`；`.cjs` / `.cts` -> `commonjs`；
  - 其余 `.js` / `.jsx` / `.ts` / `.tsx` 取最近 `package.json` 的 `"type"`，
    缺省为 `commonjs`（Node 的默认值）；向上找不到 `package.json` 时为
    `null`。
- `lines` 是内容行数；它不等于 `bytes`，也不包含结尾换行后的空行。

## 7. symbols

```json
{
  "id": "ts://src/app.ts#run",
  "file_id": "file:src/app.ts",
  "name": "run",
  "kind": "function",
  "canonical_fqn": "src/app#run",
  "logical_path": "run",
  "range": {"start": [2, 9], "end": [2, 12]},
  "name_range": {"start": [2, 9], "end": [2, 12]},
  "declaration_range": {"start": [2, 0], "end": [5, 1]},
  "scope_id": "scope:src/app.ts:module",
  "exported": true,
  "is_default": false,
  "is_type_only": false,
  "visibility": "public",
  "is_ambient": false,
  "is_declared": false,
  "is_optional": false
}
```

- `name_range` 指向定义名本身；`declaration_range` 覆盖完整声明（含修饰符到声明体结束）；`range` 是 `name_range` 的兼容别名，已标记 deprecated；
- 构造器没有名字节点，其 `range` 指向 `constructor` 关键字（不是整个成员，
  也不是截断的 `cons`）；
- module 符号的 `range` 覆盖文件内容：`start` 为 `[1, 0]`，`end` 为最后一
  个内容行的行尾；
- `kind` 即声明种类（class / interface / type_alias / enum / function /
  variable / namespace / module / method / property / constructor / ...）；
- 声明合并与 overload 归并为一个逻辑符号；多于一个声明时附带
  `declarations: [{file_id, range}]`，SQLite 中投影为
  `symbols.declarations_json`；
- `visibility` 默认 `public`；

影响面由 `impact_files.jsonl`（SQLite 同名表）给出：`distance = 1` 表示文件内存在指向该符号的 internal reference，更大的 `distance` 沿 `file_imports` 反向传递（A 导入 B，B 受影响则 A 加一）。`file_imports` 是 `imports` / `reexports` 边的文件级投影。它是保守上界，不承诺符号级数据流精度。
- `is_ambient` 标记 `declare` / `.d.ts`；
- `is_declared` 标记仅声明实体（interface / type alias / ambient）。

## 8. references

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

- `kind`：
  - `import` / `require` / `dynamic_import` / `glob`：模块级依赖；
  - `call` / `instantiate`：调用与 `new`，包括外部与未解析目标；
  - `reference` / `type` / `heritage` / `jsx`：标识符与类型使用；
  - `export_clause`：本地导出子句，例如 `export { x }`、
    `export default expr`、CommonJS 的 `module.exports.x = ...`；
  - `reexport`：带模块说明符的 `export ... from` / `export * from`。
- `edge_kind`：图边类型；`export_clause` 与 `reexport` 都是 `exports`；
- `import_kind`：`named` / `default` / `namespace` / `type_only` /
  `side_effect` / `glob` / `require` / `dynamic`；
- `range` 覆盖被编辑的名字/表达式，而不是整个语句：
  - import/export 覆盖导入/导出名；`export { a as b } from './m'` 覆盖
    `a`，`imported_name=a`、`local_name=b`；
  - call 覆盖被调函数名（属性调用只覆盖属性名）；
  - `instantiate` 覆盖 `new` 的构造器名；
  - type 覆盖类型名；
  - heritage 覆盖类型表达式；
  - JSX 覆盖标签名，`imported_name` 与 `local_name` 都是标签名；
  - `glob` 覆盖模式字符串字面量（含引号）；
  - `reference` 覆盖其余普通标识符使用。
- `module_specifier_range` 覆盖模块说明符字符串（含引号），move 时用它
  重写 import/export 路径；
- `local_name` 是源码中的本地名字，用于区分 import alias。

### 8.1 调用图收录边界

`call_scope = "all"`：每个语法调用表达式都有一行，分为三类。

| 情况 | `resolution` | `target_id` | `target_fqn` |
|---|---|---|---|
| 解析到地图内符号 | `internal` | SURI | canonical FQN |
| 第三方 / 标准库 / 全局 | `external` | `null` | 调用表达式文本，如 `Math.max`、`Promise.resolve` |
| 无法解析（IIFE、`any` 上的方法等） | `unresolved` | `null` | `null` |

- 外部目标不是包限定身份：`external:useState` 不区分来自哪个库。需要
  库级区分时，用同一行的 `local_name` 结合 import 行自行限定；这也是
  `unsupported` 中 `external_call_identity` 的含义。
- `resolution = internal` 且 `target_id = null` 表示声明在项目内但未进入
  符号表（典型是解构出来的 `setX`）。它不是外部目标，也不应计入
  unresolved 健康度。
- `new Map<string, number>()`、`new Set()` 属于 `instantiate` +
  `resolution = external`。

### 8.2 `import.meta.glob`

`import.meta.glob(pattern[, options])` 与 `globEager` 产出一行
`kind = "glob"`：

```json
{
  "kind": "glob",
  "resolution": "pattern",
  "module_specifier": "../cards/*/index.tsx",
  "module_specifier_range": {"start": [159, 20], "end": [159, 46]},
  "import_kind": "glob",
  "edge_kind": "imports",
  "is_relative": true
}
```

- 首参是字符串、模板字符串或它们的数组；数组会展开为多行，每行一个
  模式；
- `resolution = "pattern"`：模式按定义无法解析为单个文件，不是解析失败；
- 只记录依赖站点，不展开匹配文件（`glob_expansion` 在 `unsupported`）。

### resolution

| 值 | 含义 |
|---|---|
| `internal` | 解析到地图内的符号 |
| `external` | 索引外模块（第三方 / 标准库 / 全局） |
| `unresolved` | 动态或无法解析 |
| `asset` | CSS / JSON / `?raw` 等资源 |
| `internal-not-loaded` | 属于内部项目，但目标未加载 |
| `pattern` | glob 模式；按定义不指向单个文件 |

## 9. scopes

```json
{
  "id": "scope:src/app.ts:function:run",
  "file_id": "file:src/app.ts",
  "parent_id": "scope:src/app.ts:module",
  "kind": "function",
  "name": "run",
  "logical_path": "run",
  "range": {"start": [12, 0], "end": [20, 1]},
  "id_kind": "named",
  "anchor_symbol_id": "ts://src/app.ts#run",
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
- 绑定到已索引符号时值为 SURI，否则为 `null`；
- `id_kind = "named"` 表示 scope 对应符号表中的声明，ID 以名字路径构成；
  `id_kind = "anonymous"` 表示 `<arrow>` / `<block>` / `<for>` / `<catch>`
  等合成 scope，ID 带序号。
- `anchor_symbol_id` 是最近的具名祖先符号（模块 scope 指向 module 符号）。
  跨提交比较时用它对齐，不要用匿名 scope 的序号。

稳定性分级：

| 层级 | 对象 | 跨提交稳定 |
|---|---|---|
| A | 文件、module 符号、具名符号、具名 scope | 是（改名/移动除外） |
| B | 具名 scope 内的 `id_kind="anonymous"` scope | 否，仅当 anchor 与序号都不变 |
| C | 同一父 scope 下插入匿名函数后的后续匿名 scope | 否 |

## 10. edges

核心边：

`contains`、`exports`、`imports`、`references`、`inherits`、`calls`、
`type_ref`。

TypeScript 扩展边：

`implements`、`jsx`。

- `exports` 是“导出面”：既包含声明导出的符号，也包含
  `export_clause` / `reexport` 行；
- `references.kind` 中的 `export_clause` / `reexport` 是“可编辑的导出
  位置”，两者不是同一张表的同义重复；
- re-export 不新增边类型；使用 `exports` + `is_reexport` +
  `module_specifier` 表达。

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
module:<specifier>        import / require / glob / external import
external:<callee text>    external call / instantiate
unresolved:<file>:<line>:<col>   无法解析的调用站点
symbol:<fqn>              已知 FQN 但无符号节点
asset:<specifier>         资源
```

## 11. JavaScript 语义

### 11.1 ESM

- `import` / `export` / `export *` / `export { X as Y }`；
- `import()` 动态导入会被收集，但标记在 `unsupported`；
- `import.meta` 不产生绑定；
- `import.meta.glob(...)` 产生 `glob` 引用（见 8.2）。

### 11.2 CommonJS

- `require('./x')` 记为 `kind: "require"`、`import_kind: "require"`、
  `edge_kind: "imports"`；
- `const { OldHelper } = require('./a')` 会为每个解构绑定生成导入引用；
- `module.exports = { OldHelper }`、`module.exports.foo = foo`、
  `exports.foo = foo` 会生成 `export_clause` 引用与 `exports` 边；
- `exports = {...}` 是无效导出，标记 `unresolved`；
- CJS module scope 会加入隐式绑定：
  `require` / `module` / `exports` / `__filename` / `__dirname`。

### 11.3 文件扩展

支持 `.js`、`.jsx`、`.mjs`、`.cjs`、`.ts`、`.tsx`、`.mts`、`.cts`。

### 11.4 限制

- JSDoc 类型引用暂未生成 `type_ref` 边，已在 `unsupported` 写
  `jsdoc_type_edges`；
- bundler alias（vite/webpack）未在 tsconfig 中声明时不会解析，已在
  `unsupported` 写 `bundler_aliases`；
- prototype 动态赋值、`Object.defineProperty(exports, ...)` 等模式可能
  标记为 `unresolved`。

## 12. 当前限制

- 单 `tsconfig.json`；
- project references、多 tsconfig、pnpm workspace boundary 暂不解析；
- `export =` / `import =` 部分支持，`export_equals` 在 `unsupported` 中；
- 动态 `import()` / 动态 `require()` 会被收集为引用，但标记为
  `unsupported`；静态 `require('./x')` 正常解析；
- glob 只记录模式站点，不展开文件；
- 外部调用只给名字级伪节点，不做包限定；
- `.d.ts` 默认保留并标记 `is_declaration`；
- generated 文件默认保留并标记 `is_generated`；
- ts-morph 不随 Stitcher 分发。

## 13. 与格式化器共存

地图默认写到 `.stitcher/map`，并在该目录写 `.gitignore`（内容
`*`），所以 `git status` 是干净的。但 Biome 等格式化器默认不读
`.gitignore`：

- 把 `.stitcher/**` 加入目标仓库 `biome.json` 的 `files.ignore`；
- 或把地图输出到仓库外，或加入对应工具的 ignore 配置。

`manifest.json` 使用 Python 的 2 空格 pretty-print，不同格式化器对短数组
的折叠规则不同；不要期望它逐字节符合某个仓库的格式化配置。CLI 在检测到
目标仓库有 `biome.json` 且未忽略 `.stitcher` 时会在 stderr 提示。

## 14. AI 工作流

```text
1. stitcher map export --lang ts
2. 读 manifest，确认 schema = stitcher.map.v1、
   profile = stitcher.map.typescript.v3、
   profile_options.scope 覆盖目标文件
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
-- 外部调用：按名字过滤，不要假设包限定
SELECT source_file_id, start_line, target_fqn
FROM "references"
WHERE kind = 'call' AND resolution = 'external'
ORDER BY target_fqn;
```

```sql
-- 卡片自动发现：registry 通过 glob 依赖卡片目录
SELECT source_file_id, module_specifier
FROM "references"
WHERE kind = 'glob';
```

```sql
SELECT id, kind, start_line, start_col, id_kind, anchor_symbol_id
FROM scopes
WHERE file_id = 'file:src/app.ts';
```

> 示例只展示一种消费方式，不是稳定接口。

## 15. 测试

Node 单元测试：

```bash
node --test packages/stitcher-ts/src/stitcher/ts/node/test/*.test.mjs
```

带 ts-morph 的端到端与语义夹具：

```bash
STITCHER_TEST_TS_MORPH_FROM=/path/to/package.json \
  uv run pytest --no-cov -q packages/stitcher-ts/tests
```

未设置该环境变量时，端到端测试会跳过。

`packages/stitcher-ts/tests/fixtures/ts-semantics/` 锁定以下回归：

1. 内部与外部的泛型调用都不丢；
2. `new Map<K, V>()` 产生 external instantiate；
3. `import.meta.glob` 的字符串与数组首参各产生 `glob` 行；
4. `as const` 不产生 type ref / unresolved；
5. 本地导出子句与 re-export 的 `kind`、range、`local_name` 不同义；
6. 副作用 import 的 `imported_name = null`；
7. call / type / JSX / heritage / instantiate 的 range 切片等于名字；
8. 构造器 range 等于 `constructor`；
9. `files.lines` 等于 `splitlines()`，module range 落在最后一行行尾；
10. `module_kind`、scope `id_kind` / `anchor_symbol_id` 正确；
11. manifest 的 `exports_meta` 校验和与真实文件一致；
12. 两次导出除 `generated_at` 外逐字节一致。
