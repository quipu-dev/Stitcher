# ADR-012：JavaScript 支持复用 TS/JS family profile

## 状态

Accepted · 2026-12-05

## 背景

ADR-011 把 `stitcher-ts` 定义为 TypeScript 地图提供者，并采用
`stitcher.map.typescript.v1` profile。实际仓库中大量项目是纯 JavaScript、
JSX 或 TS/JS 混合项目，且经常没有 `tsconfig.json`。

JavaScript 与 TypeScript 共享同一套分析器（TypeScript Compiler /
`ts-morph`）：

- 都能解析 ESM `import` / `export`；
- 都能通过 `allowJs` 分析 `.js` / `.jsx` / `.mjs` / `.cjs`；
- 都能读取 JSDoc 类型；
- 都需要相同的 scopes、references、edges 与 SQLite 投影。

因此不需要为 JavaScript 重新写一个解析器，也不应该把同一个项目按文件扩展
拆成两张地图。

## 决策

### 1. 复用 `stitcher.map.typescript.v1`，视为 TS/JS family profile

不新增 `stitcher.map.javascript.v1`。manifest 用 `language` 区分：

- 纯 JS：`language: "javascript"`；
- 纯 TS 或混合：`language: "typescript"`。

`profile_options` 记录：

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

### 2. 没有 tsconfig 时使用合成配置

配置发现顺序：

1. 显式 `--tsconfig`（也可以是 `jsconfig.json`）；
2. 根 `tsconfig.json`；
3. 根 `jsconfig.json`；
4. 合成配置。

合成配置根据 `package.json` 的 `"type"` 选择 ESM 或 CommonJS，并启用
`allowJs`、`checkJs: false`、`noEmit`、`resolveJsonModule`、
`skipLibCheck`。文件发现不依赖 tsconfig include，而是遍历源码目录并排除
`node_modules` / `dist` / `build` / `coverage` 等。

### 3. 支持 `.mjs` / `.cjs` 与 CommonJS 语义

- `CODE_EXT` 包含 `.js`、`.jsx`、`.mjs`、`.cjs`；
- files 增加 `module_kind: "esm" | "commonjs" | null`；
- CJS module scope 加入隐式绑定：
  `require` / `module` / `exports` / `__filename` / `__dirname`；
- `require('./x')` 记为 `import_kind: "require"`、`edge_kind: "imports"`；
- 解构 require 为每个绑定生成导入引用；
- `module.exports` / `exports.foo` 生成 `exports` 引用与边；
- `exports = {...}` 标记 `unresolved`。

### 4. CLI 与 status

- `stitcher map export --lang js`；
- `stitcher status --lang js`；
- `auto` 检测：`tsconfig.json` → ts；`jsconfig.json` / `package.json` →
  js；`pyproject.toml` → python。

### 5. 不引入新解析器或 JS resolver

继续使用 `ts-morph` / TypeScript Compiler；不把 `ts-morph` 打进 Python
wheel；不提供 JS 重构 DSL 或 resolver。动态代码与无法解析的 alias 必须显式
标记。

## 后果

### 正面

- JS 项目无需 tsconfig 即可导出地图；
- TS/JS 混合项目保持一张地图，不按文件扩展拆分；
- 复用现有 scopes / references / edges / SQLite / 确定性逻辑；
- 新增 `.mjs` / `.cjs` 与 CommonJS 基本语义；
- AI 可以用同一套地图查询逻辑处理 TS 与 JS。

### 负面

- `profile` 名字仍是 `typescript`，文档需要明确它覆盖 JS family；
- JS 的符号身份弱于 TS：CJS、prototype、动态导出容易产生 `unresolved`；
- 合成配置的模块解析可能与真实 bundler 配置不一致；
- JSDoc 类型边暂未实现，`jsdoc_type_edges` 在 `unsupported` 中；
- bundler alias 未在 tsconfig 中声明时无法解析，`bundler_aliases` 在
  `unsupported` 中。

### 风险

- 无 tsconfig 时 `moduleResolution` / JSX / module kind 推断错误；
- `module.exports` 动态赋值与 prototype 模式覆盖不全；
- `.d.ts` 与 JS 同名符号产生重复；
- 大型 JS monorepo 的文件发现与内存占用。

## 备选方案

- **单独 `stitcher.map.javascript.v1`**：语义更干净，但混合项目会被拆成两张
  地图，字段与边大量重复。拒绝。
- **引入 acorn / espree / babel 新解析器**：失去 TypeScript 的模块解析、
  JSDoc、JSX 与作用域分析，且需要重新实现 scopes/references。拒绝。
- **要求 JS 项目必须提供 tsconfig**：dsh-plugins 等真实项目没有，会显著提高
  使用门槛。拒绝。

## 验收

1. `stitcher map export --lang js` 可用；
2. 无 tsconfig 的纯 JS 项目可导出；
3. 支持 `.js` / `.jsx` / `.mjs` / `.cjs`；
4. 支持 ESM 与 CommonJS 基本语义；
5. 地图包含 scopes / references / edges；
6. 两次导出除 `generated_at` 外字节级一致；
7. 无绝对路径、用户名、主机名；
8. AI 仅凭地图完成一次 JS rename / move；
9. 真实 JS monorepo（dsh-plugins 副本）smoke 通过；
10. 不新增 JS resolver / DSL。
