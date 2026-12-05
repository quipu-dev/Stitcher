from __future__ import annotations

from pathlib import Path
from typing import Optional

import typer

from stitcher.analysis.status import (
    analyze,
    snapshot_from_index,
    to_json,
    to_markdown,
)
from stitcher.cli.factories import make_app
from stitcher.cli.rendering import StderrRenderer
from stitcher.common.ui import ui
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


def status_command(
    output_format: str = typer.Option(
        "md",
        "--format",
        "-f",
        help="输出格式：md 或 json。",
    ),
    as_json: bool = typer.Option(
        False,
        "--json",
        help="等价于 --format json。",
    ),
    out: Optional[Path] = typer.Option(
        None,
        "--out",
        "-o",
        help="写入文件；省略时输出到 stdout。",
    ),
    include_tests: bool = typer.Option(
        False,
        "--include-tests",
        help="把测试文件与测试引用计入指标。",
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
    """分析代码库状态，输出 JSON 或 Markdown 报告。"""
    fmt = "json" if as_json else output_format.lower()
    if fmt not in {"md", "json"}:
        raise typer.BadParameter("--format 必须是 md 或 json")

    root_path = (root or Path.cwd()).expanduser().resolve()
    if not root_path.is_dir():
        typer.secho(f"目录不存在：{root_path}", err=True, fg=typer.colors.RED)
        raise typer.Exit(code=2)

    # Bus messages go to stderr; stdout is reserved for the report.
    ui.set_renderer(StderrRenderer())

    language = _resolve_language(root_path, lang)

    try:
        if language in {"ts", "js"}:
            snapshot = TypeScriptStatusService(
                root=root_path,
                tsconfig=tsconfig,
                ts_morph_from=ts_morph_from,
                language=language,
            ).snapshot(include_tests=include_tests)
        else:
            app = make_app(root=root_path)
            app.ensure_index_fresh()
            snapshot = snapshot_from_index(
                app.index_store, app.root_path, include_tests
            )
    except WorkspaceNotFoundError as exc:
        typer.secho(
            f"未找到工作区：{exc.start_path}", err=True, fg=typer.colors.RED
        )
        raise typer.Exit(code=1)
    except (FileNotFoundError, RuntimeError, TypeScriptStatusError) as exc:
        typer.secho(str(exc), err=True, fg=typer.colors.RED)
        raise typer.Exit(code=1)

    report = analyze(snapshot)
    text = to_json(report) if fmt == "json" else to_markdown(report)

    if out:
        out = out.expanduser()
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text + ("" if text.endswith("\n") else "\n"), encoding="utf-8")
        typer.echo(f"写入 {out}", err=True)
    else:
        typer.echo(text)
