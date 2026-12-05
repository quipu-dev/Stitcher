from pathlib import Path
from typing import Optional

import typer

from stitcher.cli.factories import make_app
from stitcher.cli.language import emit_warning, resolve_language
from stitcher.common.ui import ui
from stitcher.workspace import WorkspaceNotFoundError
from stitcher.workspace.utils import find_workspace_root


def index_build_command(
    root: Optional[Path] = typer.Option(
        None,
        "--root",
        "-r",
        help="项目根目录；默认为当前目录。",
    ),
    lang: str = typer.Option(
        "auto",
        "--lang",
        help="语言：auto / python / ts。",
    ),
) -> None:
    """增量构建或更新 Python 语义索引。"""
    root_path = (root or Path.cwd()).expanduser().resolve()
    if not root_path.is_dir():
        typer.secho(f"目录不存在：{root_path}", err=True, fg=typer.colors.RED)
        raise typer.Exit(code=2)

    try:
        workspace_root = find_workspace_root(root_path)
    except WorkspaceNotFoundError as exc:
        ui.error("error.workspace.not_found", path=exc.start_path)
        raise typer.Exit(code=1)

    resolution = resolve_language(workspace_root, lang)
    emit_warning(resolution)
    language = resolution.language
    if language in {"ts", "js"}:
        typer.secho(
            "TypeScript/JavaScript 工作区不支持 `stitcher index build`："
            "语义索引只覆盖 Python。请改用 `stitcher status` 或 "
            "`stitcher map export --lang ts`；混合仓库若只需 Python 索引，"
            "请加 `--lang python`。",
            err=True,
            fg=typer.colors.RED,
        )
        raise typer.Exit(code=1)

    if resolution.source_count == 0:
        typer.secho(
            "没有可索引的 Python 文件：请检查 --root 或 --lang；"
            "TypeScript 项目请使用 `stitcher status` 或 `stitcher map export`。",
            err=True,
            fg=typer.colors.RED,
        )
        raise typer.Exit(code=1)

    app_instance = make_app(root=workspace_root)
    app_instance.run_index_build()
