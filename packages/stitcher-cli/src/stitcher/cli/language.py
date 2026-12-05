"""Workspace language resolution shared by the CLI commands."""

from __future__ import annotations

import os
import subprocess
from dataclasses import dataclass
from pathlib import Path

import typer

_ALIASES = {"ts": "ts", "typescript": "ts", "js": "js", "javascript": "js"}

_SOURCE_SUFFIXES = {
    "python": {".py"},
    "typescript": {".ts", ".tsx", ".mts", ".cts"},
    "javascript": {".js", ".jsx", ".mjs", ".cjs"},
}

_DISPLAY_NAMES = {"python": "Python", "ts": "TypeScript", "js": "JavaScript"}

_SKIP_DIRS = {
    "node_modules",
    "__pycache__",
    "dist",
    "build",
    "coverage",
    ".venv",
}


@dataclass(frozen=True)
class LanguageResolution:
    """The language selected for a workspace plus any mixed-language warning."""

    language: str
    warning: str | None = None
    counts: dict[str, int] | None = None

    @property
    def source_count(self) -> int | None:
        """Number of source files in the selected family, or None if unknown."""
        if self.counts is None:
            return None
        if self.language == "python":
            return self.counts["python"]
        return self.counts["typescript"] + self.counts["javascript"]


def resolve_language(root: Path, requested: str) -> LanguageResolution:
    """Resolve the language of a workspace, preferring explicit configuration.

    A config at the workspace root is authoritative. Without one, the source
    files tracked by git decide; when both language families are present the
    Python report is produced with a warning instead of silently dropping the
    TypeScript/JavaScript side. A workspace with no source evidence is rejected
    rather than defaulting to Python.
    """
    language = requested.lower()
    if language != "auto":
        if language not in _ALIASES and language != "python":
            raise typer.BadParameter("--lang 必须是 auto、python、ts 或 js")
        resolved = _ALIASES.get(language, language)
        counts = _count_sources(_discover_paths(root))
        return LanguageResolution(resolved, _mixed_warning(resolved, counts), counts)

    counts = _count_sources(_discover_paths(root))
    if (root / "tsconfig.json").is_file():
        return LanguageResolution("ts", counts=counts)
    if (root / "jsconfig.json").is_file() or (root / "package.json").is_file():
        if not (root / "pyproject.toml").is_file():
            return LanguageResolution("js", counts=counts)
    if (root / "pyproject.toml").is_file():
        return LanguageResolution("python", counts=counts)

    python = counts["python"]
    script = counts["typescript"] + counts["javascript"]
    if python and not script:
        return LanguageResolution("python", counts=counts)
    if script and not python:
        return LanguageResolution(
            "ts" if counts["typescript"] else "js", counts=counts
        )
    if python and script:
        return LanguageResolution("python", _mixed_warning("python", counts), counts)
    raise typer.BadParameter(
        "无法判定工作区语言：未发现 Python 或 TypeScript/JavaScript 源文件。"
        "请使用 --lang 显式指定。"
    )


def display_name(language: str) -> str:
    """Return the user-facing name of a resolved language."""
    return _DISPLAY_NAMES.get(language, language)


def emit_warning(resolution: LanguageResolution) -> None:
    """Print a mixed-language warning to stderr, keeping stdout clean."""
    if resolution.warning:
        typer.secho(resolution.warning, err=True, fg=typer.colors.YELLOW)


def _mixed_warning(language: str, counts: dict[str, int]) -> str | None:
    python = counts["python"]
    script = counts["typescript"] + counts["javascript"]
    if language == "python":
        if not python or not script:
            return None
        return (
            f"检测到 {script} 个 TypeScript/JavaScript 文件；"
            f"本次报告仅覆盖 {python} 个 Python 文件，"
            "如需分析 TypeScript 请使用 --lang ts 或 --root 指定子项目。"
        )
    if not python:
        return None
    return (
        f"检测到 {python} 个 Python 文件；"
        "本次报告仅覆盖 TypeScript/JavaScript 文件，"
        "如需分析 Python 请使用 --lang python。"
    )


def _discover_paths(root: Path) -> list[str]:
    try:
        result = subprocess.run(
            [
                "git",
                "-C",
                str(root),
                "ls-files",
                "--cached",
                "--others",
                "--exclude-standard",
            ],
            capture_output=True,
            text=True,
            check=True,
        )
    except (OSError, subprocess.CalledProcessError):
        return _walk_paths(root)
    return [line.strip() for line in result.stdout.splitlines() if line.strip()]


def _walk_paths(root: Path) -> list[str]:
    paths: list[str] = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [
            name
            for name in dirnames
            if name not in _SKIP_DIRS and not name.startswith(".")
        ]
        for name in filenames:
            paths.append((Path(dirpath) / name).relative_to(root).as_posix())
    return paths


def _count_sources(paths: list[str]) -> dict[str, int]:
    counts = {family: 0 for family in _SOURCE_SUFFIXES}
    for path in paths:
        if path == ".stitcher" or path.startswith(".stitcher/"):
            continue
        suffix = Path(path).suffix.lower()
        for family, suffixes in _SOURCE_SUFFIXES.items():
            if suffix in suffixes:
                counts[family] += 1
                break
    return counts
