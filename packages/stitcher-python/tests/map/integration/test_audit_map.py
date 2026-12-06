from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from stitcher.analysis.map import MapExporter
from stitcher.index.db import DatabaseManager
from stitcher.index.indexer import FileIndexer
from stitcher.index.store import IndexStore
from stitcher.lang.python import PythonAdapter, PythonURIGenerator
from stitcher.test_utils import WorkspaceFactory
from stitcher.workspace import Workspace


@pytest.fixture()
def audited_root(tmp_path: Path) -> Path:
    factory = (
        WorkspaceFactory(tmp_path)
        .with_project_name("audit-demo")
        .with_config({"scan_paths": ["src"]})
        .with_source(
            "src/pkg/mod.py",
            """
            from typing import overload


            class Base:
                @property
                def value(self) -> int:
                    return 1

                class Nested:
                    pass


            @overload
            def run(value: int) -> int: ...

            @overload
            def run(value: str) -> str: ...

            def run(value):
                return value
            """,
        )
        .with_source(
            "src/pkg/app.py",
            """
            from .mod import Base, run

            def use() -> int:
                return Base().value + run(1)
            """,
        )
    )
    root = factory.build()
    workspace = Workspace(root)
    db = DatabaseManager(root / ".stitcher" / "index" / "index.db")
    db.initialize()
    store = IndexStore(db)
    indexer = FileIndexer(root, store)
    indexer.register_adapter(
        ".py",
        PythonAdapter(root, workspace.get_search_paths(), PythonURIGenerator()),
    )
    stats = indexer.index_files(workspace.discover_files())
    assert stats["errors"] == 0, stats["error_details"]
    MapExporter(
        root=root,
        db=db,
        search_paths=workspace.get_search_paths(),
        internal_packages=set(workspace.import_to_source_dirs.keys()),
        generated_at="2026-12-06T00:00:00+08:00",
    ).export(root / ".stitcher" / "map", "both")
    return root


def test_audit_script_has_no_errors(audited_root: Path):
    repo_root = Path(__file__).resolve().parents[5]
    script = repo_root / "scripts" / "audit_map.py"
    assert script.is_file()
    result = subprocess.run(
        [sys.executable, str(script), str(audited_root), "--strict"],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "ERR_" not in result.stdout
