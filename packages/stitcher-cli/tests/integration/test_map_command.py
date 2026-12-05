from __future__ import annotations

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


def test_map_export_writes_standard_layout(tmp_path, monkeypatch):
    root = _workspace(tmp_path)
    monkeypatch.chdir(root)

    result = runner.invoke(app, ["map", "export"])

    assert result.exit_code == 0, result.output
    map_dir = root / ".stitcher" / "map"
    assert (map_dir / "manifest.json").is_file()
    assert (map_dir / "index.sqlite").is_file()
    for name in ("files", "symbols", "references", "scopes", "edges"):
        assert (map_dir / "exports" / f"{name}.jsonl").is_file()

    manifest = json.loads((map_dir / "manifest.json").read_text())
    assert manifest["schema"] == "stitcher.map.v1"
    assert manifest["counts"]["files"] == 3
    assert manifest["counts"]["references"] > 0


def test_map_export_jsonl_only_and_custom_out(tmp_path, monkeypatch):
    root = _workspace(tmp_path)
    monkeypatch.chdir(root)

    result = runner.invoke(
        app,
        ["map", "export", "--out", "artifacts/map", "--format", "jsonl"],
    )

    assert result.exit_code == 0, result.output
    out = root / "artifacts" / "map"
    assert (out / "exports" / "references.jsonl").is_file()
    assert not (out / "index.sqlite").exists()
    manifest = json.loads((out / "manifest.json").read_text())
    assert manifest["index"] is None


def test_map_export_rejects_bad_format(tmp_path, monkeypatch):
    root = _workspace(tmp_path)
    monkeypatch.chdir(root)

    result = runner.invoke(app, ["map", "export", "--format", "yaml"])

    assert result.exit_code != 0
    assert not (root / ".stitcher" / "map" / "manifest.json").exists()
