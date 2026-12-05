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
