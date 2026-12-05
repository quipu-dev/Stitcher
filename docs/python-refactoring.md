# Python 重构用户指南

本文说明如何使用 Stitcher 的 Python 重构能力：解析符号引用、生成可审查计划，并执行重命名或文件移动。

> 当前范围：**Python only**。TypeScript 目前只支持 `stitcher status`，不支持 `refactor` / `plan` / `scaffold`。

## 1. 两套工作流

Stitcher 提供两条互补的路径。

### A. 迁移脚本 + `refactor apply`

适合一次性重构、目录移动、需要人工确认的场景：

```text
migration.py -> stitcher refactor apply -> TransactionManager -> 磁盘
```

特点：

- 支持 `Rename`、`Move`、`MoveDir`；
- 默认预览，确认后写文件；
- 直接调用 Stitcher 的语义图谱与 CST 变换。

### B. `plan` + `scaffold` + 独立脚本

适合需要冻结解析结果、审查 diff、交给 AI 或后续执行的场景：

```text
stitcher plan ... -> plan.json -> stitcher scaffold -> apply.py / core.py
```

特点：

- `plan.json` 冻结操作、编辑站点与内容哈希；
- 生成的脚本**不 import Stitcher**；
- 默认 dry-run，`--apply` 才写文件；
- 支持 `rename_symbol` 与 `move_file`。

---

## 2. 前置条件

- 在 workspace 根目录执行（含 `pyproject.toml` / `.git`）；
- 已安装开发环境：

  ```bash
  uv sync --extra dev
  ```

- 索引由命令自动构建；也可以手动执行：

  ```bash
  stitcher index build
  ```

- 生成的 `apply.py` 需要目标环境安装 `libcst`（Stitcher 自身已依赖）。

建议在执行前确认工作区干净：

```bash
git status --short
```

---

## 3. 工作流 A：迁移脚本 + `refactor apply`

### 3.1 创建迁移脚本

```python
# migrations/001_rename_old_helper.py
from pathlib import Path

from stitcher.refactor.migration import MigrationSpec, Rename, Move, MoveDir


def upgrade(spec: MigrationSpec) -> None:
    spec.add(Rename("mypkg.core.OldHelper", "mypkg.core.NewHelper"))
    spec.add(Move(Path("mypkg/old.py"), Path("mypkg/new.py")))
    # 目录移动可选；plan/scaffold 暂不支持目录
    # spec.add(MoveDir(Path("mypkg/old_pkg"), Path("mypkg/new_pkg")))
```

脚本必须定义 `upgrade(spec)`。

### 3.2 预览

```bash
stitcher refactor apply migrations/001_rename_old_helper.py --dry-run
```

输出会列出计划中的 `[WRITE]` / `[MOVE]` / `[DELETE_DIR]` 操作，不写文件。

### 3.3 执行

```bash
stitcher refactor apply migrations/001_rename_old_helper.py
# 交互确认
# 或自动确认
stitcher refactor apply migrations/001_rename_old_helper.py --yes
```

### 3.4 操作类型

| API | 作用 |
|---|---|
| `Rename(old_fqn, new_fqn)` | 重命名符号，更新定义与所有引用 |
| `Move(src, dst)` | 移动文件，更新 import 与模块/成员 FQN |
| `MoveDir(src_dir, dst_dir)` | 移动目录，移动全部文件并更新导入 |

`MigrationSpec.add()` 返回自身，可以链式调用：

```python
spec.add(Rename("pkg.a.Old", "pkg.a.New")).add(
    Move(Path("pkg/a.py"), Path("pkg/b.py"))
)
```

批量重命名也可以：

```python
spec.add_map({
    "mypkg.core.OldHelper": "mypkg.core.NewHelper",
    "mypkg.core.old_func": "mypkg.core.new_func",
})
```

### 3.5 它会改什么

- 符号定义与所有引用；
- `from ... import ...` 的模块路径；
- 相对导入会改写成绝对导入；
- 移动文件时，目标目录缺失的 `__init__.py` 会被补齐；
- 目录移动会移动目录内所有文件，并删除源目录。

它**不会**改：

- `stitcher.lock`（已移除）；
- `.stitcher.yaml` sidecar（已移除）；
- 目标仓库的格式化结果（请自行运行 ruff / black / biome 等）。

---

## 4. 工作流 B：`plan` + `scaffold`

### 4.1 生成计划

符号重命名：

```bash
stitcher plan rename mypkg.core.OldHelper mypkg.core.NewHelper \
  --out .stitcher/plans/rename_old_helper.json
```

文件移动：

```bash
stitcher plan move mypkg/old.py mypkg/new.py \
  --out .stitcher/plans/move_old.json
```

省略 `--out` 时，`plan.json` 输出到 stdout：

```bash
stitcher plan rename mypkg.core.OldHelper mypkg.core.NewHelper > plan.json
```

从其他目录执行时使用 `--root`：

```bash
stitcher plan rename ... --root /path/to/workspace --out plan.json
```

### 4.2 计划内容

`plan.json` 是版本化 JSON：

```json
{
  "version": 1,
  "tool_version": "0.3.0",
  "generated_at": "2026-12-05T20:00:00+08:00",
  "workspace": "demo",
  "git": {"commit": "abc1234", "dirty": false},
  "operations": [
    {"op": "rename_symbol", "old": "mypkg.core.Old", "new": "mypkg.core.New"}
  ],
  "renames": {"mypkg.core.Old": "mypkg.core.New"},
  "files": [
    {"path": "mypkg/core.py", "content_hash": "sha256:..."}
  ],
  "moves": [],
  "scaffolds": [],
  "sites": [
    {
      "file": "mypkg/core.py",
      "start": [12, 4],
      "end": [12, 9],
      "kind": "definition",
      "old": "mypkg.core.Old",
      "new": "mypkg.core.New",
      "old_text": "Old",
      "content_hash": "sha256:..."
    }
  ]
}
```

字段说明：

| 字段 | 含义 |
|---|---|
| `version` | plan schema 版本 |
| `tool_version` | 生成该计划的 Stitcher 版本 |
| `workspace` | workspace 名称（不含主机路径） |
| `git` | 生成时的 commit / dirty 状态 |
| `operations` | 用户级操作 |
| `renames` | 展开后的 FQN 重命名映射 |
| `files` | 需要校验内容哈希的文件 |
| `moves` | 物理文件移动 |
| `scaffolds` | 需要新建的占位文件 |
| `sites` | 已解析的编辑站点 |

`sites[].start` / `end` 使用 libcst 位置：**1-based 行、0-based 列**，`end` 为排他边界。

### 4.3 生成独立脚本

```bash
stitcher scaffold .stitcher/plans/rename_old_helper.json \
  --out-dir scripts/refactor/rename_old_helper
```

省略 `--out-dir` 时默认写入：

```text
scripts/refactor/<YYMMDD_HHMMSS>_<name>/
```

产物：

```text
README.md      计划、影响面、审查要点
plan.json      冻结结果
core.py        哈希校验、diff、读写、移动（纯标准库）
apply.py       精简 libcst transformer（不 import Stitcher）
```

### 4.4 审查并执行

```bash
# dry-run：校验哈希、打印 diff、不写文件
python scripts/refactor/rename_old_helper/apply.py

# 真正写入
python scripts/refactor/rename_old_helper/apply.py --apply
```

其他选项：

```bash
python apply.py --plan other.json       # 指定 plan
python apply.py --root /path/to/workspace
python apply.py --quiet                 # 不打印 diff
```

### 4.5 安全行为

`apply.py` 在写入前会：

1. 校验 `plan.json` 的版本；
2. 校验所有 `files` 的 `sha256`；
3. 校验每个 `site` 的 `old_text` 仍然匹配；
4. 校验移动目标不存在；
5. 校验 scaffold 目标不存在。

任意一项失败都会中止，退出码为 `2`，不写文件。

---

## 5. 示例

### 5.1 重命名一个类

```bash
stitcher plan rename mypkg.core.OldHelper mypkg.core.NewHelper \
  --out .stitcher/plans/rename.json

stitcher scaffold .stitcher/plans/rename.json \
  --out-dir scripts/refactor/rename_old_helper

python scripts/refactor/rename_old_helper/apply.py
python scripts/refactor/rename_old_helper/apply.py --apply
```

### 5.2 移动文件并更新 import

```bash
stitcher plan move mypkg/old.py mypkg/new.py \
  --out .stitcher/plans/move.json

stitcher scaffold .stitcher/plans/move.json \
  --out-dir scripts/refactor/move_old

python scripts/refactor/move_old/apply.py --apply
```

### 5.3 迁移脚本同时做多件事

```python
from pathlib import Path

from stitcher.refactor.migration import MigrationSpec, Rename, Move


def upgrade(spec: MigrationSpec) -> None:
    spec.add(Rename("mypkg.core.OldHelper", "mypkg.core.NewHelper"))
    spec.add(Move(Path("mypkg/old.py"), Path("mypkg/new.py")))
```

```bash
stitcher refactor apply migration.py --dry-run
stitcher refactor apply migration.py --yes
```

---

## 6. 建议的审查流程

1. 确认工作区干净，或至少已提交当前修改。
2. 先 `--dry-run` / 默认 dry-run，查看 diff。
3. 检查：
   - 编辑站点是否是目标符号；
   - 是否有同名文本被误改；
   - 移动后的 import 是否仍然可解析；
   - 是否有意外的相对导入改写。
4. 执行 `--apply`。
5. 运行目标仓库的格式化工具。
6. 运行测试。
7. 合并后删除 `scripts/refactor/<...>/`。

---

## 7. 限制与已知行为

- **仅 Python**：TS 只支持 `status`。
- **`plan` / `scaffold` 仅支持 `rename_symbol` 与 `move_file`**；目录移动请使用 `refactor apply` + `MoveDir`。
- **相对导入会变成绝对导入**：这是当前 transformer 的既有行为。
- **不更新 Stitcher 元数据**：不生成 `stitcher.lock`，不修改 sidecar。
- **不自动格式化**：生成的脚本只做机械变换，格式化交给目标仓库。
- **索引是派生数据**：schema 变化时 `.stitcher/index` 会自动重建。
- **生成脚本需要 `libcst`**：目标环境需可 import `libcst`。
- **哈希校验是强约束**：计划生成后修改源文件会导致 `apply.py` 中止，需要重新生成 plan。

---

## 8. 故障排查

| 现象 | 原因 | 处理 |
|---|---|---|
| `no resolved sites for ...` | 索引过期或 FQN 错误 | `stitcher index build`，确认符号 FQN |
| `move destination already exists` | 目标文件已存在 | 换目标路径或先删除目标 |
| `aborting: plan no longer matches the working tree` | 源文件在 plan 生成后被修改 | 重新生成 plan 和脚本 |
| `stale site: ...` | 编辑站点文本已变化 | 重新生成 plan |
| `ModuleNotFoundError: libcst` | 目标环境未安装 libcst | `uv add libcst` 或 `pip install libcst` |
| `refactor apply` 没有操作 | FQN 未命中或索引未包含该文件 | 检查 `scan_paths` 与索引 |
| 生成脚本报语法错误 | 目标文件本身语法错误 | 先修复源文件 |

---

## 9. 相关文档

- [架构决策记录](adr/README.md)
- 项目 README：[../README.md](../README.md)
