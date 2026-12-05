"""Emit an independent refactor script directory from an :class:`EditPlan`."""

from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path
from typing import List, Optional
from zoneinfo import ZoneInfo

from stitcher.spec import EditPlan

from .templates import APPLY_TEMPLATE, CORE_TEMPLATE

_DEFAULT_PARENT = Path("scripts") / "refactor"


def _short(fqn: str) -> str:
    return fqn.rsplit(".", 1)[-1]


def _slug_text(raw: str) -> str:
    return re.sub(r"[^A-Za-z0-9_]+", "_", raw).strip("_") or "refactor"


def _slug(plan: EditPlan) -> str:
    parts: List[str] = []
    for operation in plan.operations:
        if operation.op == "rename_symbol":
            parts.append(
                f"rename_{_short(operation.old or '')}_to_{_short(operation.new or '')}"
            )
        else:
            parts.append(
                f"move_{Path(operation.src or '').stem}_to_"
                f"{Path(operation.dst or '').stem}"
            )
    return _slug_text("_and_".join(parts))


class ScaffoldEmitter:
    """Write ``README.md`` / ``plan.json`` / ``core.py`` / ``apply.py``."""

    def __init__(self, plan: EditPlan):
        self.plan = plan

    def default_directory_name(self, name: Optional[str] = None) -> str:
        stamp = datetime.now(ZoneInfo("Asia/Shanghai")).strftime("%y%m%d_%H%M%S")
        slug = _slug(self.plan) if name is None else _slug_text(name)
        return f"{stamp}_{slug}"

    def default_directory(
        self, workspace_root: Path, name: Optional[str] = None
    ) -> Path:
        return workspace_root / _DEFAULT_PARENT / self.default_directory_name(name=name)

    def emit(self, out_dir: Path, workspace_root: Optional[Path] = None) -> List[Path]:
        out_dir.mkdir(parents=True, exist_ok=True)
        self.plan.validate()

        display_dir = self._display_dir(out_dir, workspace_root)
        files = {
            "README.md": self._render_readme(display_dir),
            "plan.json": self.plan.to_json(),
            "core.py": CORE_TEMPLATE,
            "apply.py": APPLY_TEMPLATE,
        }

        written: List[Path] = []
        for name, content in files.items():
            target = out_dir / name
            target.write_text(content, encoding="utf-8")
            written.append(target)
        (out_dir / "apply.py").chmod(0o755)
        return written

    # -- rendering ---------------------------------------------------------

    @staticmethod
    def _display_dir(out_dir: Path, workspace_root: Optional[Path]) -> str:
        if workspace_root is not None:
            try:
                return (
                    out_dir.resolve().relative_to(workspace_root.resolve()).as_posix()
                )
            except ValueError:
                pass
        return out_dir.name

    def _render_readme(self, display_dir: str) -> str:
        plan = self.plan
        git_state = (
            "dirty"
            if plan.git_dirty
            else "clean"
            if plan.git_dirty is False
            else "unknown"
        )
        lines: List[str] = [
            f"# 重构脚本：{_slug(plan)}",
            "",
            "本目录由 Stitcher 生成，是源码分发的重构产物。",
            "Stitcher 只负责解析；这里只做机械变换。执行前请先审查，",
            "必要时直接修改 `plan.json` 或 `apply.py`。",
            "",
            "## 元数据",
            "",
            "| 项 | 值 |",
            "|---|---|",
            f"| 生成时间 | `{plan.generated_at}` |",
            f"| 工具版本 | `{plan.tool_version}` |",
            f"| 工作区 | `{plan.workspace}` |",
            f"| Git | `{plan.git_commit or 'unknown'}`（{git_state}） |",
            f"| 计划版本 | `{plan.version}` |",
            "",
            "## 操作",
            "",
        ]

        for operation in plan.operations:
            if operation.op == "rename_symbol":
                lines.append(
                    f"- `rename_symbol`：`{operation.old}` → `{operation.new}`"
                )
            else:
                lines.append(f"- `move_file`：`{operation.src}` → `{operation.dst}`")

        lines.extend(
            [
                "",
                "## 影响面",
                "",
                f"- 编辑文件：{len({site.file for site in plan.sites})}",
                f"- 编辑站点：{len(plan.sites)}",
                f"- 文件移动：{len(plan.moves)}",
                f"- 新建占位文件：{len(plan.scaffolds)}",
                "",
            ]
        )

        if plan.sites:
            lines.extend(
                [
                    "### 编辑站点",
                    "",
                    "| 文件 | 行 | 类型 | 旧符号 | 新符号 |",
                    "|---|---|---|---|---|",
                ]
            )
            for site in plan.sites:
                lines.append(
                    f"| `{site.file}` | {site.start[0]} | {site.kind} | "
                    f"`{site.old}` | `{site.new}` |"
                )
            lines.append("")

        if plan.moves:
            lines.extend(
                [
                    "### 文件移动",
                    "",
                    "| 源 | 目标 |",
                    "|---|---|",
                ]
            )
            for move in plan.moves:
                lines.append(f"| `{move.src}` | `{move.dst}` |")
            lines.append("")

        if plan.scaffolds:
            lines.extend(
                [
                    "### 新建文件",
                    "",
                ]
            )
            for scaffold in plan.scaffolds:
                lines.append(f"- `{scaffold.path}`")
            lines.append("")

        lines.extend(
            [
                "## 审查要点",
                "",
                "- [ ] 编辑站点都是目标符号，没有误改同名文本。",
                "- [ ] 移动文件后，导入仍然可解析；相对导入允许被改写为绝对导入。",
                "- [ ] 本计划只包含代码编辑与文件移动，不生成任何 Stitcher 元数据。",
                "- [ ] 先 dry-run 并检查 diff，再执行 `--apply`。",
                "- [ ] 执行后运行目标仓库自己的格式化工具与测试。",
                "- [ ] 合并后删除本目录。",
                "",
                "## 使用",
                "",
                "```bash",
                "# 默认 dry-run：校验哈希、打印 diff、不写文件",
                f"python {display_dir}/apply.py",
                "",
                "# 真正写入",
                f"python {display_dir}/apply.py --apply",
                "",
                "# 从其他目录执行时指定仓库根",
                f"python {display_dir}/apply.py --root <workspace> --apply",
                "```",
                "",
                "## 哈希清单",
                "",
                "| 文件 | sha256 |",
                "|---|---|",
            ]
        )
        for item in plan.files:
            lines.append(f"| `{item.path}` | `{item.content_hash}` |")
        lines.append("")
        return "\n".join(lines)


__all__ = ["ScaffoldEmitter"]
