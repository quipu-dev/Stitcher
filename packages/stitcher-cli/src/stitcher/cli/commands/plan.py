from __future__ import annotations

from pathlib import Path
from typing import Optional

import typer

from stitcher.cli.factories import make_app
from stitcher.spec import PlanError, PlanOperation
from stitcher.workspace import WorkspaceNotFoundError

plan_app = typer.Typer(
    name="plan",
    help="[legacy] 把重构操作解析成 plan.json；新工作流请使用 `stitcher map export`。",
    no_args_is_help=True,
)

_LEGACY_NOTICE = (
    "[legacy] plan/scaffold 是兼容路径；AI 重构请使用 stitcher map export 生成地图。"
)


def _root_path(root: Optional[Path]) -> Path:
    return (root or Path.cwd()).expanduser().resolve()


def _create_app(root: Path):
    try:
        return make_app(root=root)
    except WorkspaceNotFoundError as exc:
        typer.secho(f"未找到工作区：{exc.start_path}", err=True, fg=typer.colors.RED)
        raise typer.Exit(code=1)


def _write_plan(plan, out: Optional[Path]) -> None:
    text = plan.to_json()
    if out is None:
        typer.echo(text)
        return
    target = out.expanduser()
    if not target.is_absolute():
        target = Path.cwd() / target
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")
    typer.echo(f"写入 {target}", err=True)


def _run_plan(operations: list[PlanOperation], out: Optional[Path], root: Path) -> None:
    typer.secho(_LEGACY_NOTICE, err=True, fg=typer.colors.YELLOW)
    app = _create_app(root)
    try:
        plan = app.run_plan(operations)
    except PlanError as exc:
        typer.secho(f"无法生成计划：{exc}", err=True, fg=typer.colors.RED)
        raise typer.Exit(code=1)
    _write_plan(plan, out)


@plan_app.command("rename")
def plan_rename(
    old: str = typer.Argument(..., help="旧符号 FQN，例如 pkg.mod.OldName。"),
    new: str = typer.Argument(..., help="新符号 FQN，例如 pkg.mod.NewName。"),
    out: Optional[Path] = typer.Option(
        None, "--out", "-o", help="写入 plan.json；省略时输出到 stdout。"
    ),
    root: Optional[Path] = typer.Option(
        None, "--root", "-r", help="项目根目录；默认为当前目录。"
    ),
) -> None:
    """解析一次符号重命名。"""
    _run_plan(
        [PlanOperation.rename_symbol(old, new)],
        out,
        _root_path(root),
    )


@plan_app.command("move")
def plan_move(
    src: str = typer.Argument(..., help="源文件路径（工作区相对）。"),
    dst: str = typer.Argument(..., help="目标文件路径（工作区相对）。"),
    out: Optional[Path] = typer.Option(
        None, "--out", "-o", help="写入 plan.json；省略时输出到 stdout。"
    ),
    root: Optional[Path] = typer.Option(
        None, "--root", "-r", help="项目根目录；默认为当前目录。"
    ),
) -> None:
    """解析一次文件移动及其导入更新。"""
    _run_plan(
        [PlanOperation.move_file(src, dst)],
        out,
        _root_path(root),
    )


def scaffold_command(
    plan: Path = typer.Argument(
        ..., exists=True, dir_okay=False, readable=True, help="plan.json 路径。"
    ),
    out_dir: Optional[Path] = typer.Option(
        None,
        "--out-dir",
        help="输出目录；省略时写入 scripts/refactor/<timestamp>_<name>/。",
    ),
    name: Optional[str] = typer.Option(
        None, "--name", help="默认输出目录名中的可读部分。"
    ),
    root: Optional[Path] = typer.Option(
        None, "--root", "-r", help="项目根目录；默认为当前目录。"
    ),
) -> None:
    """[legacy] 从 plan.json 生成可独立执行的脚本目录。"""
    typer.secho(_LEGACY_NOTICE, err=True, fg=typer.colors.YELLOW)
    app = _create_app(_root_path(root))
    try:
        target = app.run_scaffold(plan, out_dir=out_dir, name=name)
    except PlanError as exc:
        typer.secho(f"无法生成脚本：{exc}", err=True, fg=typer.colors.RED)
        raise typer.Exit(code=1)
    typer.echo(f"已生成 {target}", err=True)
