import json
from pathlib import Path

from typer.testing import CliRunner

from stitcher.cli.main import app

runner = CliRunner()


def _write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def test_status_rejects_workspace_without_sources(tmp_path, monkeypatch):
    (tmp_path / ".git").mkdir()
    _write(tmp_path / "README.md", "docs\n")
    monkeypatch.chdir(tmp_path)

    result = runner.invoke(app, ["status"])

    assert result.exit_code == 2
    assert "无法判定工作区语言" in result.output
    assert result.stdout.strip() == ""


def test_status_python_override_without_python_sources_fails(tmp_path, monkeypatch):
    (tmp_path / ".git").mkdir()
    _write(tmp_path / "src" / "index.ts", "export const a = 1;\n")
    monkeypatch.chdir(tmp_path)

    result = runner.invoke(app, ["status", "--lang", "python", "-f", "json"])

    assert result.exit_code == 1
    assert "没有可分析的 Python 文件" in result.stderr
    assert result.stdout.strip() == ""
    assert not (tmp_path / ".stitcher").exists()


def test_status_mixed_workspace_warns_and_keeps_stdout_json(tmp_path, monkeypatch):
    (tmp_path / ".git").mkdir()
    _write(tmp_path / "src" / "demo.py", "def foo() -> int:\n    return 1\n")
    _write(tmp_path / "web" / "app.ts", "export const a = 1;\n")
    monkeypatch.chdir(tmp_path)

    result = runner.invoke(app, ["status", "-f", "json"])

    assert result.exit_code == 0, result.output
    report = json.loads(result.stdout)
    assert report["language"] == "python"
    assert "TypeScript/JavaScript" in result.stderr
    assert "TypeScript/JavaScript" not in result.stdout


def test_status_nested_typescript_monorepo_uses_typescript(tmp_path, monkeypatch):
    (tmp_path / ".git").mkdir()
    _write(tmp_path / "packages" / "web" / "tsconfig.json", "{}")
    _write(
        tmp_path / "packages" / "web" / "src" / "index.ts",
        "export const a = 1;\n",
    )
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("STITCHER_TS_MORPH_FROM", raising=False)
    monkeypatch.delenv("TS_MORPH_FROM", raising=False)

    result = runner.invoke(app, ["status"])

    assert result.exit_code == 1
    assert "ts-morph" in result.output
    assert "开始增量索引构建" not in result.output


def test_map_export_python_override_without_python_sources_fails(
    tmp_path, monkeypatch
):
    (tmp_path / ".git").mkdir()
    _write(tmp_path / "src" / "index.ts", "export const a = 1;\n")
    monkeypatch.chdir(tmp_path)

    result = runner.invoke(app, ["map", "export", "--lang", "python"])

    assert result.exit_code == 1
    assert "没有可导出的 Python 文件" in result.stderr
    assert not (tmp_path / ".stitcher").exists()
