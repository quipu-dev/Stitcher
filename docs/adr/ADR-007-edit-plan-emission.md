# ADR-007：P3 用 EditPlan 冻结解析结果，生成零 Stitcher 依赖的脚本

## 状态

Partially superseded by ADR-010 · 2026-12-05

## 背景

ADR-006 确定了“Stitcher 解析、脚本执行”的方向，但没有定义：

- `EditPlan` 放在哪个包、包含哪些字段；
- 谁负责把 `rename_symbol` / `move_file` 解析成编辑站点；
- 生成的 `apply.py` 是内嵌 transformer，还是记录文本补丁；
- 生成物与 `stitcher refactor apply` 如何保持一致。

P3 的实现需要同时满足：可审查、可独立执行、不 import stitcher、默认 dry-run、内容哈希不一致即中止。

## 决策

### 1. EditPlan 是 core 的纯数据模型

`EditPlan` 放在 `stitcher.spec.plan`（`stitcher-core`），因为它是 Python 与未来 TypeScript 共用的输出契约。该模块只依赖标准库，不依赖 libcst、griffe 或 analysis。

字段：

```json
{
  "version": 1,
  "tool_version": "0.1.0",
  "generated_at": "ISO-8601",
  "workspace": "name",
  "git": {"commit": "short-sha", "dirty": false},
  "operations": [
    {"op": "rename_symbol", "old": "pkg.mod.Old", "new": "pkg.mod.New"},
    {"op": "move_file", "src": "pkg/old.py", "dst": "pkg/new.py"}
  ],
  "renames": {"pkg.mod.Old": "pkg.mod.New"},
  "files": [{"path": "pkg/mod.py", "content_hash": "sha256:..."}],
  "moves": [{"src": "pkg/old.py", "dst": "pkg/new.py", "content_hash": "sha256:..."}],
  "scaffolds": [{"path": "pkg/sub/__init__.py", "content": ""}],
  "sites": [
    {
      "file": "pkg/mod.py",
      "start": [12, 4],
      "end": [12, 9],
      "kind": "definition|reference|import",
      "old": "pkg.mod.Old",
      "new": "pkg.mod.New",
      "old_text": "Old",
      "content_hash": "sha256:..."
    }
  ]
}
```

规则：

1. `version` 是 schema 版本；破坏性变更升 major。
2. 路径一律工作区相对 POSIX 路径；拒绝绝对路径与 `..`。
3. 每个文件和每个 site 都带 `sha256` 内容哈希。
4. `sites` 冻结解析时刻的位置与文本，便于审查与失效检测。
5. 同一输入生成字节级稳定的 JSON（排序 + 固定缩进）。

### 2. 解析器复用现有语义层

`PlanResolver`（`stitcher-python` 的 `stitcher.refactor.planning`）把 `PlanOperation` 转成现有 `RenameSymbolOperation` / `MoveFileOperation`，收集 `RenameIntent` / `MoveFileIntent` / `ScaffoldIntent`，再用 `SemanticGraph.find_usages` 产出 sites。

这样做的结果：

- 不新增 Python 解析器；
- `move_file` 的模块与成员重命名、相对导入改绝对导入，与 `refactor apply` 完全一致；
- P3 只支持 `move_file` 与 `rename_symbol`；目录移动、命名空间重命名留到后续。

索引记录里符号定义处的零长度位置会被跳过；定义站点由 usage visitor 注册的 name 节点承担。`old_text` 与文件哈希共同证明站点仍然指向已审查的 token。

### 3. 生成物是四个源码文件

`ScaffoldEmitter`（`stitcher.refactor.emission`）生成：

```
scripts/refactor/<YYMMDD_HHMMSS>_<name>/
  README.md      计划、影响面、审查要点
  plan.json      冻结结果
  core.py        哈希校验、diff、读写、移动（纯标准库）
  apply.py       精简 libcst transformer（不 import stitcher）
```

`apply.py` 内嵌 `SymbolRenamerTransformer` 的等价实现，只依赖 `libcst` 与同目录 `core.py`。选择内嵌 transformer 而不是记录文本补丁，原因是：

- 与 `refactor apply` 使用同一套 CST 语义，结果可逐字节对比；
- 保留目标文件原有格式，不把整段源码写进 plan；
- 站点哈希 + `old_text` 已足以在失效时中止。

脚本行为：

1. 读取 `plan.json`，先校验版本、文件哈希、site 文本、目标文件不存在。
2. 默认 dry-run：打印 unified diff 与移动列表，不写文件。
3. `--apply` 才写编辑结果、创建 scaffold、移动文件。
4. 任意哈希不一致返回退出码 2，且不产生部分写入。

### 4. 明确排除 Stitcher 元数据

生成脚本不生成任何 Stitcher 元数据。文档子系统与 `stitcher.lock` 已由 ADR-008 移除；索引由下一次 `stitcher index build` 重建，而不是混入重构 diff。

### 5. CLI 入口

- `stitcher plan rename <old> <new> [--out plan.json]`
- `stitcher plan move <src> <dst> [--out plan.json]`
- `stitcher scaffold <plan.json> [--out-dir DIR] [--name NAME]`

`plan` 只读索引、不写工作树；`scaffold` 只写脚本目录。

### 6. 空配置回退到工作区发现

`Workspace(root, StitcherConfig())` 在没有任何 `scan_paths` / `peripheral_paths` 时回退到 `_discover_packages()`。否则只声明 uv workspace 的仓库（包括 Stitcher 自身）在 refactor 路径上会得到错误 FQN。

## 后果

- 重构产物可提交、可审查、可交给 AI 改写；执行不需要 Stitcher。
- 解析正确性仍由 Stitcher 负责；脚本只做机械变换。
- 两次真实 dogfood（重命名 `path_to_fqn`、移动 `lang/python/analysis/utils.py`）生成的 diff 与 `refactor apply` 逐字节一致，测试全绿。
- 生成物只包含代码编辑与文件移动；重构后重新索引即可。
- P4 可在同一 IR 上增加 TypeScript emitter 与目录移动。

## 备选方案

- **在 plan 中记录文本补丁**：执行更简单，但跨行节点与格式保持需要自己重写 libcst 的逻辑，且与 `refactor apply` 的语义容易分叉。
- **生成脚本 import Stitcher**：实现最省事，但违背 ADR-006 的零依赖与可审查目标。
- **在 Stitcher 内直接执行**：保留旧路径即可，不作为 P3 主路径。
