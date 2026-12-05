# ADR-011：TypeScript 地图提供者与组合式地图契约

## 状态

Accepted · 2026-12-05

## 背景

ADR-010 把 Stitcher 收敛为确定性的代码库地图引擎，Python 的
`stitcher.map.v1` 已经落地：manifest、SQLite、JSONL、scopes、edges、
resolution 与内容哈希都可用。

`stitcher-ts` 目前仍然只是 status 投影器：

- 把 tsconfig + ts-morph 的结果投影成 `StatusSnapshot`；
- 数据写在临时目录，读完即删；
- 没有持久化地图、scopes、edges、manifest 或 SQLite；
- `references` 虽已带模块说明符与 resolution，但没有形成稳定契约。

TypeScript 的 AI 驱动重构因此缺少与 Python 对等的地图。设计 TS 地图时，
需要先回答一个契约问题：**是否把所有语言的字段与边类型放进一个全局
`stitcher.map.v1` 超集？**

讨论结论：

1. AI 消费地图并不要求“所有语言共用一套查询逻辑”。AI 每次读取
   manifest、识别语言、按该语言的字段说明现场写查询，格式差异只增加
   认知与复用成本，不会使重构不可行。
2. 真正影响 AI 的是信息是否完整、语义是否明确、单张地图内部是否可
   join，以及未解析状态是否显式。
3. 全局超集会随语言和特性增加而无界膨胀，导致字段全可选、校验失效、
   版本耦合，并掩盖“同名不同义”。
4. TypeScript 的模块解析、符号身份、作用域、JSX、动态导入等语义，
   无法被 Python profile 的字段无损覆盖。

## 决策

### 1. `stitcher.map.v1` 是稳定信封，不是 payload 超集

信封只描述“这是一张什么地图”：

- `schema`：`stitcher.map.v1`；
- `profile`：语言 payload 的独立版本，例如
  `stitcher.map.python.v1`、`stitcher.map.typescript.v1`；
- `language`、`workspace`、`git`、`generated_at`、`tool_version`；
- `capabilities`、`unsupported`、`counts`、`exports`、`index`；
- 可选的 `profile_options`，其结构由 profile 定义。

信封版本变化很少；profile 独立演进。manifest 不维护全局字段并集，也不
维护全局 `edge_kind` 大枚举。

### 2. 语言 profile 由共享 fragments 组合

把语义真正相同的结构抽成 fragments：

- `range`：1-based line、0-based column、end 排他；
- `file`：id、path、language、content_hash、bytes、lines、is_test；
- `symbol`：id、file_id、name、kind、range、scope_id、exported、
  is_type_only、alias_target_id；
- `reference`：source_file_id、target_id、target_fqn、kind、edge_kind、
  range、resolution、scope_id、module_specifier、imported_name、
  local_name、is_type_only、is_relative；
- `scope`：id、file_id、parent_id、kind、range、bindings；
- `edge`：source、target、kind、range、resolution、scope_id 与导入元数据。

每个语言 profile 用组合方式引用 fragments，再添加语言特有字段。profile
是独立、自洽、可单独校验的契约，不要求是某个全局 union 的子集。

### 3. 共享协议不变量，不共享 payload 语义

以下内容必须跨语言一致，否则 AI 会在基础语义上犯错：

- 路径：workspace 相对 POSIX 路径，拒绝绝对路径、`..` 与反斜杠；
- range：行从 1 开始、列从 0 开始、end 排他；
- resolution：`internal` / `external` / `unresolved` / `asset` /
  `internal-not-loaded`；
- 文件内容：`sha256:<hex>`；
- 节点 ID：稳定 SURI 或等价稳定 ID；
- 输出：确定性排序，两次导出除 `generated_at` 外字节级一致；
- manifest 信封字段。

以下内容属于 profile，不强制跨语言统一：

- `kind` 的具体取值；
- 语言特有的文件/符号/引用字段；
- profile 扩展边（例如 TS 的 `implements`、`jsx`）；
- `profile_options`。

### 4. 契约层独立自洽优先，实现层可共享

“独立自洽优于 DRY”适用于 payload 契约，不适用于协议原语和实现工具：

- 每种语言的地图必须能独立验证、独立消费；
- 不为 DRY 强行合并语义不同的字段；
- 同名必须同义，不同义必须改名；
- writer、validator、路径安全、排序等实现可以共享，但必须按 profile
  参数化，不能做成“union writer”。

共享 writer 的价值是降低维护成本、保证确定性与路径安全，**不是 AI 消费
地图的前置条件**。

### 5. `stitcher-ts` 升级为地图提供者

- Node 侧抽取共享 `collect.mjs`：project → files / symbols / references /
  scopes / edges；
- `status.mjs` 与 `map.mjs` 是 collect 的两个投影，避免解析逻辑漂移；
- `map.mjs` 输出 JSONL；
- Python 侧 `TypeScriptStatusService` 增加 `export_map()`，复用共享
  writer 生成 manifest 与 SQLite；
- `status` 继续可用，并改为复用 `collect.mjs`；
- CLI 增加 `stitcher map export --lang ts`，支持 `--tsconfig`、
  `--ts-morph-from`、`--format` 与 `--root`。

### 6. 边词汇表采用“核心边 + profile 扩展”

核心边（跨语言语义稳定）：

`contains`、`exports`、`imports`、`references`、`aliases`、`inherits`、
`calls`、`type_ref`。

profile 扩展边：

- TypeScript：`implements`、`jsx`、`reexports`；
- 其他语言按需添加。

`capabilities` 声明本 map 实际支持的能力；禁止在信封里维护所有语言的
边类型并集。

### 7. TS 地图必须显式声明能力与缺口

TS map 至少声明：

```json
{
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
  ]
}
```

Phase 1 只支持单 `tsconfig.json`；project references、多 tsconfig 与
pnpm workspace 在后续阶段扩展。

### 8. 跨语言 join 是可选消费层能力

如果未来需要同时查询 Python 与 TS 地图，应提供薄的消费者适配器，把各
profile 归一化成内存模型；不要为了 join 把 symbol/edge payload 统一成
一个全局 schema。

## 后果

### 正面

- 地图契约按语言独立演进，新增语言只需新增 profile，不扩大全局 union；
- 每个 profile 可以做强校验，字段缺失/拼写错误能尽早发现；
- 避免“同名不同义”和虚假互操作；
- AI 只需读取当前 profile，不需要理解所有语言的字段并集；
- 共享协议原语保证 range、resolution、hash、路径与确定性一致；
- `status` 与 `map` 共享 collect，减少解析漂移。

### 负面

- 需要维护 envelope、fragments 与多个 profile 的 schema 文档；
- validator 需要按 `profile` 分发，不能只用一个全局 schema；
- profile 之间可能重复定义相似字段，需要用 fragments 控制；
- 需要命名规范与 review 约束，防止 profile 随意分化；
- 共享 writer 需要按 profile 参数化，设计成本高于单一 writer。

### 风险

- profile 蔓延与命名不一致；
- TS 符号身份（声明合并、overload、type/value 双命名空间）处理不完整；
- scope 语义（`var` 提升、块级作用域）实现过浅会误导 AI；
- 大仓库性能与内存；
- `.d.ts`、generated 文件、project references 的默认策略不清晰；
- 确定性排序若使用 `localeCompare` 会随环境变化；
- `tsconfig`、`baseUrl`、`paths` 等字段可能泄露主机路径。

### 迁移

1. 定义 envelope、fragments 与 Python/TypeScript profile；
2. 把 Python map 导出改为 envelope + profile 结构（行为不变）；
3. 抽取 Node 共享 `collect.mjs`；
4. 实现 TS map 的 files / symbols / references；
5. 补 scopes 与 edges，生成 SQLite；
6. 用地图完成一次 TS rename 与一次 move 的 AI dogfood；
7. 更新文档，`status` 复用 collect，旧路径不新增功能。

## 备选方案

- **全局 superset**：实现简单、消费者只需一套字段；但会随语言增长而
  膨胀、弱化校验、诱发同名不同义。拒绝。
- **完全独立的 map 格式，无共享协议**：最大化语言自由；但 range、
  resolution、hash、路径规则不一致会增加 AI 认知成本并引入基础错误。
  拒绝。
- **继续只做 status**：无法支撑 TS 的 AI 重构。拒绝。
- **单一通用 map，字段全部 optional**：看似兼容，实际是虚假互操作，
  错误会推迟到消费阶段。拒绝。

## 验收

1. `stitcher map export --lang ts` 可用；
2. 输出 manifest（含 `profile`、`capabilities`、`unsupported`）+
   JSONL + SQLite；
3. 地图包含 files / symbols / references / scopes / edges；
4. 每条引用带 import metadata 与五种 resolution 之一；
5. 两次导出除 `generated_at` 外字节级一致；
6. 无绝对路径、用户名、主机名；
7. 单张地图内部 ID 可 join，无悬空 target；
8. AI 仅凭地图完成一次跨文件 rename 与一次 move，`tsc --noEmit` 与测试
   通过；
9. `status` 与 map 共享 `collect.mjs`；
10. 不新增 TS resolver、plan、scaffold 或重构 DSL。
