from pathlib import Path
from typing import Optional

import typer

from stitcher.cli.factories import make_app
from stitcher.cli.language import display_name, emit_warning, resolve_language
from stitcher.ts import TypeScriptStatusError, TypeScriptStatusService
from stitcher.workspace import WorkspaceNotFoundError


def _warn_formatter_ignore(root: Path) -> None:
    """Warn when a target formatter would rewrite the generated map.

    The map writer cannot know every formatter configuration.  Biome (and
    similar tools) do not read ``.gitignore`` by default, so the generated
    ``manifest.json`` would be reformatted on the next ``pnpm verify``.
    """
    config = root / "biome.json"
    if not config.is_file():
        return
    try:
        text = config.read_text(encoding="utf-8")
    except OSError:
        return
    if ".stitcher" in text:
        return
    typer.secho(
        "提示：目标仓库的 biome.json 未忽略 .stitcher/**；地图文件可能被格式化器重写。"
        "建议把 .stitcher/** 加入 files.ignore。",
        err=True,
        fg=typer.colors.YELLOW,
    )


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
    lang: str = typer.Option(
        "auto",
        "--lang",
        help="语言：auto / python / ts。",
    ),
    root: Optional[Path] = typer.Option(
        None,
        "--root",
        "-r",
        help="项目根目录；默认为当前目录。",
    ),
    tsconfig: Optional[Path] = typer.Option(
        None,
        "--tsconfig",
        help="TypeScript 项目配置；默认自动发现 tsconfig.json / jsconfig.json。",
    ),
    ts_morph_from: Optional[Path] = typer.Option(
        None,
        "--ts-morph-from",
        help="包含 ts-morph 的 package.json；默认从目标仓库自动发现。",
    ),
) -> None:
    """把索引导出为 stitcher.map.v1 标准地图。"""
    fmt = output_format.lower()
    if fmt not in {"both", "sqlite", "jsonl"}:
        raise typer.BadParameter("--format 必须是 both、sqlite 或 jsonl")

    root_path = (root or Path.cwd()).expanduser().resolve()
    if not root_path.is_dir():
        typer.secho(f"目录不存在：{root_path}", err=True, fg=typer.colors.RED)
        raise typer.Exit(code=2)

    resolution = resolve_language(root_path, lang)
    emit_warning(resolution)
    language = resolution.language
    if resolution.source_count == 0:
        typer.secho(
            f"没有可导出的 {display_name(language)} 文件："
            "请检查 --lang、--root，或改用其他语言。",
            err=True,
            fg=typer.colors.RED,
        )
        raise typer.Exit(code=1)

    try:
        if language in {"ts", "js"}:
            target, manifest = TypeScriptStatusService(
                root=root_path,
                tsconfig=tsconfig,
                ts_morph_from=ts_morph_from,
                language=language,
            ).export_map(out, fmt)
        else:
            app_instance = make_app(root_path)
            target, manifest = app_instance.run_map_export(out, fmt)
    except WorkspaceNotFoundError as exc:
        typer.secho(
            f"未找到工作区：{exc.start_path}", err=True, fg=typer.colors.RED
        )
        raise typer.Exit(code=1)
    except (FileNotFoundError, RuntimeError, TypeScriptStatusError) as exc:
        typer.secho(str(exc), err=True, fg=typer.colors.RED)
        raise typer.Exit(code=1)
    except ValueError as exc:
        typer.secho(str(exc), err=True, fg=typer.colors.RED)
        raise typer.Exit(code=1)

    if manifest.counts.get("files", 0) == 0:
        display = display_name(language)
        typer.secho(
            f"没有可导出的 {display} 文件：请检查 --lang、--root，或改用其他语言。",
            err=True,
            fg=typer.colors.RED,
        )
        raise typer.Exit(code=1)

    if language in {"ts", "js"}:
        _warn_formatter_ignore(root_path)

    typer.echo(
        "files={files} symbols={symbols} references={references} "
        "scopes={scopes} edges={edges}".format(**manifest.counts),
        err=True,
    )
    typer.echo(str(target))
