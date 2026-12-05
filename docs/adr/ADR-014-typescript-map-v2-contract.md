# ADR-014：TypeScript 地图 v2 契约

## 状态

Accepted · 2026-12-05

## 背景

ADR-011 落地了 `stitcher.map.typescript.v1`：文件、符号、作用域、导入、
JSX 与类型图已经稳定，但 v1 的调用图只收录“解析到地图内符号”的调用，
外部调用（Preact hooks、`Math.*`、`new Map`）与 `import.meta.glob`
完全不落行。消费方看到的 registry 因此像是“不依赖任何卡片目录”。

v1 还留下了几处同名不同义与死字段：

- `references.kind="export"` 只收导出子句，`edges.kind="exports"` 收全量
  导出面；
- `symbols.alias_target_id`、`scope_bindings.target_fqn` 恒为 null，但
  `capabilities` 仍宣告 `aliases`；
- `files.module_kind` 对 `.ts/.tsx` 恒为 null，与文档相反；
- `files.lines` 把结尾换行计成额外一行，与 Python profile 的
  `splitlines()` 不一致；
- 匿名 scope 的 ID 带序号，跨提交 diff 会整体移位，却没有稳定性声明。

## 决策

### 1. profile 升到 `stitcher.map.typescript.v2`

信封 `stitcher.map.v1` 不变；TS payload 破坏性变更集中在 v2。Python
profile 继续独立演进。

### 2. 调用图收录全部调用表达式

- 每个 call / `new` 表达式至少一行；
- `resolution` 区分 `internal` / `external` / `unresolved`；
- 外部目标用 `external:<callee text>` 伪节点，`target_id` 为 null，
  `target_fqn` 为调用表达式文本；
- 未解析调用用 `unresolved:<file>:<line>:<col>` 伪节点，避免合并成
  `symbol:?`；
- `profile_options.call_scope = "all"`，`call_coverage` 给出按 resolution
  的计数；
- 外部目标只保证名字级身份，不做包限定，`external_call_identity` 写入
  `unsupported`。

`resolution="internal"` 且 `target_id=null` 表示“项目内声明未进符号表”
（例如解构出来的 setter），不是外部目标。

### 3. `import.meta.glob` 是一等依赖

- 新增 `references.kind="glob"`、`import_kind="glob"`；
- 首参支持字符串、模板字符串与数组，数组展开为多行；
- 新增 `resolution="pattern"`：模式按定义不指向单个文件，不是解析失败；
- 只记录站点，不展开文件；`glob_expansion` 写入 `unsupported`。

### 4. 导出语义拆分

- `references.kind`：
  - `export_clause`：本地导出子句（`export { x }`、`export default`、
    CommonJS 导出赋值）；
  - `reexport`：带模块说明符的 `export ... from` / `export * from`；
- `edges.kind="exports"` 仍表示导出面，包含声明导出与上述两类子句；
- 删除 `capabilities` 中的 `aliases`：TS profile 不生成 alias 节点或边。

### 5. 死字段清理

- 删除 `symbols.alias_target_id`（JSONL 与 SQLite）；
- 删除 `scope_bindings.target_fqn`；绑定目标只保留 `target_id`；
- 保留 `symbols.declarations_json`：声明合并时它承载
  `declarations`，不是死字段；
- 保留 `scopes.bindings_json`：它是 JSONL `bindings` 的 SQLite 投影，
  与 `scope_bindings` 的逐行投影并存，文档写明用途。

### 6. 行数与模块范围

- `files.lines = len(text.splitlines())`，与 Python profile 及编辑器一致；
- module 符号 range 为 `[1, 0]` 到最后一个内容行的行尾；
- 空文件 `lines = 0`，module range 为 `[1, 0]`–`[1, 0]`。

### 7. `module_kind`

- `.mjs` / `.mts` -> `esm`；`.cjs` / `.cts` -> `commonjs`；
- 其余按最近 `package.json` 的 `"type"`，缺省 `commonjs`；
- 向上找不到 `package.json` -> `null`。

### 8. scope 稳定性显式化

新增：

- `id_kind`：`named`（对应符号表声明）或 `anonymous`（`<arrow>` /
  `<block>` / `<for>` / `<catch>`）；
- `anchor_symbol_id`：最近的具名祖先符号，模块 scope 指向 module 符号。

不承诺匿名 scope 的序号跨提交稳定；文档给出 A/B/C 三级稳定性，消费者
应按 anchor 对齐。

### 9. manifest 可校验

- `exports_meta`：每个 JSONL 的 `path`、`rows`、`bytes`、`sha256`；
- `profile_options.scope`：`source`、`include`、`exclude`、
  `include_defaulted`，回答“这张图覆盖了哪些文件”。

### 10. 格式化器共存

地图 writer 不猜测目标格式化器。默认 `.stitcher/map/.gitignore` 处理
git；文档要求把 `.stitcher/**` 加入 Biome 等工具的 ignore。CLI 在检测到
目标仓库 `biome.json` 未忽略 `.stitcher` 时提示，不自动修改目标仓库。

## 后果

### 正面

- 调用图完整可解释：内部、外部、未解析各有明确落点；
- registry 等自动发现依赖对图可见；
- 两张 export 表同名不同义的问题消失；
- manifest 自带校验和与覆盖范围，截断和误读更早暴露；
- 跨 profile 的 `lines` 与行列约定一致。

### 负面

- references 行数约增加 50%（330 文件样例：10,559 -> 16,140），SQLite
  与 JSONL 体积相应增长；
- 外部调用按名字合并，跨库同名会合流；
- `references.kind` 改名与字段删除是破坏性变更，v1 消费者需要迁移；
- 匿名 scope 仍不保证跨提交稳定。

### 风险

- 外部调用让图更“吵”，消费者必须按 `resolution` 过滤；
- glob 模式可能与 bundler 的实际匹配规则不同（只记录声明，不解释）；
- `files.lines` 变更会改变依赖行数的快照；
- 解析器版本差异可能改变 external / unresolved 的分类。

## 备选方案

- **只记录内部调用，改名 `calls_internal`**：不改行为，但 hooks 与 glob
  继续不可见。拒绝。
- **把外部调用展开为包限定符号**：需要完整的模块解析与包名推导，超出
  地图提供者职责；本版只做名字级伪节点。拒绝。
- **保留 `references.kind="export"`，仅补文档**：同名不同义仍会误导
  消费者；v2 是改名的最佳窗口。拒绝。
- **为匿名 scope 生成内容哈希 ID**：编辑后仍会漂移，且哈希不稳定；
  改用 `anchor_symbol_id` 提供可对齐的稳定锚点。拒绝。

## 验收

1. `stitcher map export --lang ts` 输出 profile v2；
2. 330 文件样例仓库：调用行从 3,451 增至 8,906（internal 3,451 /
   external 5,445 / unresolved 10），glob 7 行；
3. `as const` 不再产生 unresolved；构造器 range 等于 `constructor`；
4. `files.lines` 与 `splitlines()` 330/330 一致；`module_kind` 330/330
   非 null；
5. 两次导出除 `generated_at` 外逐字节一致；
6. `exports_meta` 的 sha256 / bytes 与文件一致；
7. 回归夹具 `ts-semantics` 全部通过；
8. 重跑评测脚本，无 `target_id` 悬空、无哈希不一致。
