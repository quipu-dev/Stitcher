from __future__ import annotations

import tempfile
from pathlib import Path
from typing import Optional

import typer

from stitcher.analysis.status import (
    analyze,
    resolve_ts_script,
    run_ts_spike,
    snapshot_from_index,
    snapshot_from_ts_dir,
    to_json,
    to_markdown,
)
from stitcher.cli.factories import make_app
from stitcher.cli.rendering import StderrRenderer
from stitcher.common.bus import bus
from stitcher.workspace import WorkspaceNotFoundError


def _resolve_language(root: Path, requested: str) -> str:
    language = requested.lower()
    if language != "auto":
        if language not in {"python", "ts"}:
            raise typer.BadParameter("--lang 必须是 auto、python 或 ts")
        return language

    has_tsconfig = (root / "tsconfig.json").is_file()
    has_pyproject = (root / "pyproject.toml").is_file()
    if has_tsconfig and not has_pyproject:
        return "ts"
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
    ts_script: Optional[Path] = typer.Option(
        None,
        "--ts-script",
        help="TS spike 脚本路径；默认读取 STITCHER_TS_SPIKE。",
    ),
    ts_morph_from: Optional[Path] = typer.Option(
        None,
        "--ts-morph-from",
        help="能解析 ts-morph 的 package.json；默认读取 TS_MORPH_FROM。",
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
    bus.set_renderer(StderrRenderer())

    language = _resolve_language(root_path, lang)

    try:
        if language == "ts":
            script = resolve_ts_script(ts_script)
            with tempfile.TemporaryDirectory(prefix="stitcher-ts-") as tmp:
                out_dir = Path(tmp)
                run_ts_spike(root_path, script, out_dir, ts_morph_from)
                snapshot = snapshot_from_ts_dir(out_dir, root_path, include_tests)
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
    except (FileNotFoundError, RuntimeError) as exc:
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
