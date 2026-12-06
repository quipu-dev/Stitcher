from __future__ import annotations

import hashlib
import json
import sqlite3
from pathlib import Path
from textwrap import dedent

import pytest

from stitcher.analysis.map import MapError, MapExporter, safe_relative_path
from stitcher.index.db import DatabaseManager
from stitcher.index.indexer import FileIndexer
from stitcher.index.store import IndexStore
from stitcher.lang.python import PythonAdapter, PythonURIGenerator
from stitcher.test_utils import WorkspaceFactory
from stitcher.workspace import Workspace


WORKSPACE_FILES = {
    "src/pkg/__init__.py": "from pkg.mod import OldHelper\n",
    "src/pkg/mod.py": dedent(
        """
        class OldHelper:
            def run(self):
                return 1
        """
    ),
    "src/pkg/other.py": dedent(
        """
        from pkg.mod import OldHelper

        class Other(OldHelper):
            pass
        """
    ),
    "src/pkg/app.py": dedent(
        """
        import os
        from pkg.mod import OldHelper as Helper
        from .other import Other
        from .missing import Thing
        from pkg.not_indexed import Absent

        def use(value: Other):
            helper = Helper()
            return helper
        """
    ),
}


def _build_index(tmp_path: Path) -> tuple[Path, DatabaseManager, Workspace]:
    factory = (
        WorkspaceFactory(tmp_path)
        .with_project_name("pkg")
        .with_config({"scan_paths": ["src"]})
    )
    for path, content in WORKSPACE_FILES.items():
        factory.with_source(path, content.lstrip("\n"))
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
    indexer.index_files(workspace.discover_files())
    return root, db, workspace


def _export(root: Path, db: DatabaseManager, workspace: Workspace, out: Path, fmt="both"):
    exporter = MapExporter(
        root=root,
        db=db,
        search_paths=workspace.get_search_paths(),
        internal_packages=set(workspace.import_to_source_dirs.keys()),
        generated_at="2026-12-05T00:00:00+08:00",
    )
    return exporter.export(out, fmt)


def _read_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


@pytest.fixture()
def exported(tmp_path):
    root, db, workspace = _build_index(tmp_path)
    out = root / ".stitcher" / "map"
    manifest = _export(root, db, workspace, out)
    return root, out, manifest


def test_map_layout_and_manifest(exported):
    root, out, manifest = exported
    assert manifest.schema == "stitcher.map.v1"
    assert manifest.profile == "stitcher.map.python.v3"
    assert manifest.workspace == "."
    assert manifest.language == "python"
    assert manifest.counts["files"] == 4
    assert manifest.counts["symbols"] > 0
    assert manifest.counts["references"] > 0
    assert manifest.counts["scopes"] > 0
    assert manifest.counts["edges"] > 0
    assert set(manifest.exports) == {
        "files",
        "symbols",
        "references",
        "scopes",
        "edges",
        "edges_unique",
        "scope_bindings",
        "file_imports",
        "impact_files",
    }
    for relative in manifest.exports.values():
        assert (out / relative).is_file()
    assert (out / "index.sqlite").is_file()
    assert (out / ".gitignore").read_text(encoding="utf-8") == "*\n"
    assert json.loads((out / "manifest.json").read_text())["schema"] == "stitcher.map.v1"


def test_custom_out_dir_is_left_to_the_user(tmp_path):
    root, db, workspace = _build_index(tmp_path)

    fresh = tmp_path / "fresh-map"
    _export(root, db, workspace, fresh)
    assert not (fresh / ".gitignore").exists()

    kept = tmp_path / "kept-map"
    kept.mkdir()
    (kept / ".gitignore").write_text("keep\n", encoding="utf-8")
    _export(root, db, workspace, kept)
    assert (kept / ".gitignore").read_text(encoding="utf-8") == "keep\n"


def test_files_have_ranges_hashes_and_modules(exported):
    root, out, _ = exported
    files = {row["path"]: row for row in _read_jsonl(out / "exports" / "files.jsonl")}
    assert set(files) == {
        "src/pkg/__init__.py",
        "src/pkg/mod.py",
        "src/pkg/other.py",
        "src/pkg/app.py",
    }
    mod = files["src/pkg/mod.py"]
    assert mod["module_fqn"] == "pkg.mod"
    assert mod["package"] == "pkg"
    expected = hashlib.sha256((root / "src/pkg/mod.py").read_bytes()).hexdigest()
    assert mod["content_hash"] == f"sha256:{expected}"
    assert mod["bytes"] > 0
    assert mod["lines"] == 3
    assert mod["is_test"] is False
    assert files["src/pkg/__init__.py"]["module_fqn"] == "pkg"


def test_symbols_have_precise_ranges_and_scopes(exported):
    _, out, _ = exported
    symbols = _read_jsonl(out / "exports" / "symbols.jsonl")
    by_id = {row["id"]: row for row in symbols}

    helper = by_id["py://src/pkg/mod.py#OldHelper"]
    assert helper["kind"] == "class"
    assert helper["range"] == {"start": [1, 6], "end": [1, 15]}
    assert helper["scope_id"] == "scope:src/pkg/mod.py:module"
    assert helper["exported"] is True

    method = by_id["py://src/pkg/mod.py#OldHelper.run"]
    assert method["range"] == {"start": [2, 8], "end": [2, 11]}
    assert method["scope_id"] == "scope:src/pkg/mod.py:class:OldHelper"
    assert method["exported"] is False

    alias = by_id["py://src/pkg/app.py#Helper"]
    assert alias["kind"] == "alias"
    assert alias["alias_target_id"] == "py://src/pkg/mod.py#OldHelper"
    assert alias["range"]["start"] == [2, 33]
    assert alias["range"]["end"] == [2, 39]

    # Relative imports must resolve against the logical package, not the
    # physical source path.
    relative_alias = by_id["py://src/pkg/app.py#Other"]
    assert relative_alias["alias_target_fqn"] == "pkg.other.Other"
    assert relative_alias["alias_target_id"] == "py://src/pkg/other.py#Other"


def test_scopes_expose_bindings(exported):
    _, out, _ = exported
    scopes = {row["id"]: row for row in _read_jsonl(out / "exports" / "scopes.jsonl")}
    module = scopes["scope:src/pkg/app.py:module"]
    assert module["kind"] == "module"
    assert module["parent_id"] is None
    assert module["bindings"]["Helper"] == "py://src/pkg/mod.py#OldHelper"
    assert module["bindings"]["Other"] == "py://src/pkg/other.py#Other"
    # Local assignments have no symbol target; the key still proves a shadow.
    assert "helper" not in module["bindings"]

    use_scope = scopes["scope:src/pkg/app.py:function:use"]
    assert use_scope["parent_id"] == module["id"]
    assert use_scope["bindings"]["value"] is None
    assert use_scope["bindings"]["helper"] is None

    class_scope = scopes["scope:src/pkg/mod.py:class:OldHelper"]
    assert class_scope["bindings"]["run"] == "py://src/pkg/mod.py#OldHelper.run"


def test_import_metadata_and_resolution_states(exported):
    _, out, _ = exported
    references = _read_jsonl(out / "exports" / "references.jsonl")

    def find(target_fqn, local_name=None):
        return [
            ref
            for ref in references
            if ref["target_fqn"] == target_fqn
            and (local_name is None or ref["local_name"] == local_name)
        ]

    alias_ref = find("pkg.mod.OldHelper", "Helper")[0]
    assert alias_ref["kind"] == "symbol"
    assert alias_ref["edge_kind"] == "imports"
    assert alias_ref["module_specifier"] == "pkg.mod"
    assert alias_ref["imported_name"] == "OldHelper"
    assert alias_ref["local_name"] == "Helper"
    assert alias_ref["resolution"] == "internal"
    assert alias_ref["range"] == {"start": [2, 20], "end": [2, 29]}

    os_ref = find("os")
    assert os_ref
    assert os_ref[0]["resolution"] == "external"

    relative = [
        ref
        for ref in references
        if ref["target_fqn"] and ref["target_fqn"].endswith("missing.Thing")
    ]
    assert relative
    assert relative[0]["is_relative"] is True
    assert relative[0]["resolution"] == "unresolved"

    not_loaded = find("pkg.not_indexed.Absent")
    assert not_loaded
    assert not_loaded[0]["resolution"] == "internal-not-loaded"


def test_edges_cover_contains_exports_aliases_imports_calls_inherits(exported):
    _, out, _ = exported
    edges = _read_jsonl(out / "exports" / "edges.jsonl")
    kinds = {edge["kind"] for edge in edges}
    assert {"contains", "exports", "aliases", "imports", "references"} <= kinds
    assert "inherits" in kinds
    assert "calls" in kinds
    assert "type_ref" in kinds

    inherit = [
        edge
        for edge in edges
        if edge["kind"] == "inherits"
        and edge["target"] == "py://src/pkg/mod.py#OldHelper"
    ]
    assert inherit
    assert inherit[0]["source"] == "file:src/pkg/other.py"

    alias = [
        edge
        for edge in edges
        if edge["kind"] == "aliases"
        and edge["source"] == "py://src/pkg/app.py#Helper"
    ]
    assert alias
    assert alias[0]["target"] == "py://src/pkg/mod.py#OldHelper"

    external_alias = [
        edge
        for edge in edges
        if edge["kind"] == "aliases" and edge["source"] == "py://src/pkg/app.py#os"
    ]
    assert external_alias
    assert external_alias[0]["resolution"] == "external"


def test_export_is_deterministic_except_generated_at(tmp_path):
    root, db, workspace = _build_index(tmp_path)
    first = _export(root, db, workspace, tmp_path / "map-a")
    second = _export(root, db, workspace, tmp_path / "map-b")

    for name in ("files", "symbols", "references", "scopes", "edges"):
        a = (tmp_path / "map-a" / "exports" / f"{name}.jsonl").read_bytes()
        b = (tmp_path / "map-b" / "exports" / f"{name}.jsonl").read_bytes()
        assert a == b

    manifest_a = json.loads((tmp_path / "map-a" / "manifest.json").read_text())
    manifest_b = json.loads((tmp_path / "map-b" / "manifest.json").read_text())
    manifest_a.pop("generated_at")
    manifest_b.pop("generated_at")
    assert manifest_a == manifest_b
    assert first.counts == second.counts


def test_sqlite_map_is_queryable(tmp_path):
    root, db, workspace = _build_index(tmp_path)
    out = tmp_path / "map"
    _export(root, db, workspace, out)

    conn = sqlite3.connect(str(out / "index.sqlite"))
    try:
        names = {
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            )
        }
        assert {"files", "symbols", "scopes", "scope_bindings", "references", "edges"} <= names
        count = conn.execute(
            'SELECT COUNT(*) FROM "references" WHERE resolution = ?', ("internal",)
        ).fetchone()[0]
        assert count > 0
        edge = conn.execute(
            "SELECT source, target FROM edges WHERE kind = 'inherits' LIMIT 1"
        ).fetchone()
        assert edge
    finally:
        conn.close()


def test_formats_sqlite_and_jsonl(tmp_path):
    root, db, workspace = _build_index(tmp_path)

    sqlite_only = tmp_path / "sqlite-only"
    _export(root, db, workspace, sqlite_only, "sqlite")
    assert (sqlite_only / "index.sqlite").is_file()
    assert not (sqlite_only / "exports").exists()

    jsonl_only = tmp_path / "jsonl-only"
    _export(root, db, workspace, jsonl_only, "jsonl")
    assert (jsonl_only / "exports" / "files.jsonl").is_file()
    assert not (jsonl_only / "index.sqlite").exists()
    manifest = json.loads((jsonl_only / "manifest.json").read_text())
    assert manifest["index"] is None


def test_map_never_contains_host_paths(exported):
    root, out, _ = exported
    blobs = [p.read_text(encoding="utf-8") for p in out.rglob("*.json*")]
    for blob in blobs:
        assert str(root) not in blob
        assert "/home/" not in blob
        assert "\\" not in blob


def test_path_validation_rejects_absolute_and_parent_paths():
    for value in (
        "/etc/passwd",
        "../secret.py",
        "src/../../secret.py",
        "C:\\x.py",
        "src\\pkg\\mod.py",
    ):
        with pytest.raises(MapError):
            safe_relative_path(value)
    assert safe_relative_path("src/pkg/mod.py") == "src/pkg/mod.py"


def test_asset_resolution_is_explicit(tmp_path):
    root, db, workspace = _build_index(tmp_path)
    exporter = MapExporter(
        root=root,
        db=db,
        search_paths=workspace.get_search_paths(),
        internal_packages=set(workspace.import_to_source_dirs.keys()),
        generated_at="2026-12-05T00:00:00+08:00",
    )
    assert exporter._resolution(None, "styles.css", "styles.css?raw", False) == "asset"
    assert exporter._resolution(None, "pkg.gone.Symbol", "pkg.gone", False) == (
        "internal-not-loaded"
    )
    assert exporter._resolution(None, "os.path", "os", False) == "external"
    assert exporter._resolution(None, "Unknown", None, False) == "unresolved"
    assert exporter._resolution(None, "pkg.gone.X", "pkg.gone", True) == "unresolved"


def test_export_refuses_to_overwrite_workspace_root(tmp_path):
    root, db, workspace = _build_index(tmp_path)
    exporter = MapExporter(
        root=root,
        db=db,
        search_paths=workspace.get_search_paths(),
        internal_packages=set(workspace.import_to_source_dirs.keys()),
    )
    with pytest.raises(MapError):
        exporter.export(root, "both")
