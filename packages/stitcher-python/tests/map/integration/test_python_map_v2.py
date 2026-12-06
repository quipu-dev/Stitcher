from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest

from stitcher.analysis.map import MapExporter
from stitcher.index.db import DatabaseManager
from stitcher.index.indexer import FileIndexer
from stitcher.index.store import IndexStore
from stitcher.lang.python import PythonAdapter, PythonURIGenerator
from stitcher.test_utils import WorkspaceFactory
from stitcher.workspace import Workspace


FILES = {
    "src/demo/__init__.py": "from demo.core import Outer, task\n",
    "src/demo/core.py": """
        from typing import overload


        class Outer:
            @property
            def value(self) -> int:
                return 1

            class Inner:
                pass

            def method(self) -> int:
                def nested() -> int:
                    return 2

                return nested()


        @overload
        def task(value: int) -> int: ...

        @overload
        def task(value: str) -> str: ...

        def task(value):
            return value


        def top() -> int:
            def closure() -> int:
                return 3

            return closure()
        """,
    "src/demo/relative.py": """
        from .core import Outer
        from .missing import Absent

        def use() -> int:
            return Outer().value
        """,
    "tests/unit/test_demo.py": """
        from demo.core import Outer

        def test_outer() -> None:
            assert Outer().value == 1
        """,
}


def _read_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text().splitlines()]


@pytest.fixture(scope="module")
def exported(tmp_path_factory):
    root = tmp_path_factory.mktemp("python-v2")
    factory = (
        WorkspaceFactory(root)
        .with_project_name("demo-dist")
        .with_config({"scan_paths": ["src"]})
    )
    for path, content in FILES.items():
        factory.with_source(path, content)
    factory.build()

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

    out = root / ".stitcher" / "map"
    manifest = MapExporter(
        root=root,
        db=db,
        search_paths=workspace.get_search_paths(),
        internal_packages=set(workspace.import_to_source_dirs.keys()),
        generated_at="2026-12-06T00:00:00+08:00",
    ).export(out, "both")
    return root, out, manifest


def test_file_identity_uses_distribution_and_source_root(exported):
    _, out, _ = exported
    files = {row["path"]: row for row in _read_jsonl(out / "exports/files.jsonl")}
    core = files["src/demo/core.py"]
    assert core["distribution"] == "demo-dist"
    assert core["package"] == "demo-dist"
    assert core["top_level_module"] == "demo"
    assert core["source_root"] == "src"
    assert core["source_kind"] == "src"

    test_file = files["tests/unit/test_demo.py"]
    assert test_file["distribution"] == "demo-dist"
    assert test_file["source_root"] is not None


def test_nested_symbols_and_properties(exported):
    _, out, _ = exported
    symbols = {row["canonical_fqn"]: row for row in _read_jsonl(out / "exports/symbols.jsonl")}
    assert symbols["demo.core.Outer.Inner"]["kind"] == "class"
    assert symbols["demo.core.Outer.method.nested"]["kind"] == "function"
    assert symbols["demo.core.top.closure"]["kind"] == "function"
    property_symbol = symbols["demo.core.Outer.value"]
    assert property_symbol["kind"] == "method"
    assert property_symbol["is_property"] is True


def test_overload_declarations_are_preserved(exported):
    _, out, _ = exported
    symbols = {row["canonical_fqn"]: row for row in _read_jsonl(out / "exports/symbols.jsonl")}
    task = symbols["demo.core.task"]
    assert task["kind"] == "function"
    assert task["declarations"] is not None
    assert len(task["declarations"]) == 2


def test_relative_import_keeps_raw_specifier(exported):
    _, out, _ = exported
    references = _read_jsonl(out / "exports/references.jsonl")
    relative = [
        ref
        for ref in references
        if ref["source_file_id"] == "file:src/demo/relative.py"
        and ref["module_specifier"] == "demo.core"
    ]
    assert relative
    assert relative[0]["is_relative"] is True
    assert relative[0]["module_specifier_raw"] == ".core"
    assert relative[0]["relative_level"] == 1


def test_resolution_reason_separates_missing_members(exported):
    _, out, _ = exported
    references = _read_jsonl(out / "exports/references.jsonl")
    absent = [
        ref for ref in references if ref["target_fqn"] == "demo.missing.Absent"
    ]
    assert absent
    assert absent[0]["resolution"] == "unresolved"
    assert absent[0]["resolution_reason"] == "unresolved-symbol"


def test_extra_exports_and_module_scope_ranges(exported):
    _, out, manifest = exported
    assert manifest.profile == "stitcher.map.python.v3"
    assert (out / "exports" / "edges_unique.jsonl").is_file()
    assert (out / "exports" / "scope_bindings.jsonl").is_file()
    assert (out / "exports" / "file_imports.jsonl").is_file()
    assert (out / "exports" / "impact_files.jsonl").is_file()
    assert manifest.counts["edges_unique"] <= manifest.counts["edges"]
    assert manifest.counts["scope_bindings"] > 0
    assert manifest.counts["file_imports"] >= 0
    assert manifest.counts["impact_files"] >= 0
    assert manifest.contract["version"] == "stitcher.map.contract.1"
    assert "symbols.declaration_range" in manifest.contract["fields"]
    assert manifest.workspace_info["detection"] in {"declared", "inferred", "unknown"}
    assert manifest.workspace_info["config_files"]

    symbols = _read_jsonl(out / "exports/symbols.jsonl")
    non_module = [symbol for symbol in symbols if symbol["kind"] != "module"]
    assert non_module
    for symbol in non_module:
        assert symbol["name_range"] == symbol["range"]
        assert symbol["declaration_range"]["start"][0] <= symbol["name_range"]["start"][0]
        assert (
            symbol["declaration_range"]["end"][0] >= symbol["name_range"]["end"][0]
        )

    scopes = _read_jsonl(out / "exports/scopes.jsonl")
    module_scopes = [scope for scope in scopes if scope["kind"] == "module"]
    assert module_scopes
    for scope in module_scopes:
        assert scope["range"]["start"][0] == 1
        assert scope["range"]["end"][0] >= 1
        assert scope["range"]["end"] > scope["range"]["start"]


def test_sqlite_v2_tables(exported):
    _, out, _ = exported
    conn = sqlite3.connect(str(out / "index.sqlite"))
    try:
        files = {row[1] for row in conn.execute("PRAGMA table_info(files)")}
        assert {"distribution", "source_root", "top_level_module"} <= files
        symbols = {row[1] for row in conn.execute("PRAGMA table_info(symbols)")}
        assert {"is_property", "declarations_json"} <= symbols
        assert {
            "declaration_start_line",
            "declaration_start_col",
            "declaration_end_line",
            "declaration_end_col",
        } <= symbols
        references = {
            row[1] for row in conn.execute('PRAGMA table_info("references")')
        }
        assert {"module_specifier_raw", "relative_level", "resolution_reason"} <= references
        tables = {
            row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }
        assert {"edges_unique", "file_imports", "impact_files"} <= tables
    finally:
        conn.close()
