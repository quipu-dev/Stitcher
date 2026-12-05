from __future__ import annotations

import ast
import json

from typer.testing import CliRunner

from stitcher.cli.main import app
from stitcher.test_utils import WorkspaceFactory

runner = CliRunner()


def _workspace(tmp_path):
    return (
        WorkspaceFactory(tmp_path)
        .with_project_name("mypkg")
        .with_config({"scan_paths": ["src"]})
        .with_source("src/mypkg/__init__.py", "")
        .with_source("src/mypkg/core.py", "class Old:\n    pass\n")
        .with_source(
            "src/mypkg/app.py",
            "from mypkg.core import Old\n\nvalue = Old()\n",
        )
        .build()
    )


def test_plan_rename_writes_plan(tmp_path, monkeypatch):
    root = _workspace(tmp_path)
    monkeypatch.chdir(root)

    result = runner.invoke(
        app,
        [
            "plan",
            "rename",
            "mypkg.core.Old",
            "mypkg.core.New",
            "--out",
            "plan.json",
        ],
    )

    assert result.exit_code == 0, result.stderr
    plan = json.loads((root / "plan.json").read_text(encoding="utf-8"))
    assert plan["operations"] == [
        {"op": "rename_symbol", "old": "mypkg.core.Old", "new": "mypkg.core.New"}
    ]
    assert plan["sites"]


def test_scaffold_emits_independent_script(tmp_path, monkeypatch):
    root = _workspace(tmp_path)
    monkeypatch.chdir(root)
    assert (
        runner.invoke(
            app,
            [
                "plan",
                "rename",
                "mypkg.core.Old",
                "mypkg.core.New",
                "--out",
                "plan.json",
            ],
        ).exit_code
        == 0
    )

    result = runner.invoke(
        app,
        [
            "scaffold",
            "plan.json",
            "--out-dir",
            "scripts/refactor/demo",
        ],
    )

    assert result.exit_code == 0, result.stderr
    out_dir = root / "scripts" / "refactor" / "demo"
    assert {path.name for path in out_dir.iterdir()} == {
        "README.md",
        "plan.json",
        "core.py",
        "apply.py",
    }
    tree = ast.parse((out_dir / "apply.py").read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            assert all(not alias.name.startswith("stitcher") for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            assert not (node.module or "").startswith("stitcher")


def test_plan_move_round_trips_through_scaffold(tmp_path, monkeypatch):
    root = _workspace(tmp_path)
    monkeypatch.chdir(root)

    plan_result = runner.invoke(
        app,
        [
            "plan",
            "move",
            "src/mypkg/core.py",
            "src/mypkg/model.py",
            "--out",
            "move.json",
        ],
    )
    assert plan_result.exit_code == 0, plan_result.stderr

    plan = json.loads((root / "move.json").read_text(encoding="utf-8"))
    assert plan["moves"][0]["src"] == "src/mypkg/core.py"
    assert plan["moves"][0]["dst"] == "src/mypkg/model.py"

    scaffold = runner.invoke(
        app, ["scaffold", "move.json", "--out-dir", "scripts/refactor/move"]
    )
    assert scaffold.exit_code == 0, scaffold.stderr
    assert (root / "scripts" / "refactor" / "move" / "apply.py").is_file()
