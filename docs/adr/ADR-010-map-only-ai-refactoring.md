# ADR-010：Stitcher 只提供地图，重构由 AI 完成

## 状态

Accepted · 2026-12-05

## 背景

P3 曾把重构能力做成两条路径：

1. `refactor apply`：执行 Python migration 脚本；
2. `plan` / `scaffold`：把意图解析成 `EditPlan`，再生成独立 `apply.py`。

两条路径都要求 Stitcher 维护一套“重构语义”：

- 给定 rename，计算编辑站点；
- 给定 move，计算 import 变化；
- 处理 alias、re-export、作用域、相对导入；
- 生成并维护 transformer。

这套语义无法覆盖所有 Python 情况：

- 动态导入、`getattr`、字符串注解；
- 框架魔法、生成代码；
- 条件导入、`TYPE_CHECKING` 分支；
- 同名遮蔽、复杂 re-export。

一个不完整的 resolver 比没有 resolver 更危险：它会给出“看起来精确”的错误范围，反而误导 AI。

同时，Agent 已经具备直接消费图数据、编写变换脚本、运行测试和自修正的能力。继续把 AI 限制在 Stitcher 定义的 DSL 里，是没有必要的。

## 决策

### 1. Stitcher 的产品边界是地图

Stitcher 只负责：

- 构建语义索引；
- 输出标准地图；
- 提供只读查询数据；
- 输出状态报告。

Stitcher **不再负责**：

- 计算某个重构意图的完整爆炸范围；
- 生成重构脚本；
- 维护 `resolve` / `plan` / `scaffold` 作为公共接口；
- 定义重构 DSL 或 config.py。

### 2. 重构由 AI 完成

AI 负责：

- 读地图；
- 用 SQL / networkx / 其他图算法计算爆炸范围；
- 自己编写 `apply.py` 或迁移脚本；
- 自己 dry-run、看 diff、跑测试、修正。

Stitcher 不替 AI 决定“怎么改”。

### 3. 地图必须是 resolution-complete 与 edit-complete

地图必须让 AI 仅凭数据就能判断：

- 引用的目标符号；
- import 的模块说明符；
- re-export / alias 链；
- 作用域与绑定；
- value / type 边；
- 引用的解析状态：`internal` / `external` / `unresolved` / `asset`；
- 编辑位置的精确 range；
- 文件内容哈希。

地图不需要直接给出“替换后的文本”；AI 可以读取源码后自行决定。

### 4. 标准地图格式

地图采用版本化格式：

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

`manifest.json` 至少包含：

- `schema`：`stitcher.map.v1`；
- `language`；
- `workspace`；
- `git`；
- `generated_at`；
- `tool_version`；
- `capabilities` / `unsupported`；
- `counts`；
- 各导出文件的路径。

约束：

1. 路径一律 workspace 相对 POSIX 路径；拒绝绝对路径与 `..`。
2. 节点 ID 使用稳定 SURI。
3. 数组顺序确定；同一输入两次运行字节级一致（`generated_at` 除外）。
4. 不输出主机绝对路径。
5. 不提供“重命名专用视图”；只提供通用表与查询原语。

### 5. 示例是非规范性的

可以在 `docs/` 下提供示例：

```text
docs/examples/rename_old_helper.py
```

但必须明确：

> 示例只展示一种消费方式，不是稳定接口，也不保证覆盖所有情况。

不新增 `stitcher example` 命令；示例不进入 CLI 表面。

### 6. 旧重构入口降级

`refactor apply` / `plan` / `scaffold` / `PlanResolver` 不再作为产品接口维护。

处理方式：

- 文档不再主推；
- 不再新增功能；
- 在下一个 major 中删除，或移动到 `legacy/`；
- 生成过的 `scripts/refactor/...` 不受影响。

`stitcher index build`、`stitcher status`、`stitcher map export` 保留。

## 后果

- Stitcher 产品面显著缩小，职责更单一。
- AI 获得最大自由度；正确性由 AI 的查询、脚本、测试与 diff 共同保证。
- 地图 schema 成为长期契约，必须版本化并做 golden test。
- 动态代码、未解析引用无法保证；地图必须显式标记，AI 需要自行判断。
- 旧 `plan/scaffold` 代码成为技术债，应在后续版本删除，避免“工具还在但没人维护”的误导。
- 文档从“重构 DSL / 命令”转为“地图 schema + 查询示例”。

## 备选方案

- **保留 `resolve`（B）**：安全性更高，但需要维护不完整的语义；错误范围会误导 AI。
- **config.py / TOML DSL**：把 AI 限制在 Stitcher 预想的操作里，表达能力不足。
- **继续生成完整脚本（C）**：正确性最高，但 Stitcher 承担了 AI 应负责的变换与维护。
- **只保留状态报告**：放弃重构场景，无法满足“地图能改代码”的目标。

## 验收

1. `stitcher map export` 能输出 `stitcher.map.v1`。
2. 地图 golden test 覆盖 files / symbols / references / scopes / edges。
3. 至少 2 次真实重构仅使用地图与 AI 编写的脚本完成，并通过测试。
4. 公共文档不再要求 AI 学习 `resolve` / `plan` / `scaffold`。
5. 旧入口有明确的 deprecation / removal 计划。
