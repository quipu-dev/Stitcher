from pathlib import Path
from typing import Optional

import typer

from stitcher.cli.factories import make_app
from stitcher.ts import TypeScriptStatusError, TypeScriptStatusService
from stitcher.workspace import WorkspaceNotFoundError


def _resolve_language(root: Path, requested: str) -> str:
    language = requested.lower()
    if language != "auto":
        aliases = {"ts": "ts", "typescript": "ts", "js": "js", "javascript": "js"}
        if language not in aliases and language != "python":
            raise typer.BadParameter("--lang 必须是 auto、python、ts 或 js")
        return aliases.get(language, language)
    if (root / "tsconfig.json").is_file():
        return "ts"
    if (root / "jsconfig.json").is_file() or (root / "package.json").is_file():
        if not (root / "pyproject.toml").is_file():
            return "js"
    has_pyproject = (root / "pyproject.toml").is_file()
    if has_pyproject:
        return "python"
    return "python"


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

    language = _resolve_language(root_path, lang)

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

    typer.echo(
        "files={files} symbols={symbols} references={references} "
        "scopes={scopes} edges={edges}".format(**manifest.counts),
        err=True,
    )
    typer.echo(str(target))
