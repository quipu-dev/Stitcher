from __future__ import annotations

import json

from typer.testing import CliRunner

from stitcher.cli.main import app
from stitcher.test_utils import WorkspaceFactory


def test_status_json_is_machine_readable(tmp_path, monkeypatch):
    root = (
        WorkspaceFactory(tmp_path)
        .with_project_name("demo")
        .with_source(
            "src/demo/__init__.py",
            """
            def foo() -> int:
                return 1
            """,
        )
        .with_source(
            "src/demo/user.py",
            """
            from . import foo

            def bar() -> int:
                return foo()
            """,
        )
        .build()
    )
    monkeypatch.chdir(root)

    result = CliRunner().invoke(app, ["status", "--format", "json"])

    assert result.exit_code == 0, result.stderr
    report = json.loads(result.stdout)
    assert report["schema"] == "stitcher.status.v1"
    assert report["language"] == "python"
    assert report["workspace"] == root.name
    assert report["summary"]["files"] >= 2
    assert "findings" in report
    assert "metrics" in report


def test_status_reader_opens_existing_index(tmp_path, monkeypatch):
    from stitcher.analysis.status import StatusReader
    from stitcher.cli.factories import make_app

    root = (
        WorkspaceFactory(tmp_path)
        .with_project_name("demo")
        .with_source(
            "src/demo/__init__.py",
            """
            def foo() -> int:
                return 1
            """,
        )
        .with_source(
            "src/demo/user.py",
            """
            from . import foo

            def bar() -> int:
                return foo()
            """,
        )
        .build()
    )
    monkeypatch.chdir(root)

    make_app().ensure_index_fresh()
    report = StatusReader.open(root).report()

    assert report.schema == "stitcher.status.v1"
    assert report.summary["files"] >= 2
    assert report.summary["symbols"] >= 2


def test_removed_documentation_commands_are_not_registered():
    runner = CliRunner()
    for command in (
        "init",
        "generate",
        "check",
        "pump",
        "strip",
        "inject",
        "cov",
    ):
        result = runner.invoke(app, [command])
        assert result.exit_code != 0, f"{command} should no longer be a command"
