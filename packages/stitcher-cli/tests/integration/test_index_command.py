from pathlib import Path

from typer.testing import CliRunner

from stitcher.cli.main import app

runner = CliRunner()


def _write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def _index_db(root: Path) -> Path:
    return root / ".stitcher" / "index" / "index.db"


def _python_workspace(root: Path) -> None:
    _write(root / "pyproject.toml", '[project]\nname = "demo"\nversion = "0.1.0"\n')
    _write(root / "src" / "demo" / "__init__.py", "def foo() -> int:\n    return 1\n")


def test_index_build_rejects_typescript_workspace(tmp_path, monkeypatch):
    (tmp_path / ".git").mkdir()
    _write(tmp_path / "tsconfig.json", "{}")
    _write(tmp_path / "package.json", '{"name": "demo"}')
    _write(tmp_path / "src" / "index.ts", "export const a = 1;\n")
    monkeypatch.chdir(tmp_path)

    result = runner.invoke(app, ["index", "build"])

    assert result.exit_code == 1
    assert "stitcher index build" in result.output
    assert "--lang python" in result.output
    assert not (tmp_path / ".stitcher").exists()


def test_index_build_rejects_javascript_workspace(tmp_path, monkeypatch):
    (tmp_path / ".git").mkdir()
    _write(tmp_path / "package.json", '{"name": "demo"}')
    _write(tmp_path / "index.js", "export const a = 1;\n")
    monkeypatch.chdir(tmp_path)

    result = runner.invoke(app, ["index", "build"])

    assert result.exit_code == 1
    assert "stitcher index build" in result.output
    assert not (tmp_path / ".stitcher").exists()


def test_index_build_keeps_python_workspace_working(tmp_path, monkeypatch):
    _python_workspace(tmp_path)
    monkeypatch.chdir(tmp_path)

    result = runner.invoke(app, ["index", "build"])

    assert result.exit_code == 0, result.output
    assert _index_db(tmp_path).is_file()


def test_index_build_lang_python_overrides_typescript_detection(tmp_path, monkeypatch):
    (tmp_path / ".git").mkdir()
    _write(tmp_path / "tsconfig.json", "{}")
    _write(tmp_path / "src" / "demo.py", "def foo() -> int:\n    return 1\n")
    monkeypatch.chdir(tmp_path)

    result = runner.invoke(app, ["index", "build", "--lang", "python"])

    assert result.exit_code == 0, result.output
    assert _index_db(tmp_path).is_file()


def test_index_build_supports_root_option(tmp_path, monkeypatch):
    project = tmp_path / "project"
    _python_workspace(project)
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    monkeypatch.chdir(elsewhere)

    result = runner.invoke(app, ["index", "build", "--root", str(project)])

    assert result.exit_code == 0, result.output
    assert _index_db(project).is_file()
    assert not (elsewhere / ".stitcher").exists()


def test_index_build_rejects_unknown_language(tmp_path, monkeypatch):
    (tmp_path / ".git").mkdir()
    monkeypatch.chdir(tmp_path)

    result = runner.invoke(app, ["index", "build", "--lang", "ruby"])

    assert result.exit_code == 2
    assert not (tmp_path / ".stitcher").exists()


def test_index_build_requires_a_workspace_root(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)

    result = runner.invoke(app, ["index", "build"])

    assert result.exit_code == 1
    assert not (tmp_path / ".stitcher").exists()


def test_index_build_help_mentions_python_scope():
    result = runner.invoke(app, ["index", "build", "--help"])

    assert result.exit_code == 0
    assert "Python" in result.output


def test_index_build_rejects_nested_typescript_monorepo(tmp_path, monkeypatch):
    (tmp_path / ".git").mkdir()
    _write(tmp_path / "packages" / "web" / "tsconfig.json", "{}")
    _write(
        tmp_path / "packages" / "web" / "src" / "index.ts",
        "export const a = 1;\n",
    )
    monkeypatch.chdir(tmp_path)

    result = runner.invoke(app, ["index", "build"])

    assert result.exit_code == 1
    assert "stitcher index build" in result.output
    assert not (tmp_path / ".stitcher").exists()


def test_index_build_warns_when_workspace_is_mixed(tmp_path, monkeypatch):
    (tmp_path / ".git").mkdir()
    _write(tmp_path / "src" / "demo.py", "def foo() -> int:\n    return 1\n")
    _write(tmp_path / "web" / "app.ts", "export const a = 1;\n")
    monkeypatch.chdir(tmp_path)

    result = runner.invoke(app, ["index", "build"])

    assert result.exit_code == 0, result.output
    assert "TypeScript/JavaScript" in result.output
    assert _index_db(tmp_path).is_file()


def test_index_build_root_config_suppresses_mixed_warning(tmp_path, monkeypatch):
    _python_workspace(tmp_path)
    _write(tmp_path / "web" / "app.ts", "export const a = 1;\n")
    monkeypatch.chdir(tmp_path)

    result = runner.invoke(app, ["index", "build"])

    assert result.exit_code == 0, result.output
    assert "TypeScript/JavaScript" not in result.output


def test_index_build_rejects_python_override_without_python_sources(
    tmp_path, monkeypatch
):
    (tmp_path / ".git").mkdir()
    _write(tmp_path / "src" / "index.ts", "export const a = 1;\n")
    monkeypatch.chdir(tmp_path)

    result = runner.invoke(app, ["index", "build", "--lang", "python"])

    assert result.exit_code == 1
    assert "没有可索引的 Python 文件" in result.output
    assert not (tmp_path / ".stitcher").exists()


def test_index_build_rejects_workspace_without_sources(tmp_path, monkeypatch):
    (tmp_path / ".git").mkdir()
    _write(tmp_path / "README.md", "docs\n")
    monkeypatch.chdir(tmp_path)

    result = runner.invoke(app, ["index", "build"])

    assert result.exit_code == 2
    assert "无法判定工作区语言" in result.output
    assert not (tmp_path / ".stitcher").exists()
