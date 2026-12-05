from pathlib import Path
from typing import Optional

import typer

from stitcher.cli.factories import make_app
from stitcher.workspace import WorkspaceNotFoundError


def map_export_command(
    out: Optional[Path] = typer.Option(
        None,
        "--out",
        "-o",
        help="输出目录；默认为 .stitcher/map。",
    ),
    output_format: str = typer.Option(
        "both",
        "--format",
        "-f",
        help="导出格式：both、sqlite 或 jsonl。",
    ),
    root: Optional[Path] = typer.Option(
        None,
        "--root",
        "-r",
        help="项目根目录；默认为当前目录。",
    ),
) -> None:
    """把索引导出为 stitcher.map.v1 标准地图。"""
    fmt = output_format.lower()
    if fmt not in {"both", "sqlite", "jsonl"}:
        raise typer.BadParameter("--format 必须是 both、sqlite 或 jsonl")

    try:
        app_instance = make_app(root)
    except WorkspaceNotFoundError as e:
        typer.secho(f"未找到工作区：{e.start_path}", err=True, fg=typer.colors.RED)
        raise typer.Exit(code=1)

    target, manifest = app_instance.run_map_export(out, fmt)
    typer.echo(
        "files={files} symbols={symbols} references={references} "
        "scopes={scopes} edges={edges}".format(**manifest.counts),
        err=True,
    )
    typer.echo(str(target))
