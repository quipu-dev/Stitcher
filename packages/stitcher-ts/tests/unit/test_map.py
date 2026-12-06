import json
import sqlite3
from pathlib import Path

import pytest

from stitcher.analysis.map import MapError, TYPESCRIPT_PROFILE
from stitcher.ts.map import write_typescript_map


def _rows():
    files = [
        {
            "id": "file:src/app.ts",
            "path": "src/app.ts",
            "language": "typescript",
            "module_fqn": "src/app",
            "package": "demo",
            "content_hash": "sha256:" + "a" * 64,
            "bytes": 42,
            "lines": 3,
            "is_test": False,
            "is_declaration": False,
            "is_generated": False,
        }
    ]
    symbols = [
        {
            "id": "ts://src/app.ts",
            "file_id": "file:src/app.ts",
            "name": "app",
            "kind": "module",
            "canonical_fqn": "src/app",
            "logical_path": "<module>",
            "range": {"start": [1, 0], "end": [3, 0]},
            "scope_id": "scope:src/app.ts:module",
            "exported": True,
            "is_default": False,
            "is_type_only": False,
            "visibility": "public",
            "is_ambient": False,
            "is_declared": True,
            "is_optional": False,
        },
        {
            "id": "ts://src/app.ts#run",
            "file_id": "file:src/app.ts",
            "name": "run",
            "kind": "function",
            "canonical_fqn": "src/app#run",
            "logical_path": "run",
            "range": {"start": [2, 9], "end": [2, 12]},
            "scope_id": "scope:src/app.ts:module",
            "exported": True,
            "is_default": False,
            "is_type_only": False,
            "visibility": "public",
            "is_ambient": False,
            "is_declared": False,
            "is_optional": False,
        },
    ]
    references = [
        {
            "source_file_id": "file:src/app.ts",
            "target_id": "ts://src/app.ts#run",
            "target_fqn": "src/app#run",
            "target_file": "src/app.ts",
            "kind": "call",
            "edge_kind": "calls",
            "range": {"start": [3, 3], "end": [3, 6]},
            "resolution": "internal",
            "scope_id": "scope:src/app.ts:module",
            "source_symbol_id": None,
            "module_specifier": None,
            "imported_name": None,
            "local_name": "run",
            "import_kind": None,
            "is_type_only": False,
            "is_relative": False,
            "is_reexport": False,
            "is_optional_chain": False,
        }
    ]
    scopes = [
        {
            "id": "scope:src/app.ts:module",
            "file_id": "file:src/app.ts",
            "parent_id": None,
            "kind": "module",
            "name": None,
            "logical_path": "",
            "range": {"start": [1, 0], "end": [3, 0]},
            "id_kind": "named",
            "anchor_symbol_id": "ts://src/app.ts",
            "bindings": {"run": "ts://src/app.ts#run"},
        }
    ]
    edges = [
        {
            "source": "file:src/app.ts",
            "target": "ts://src/app.ts#run",
            "kind": "contains",
            "resolution": "internal",
            "scope_id": "scope:src/app.ts:module",
            "module_specifier": None,
            "imported_name": None,
            "local_name": None,
            "is_type_only": False,
            "is_reexport": False,
            "import_kind": None,
            "range": {"start": [2, 9], "end": [2, 12]},
        },
        {
            "source": "file:src/app.ts",
            "target": "ts://src/app.ts#run",
            "kind": "calls",
            "resolution": "internal",
            "scope_id": "scope:src/app.ts:module",
            "module_specifier": None,
            "imported_name": None,
            "local_name": "run",
            "is_type_only": False,
            "is_reexport": False,
            "import_kind": None,
            "range": {"start": [3, 3], "end": [3, 6]},
        },
    ]
    return {
        "files": files,
        "symbols": symbols,
        "references": references,
        "scopes": scopes,
        "edges": edges,
    }


def _source_dir(tmp_path: Path, rows=None) -> Path:
    rows = rows or _rows()
    source = tmp_path / "source"
    exports = source / "exports"
    exports.mkdir(parents=True)
    for name, items in rows.items():
        (exports / f"{name}.jsonl").write_text(
            "".join(json.dumps(item, sort_keys=True) + "\n" for item in items),
            encoding="utf-8",
        )
    (source / "meta.json").write_text(
        json.dumps(
            {
                "profile_options": {
                    "module_resolution": "bundler",
                    "tsconfig": "tsconfig.json",
                    "base_url": ".",
                    "paths": {"@/*": ["src/*"]},
                }
            }
        ),
        encoding="utf-8",
    )
    return source


def test_typescript_map_manifest_and_sqlite(tmp_path):
    source = _source_dir(tmp_path)
    out = tmp_path / "map"

    manifest = write_typescript_map(
        root=tmp_path,
        source_dir=source,
        out_dir=out,
        output_format="both",
        generated_at="2026-12-05T00:00:00+08:00",
    )

    data = json.loads((out / "manifest.json").read_text())
    assert data["schema"] == "stitcher.map.v1"
    assert data["profile"] == TYPESCRIPT_PROFILE
    assert data["language"] == "typescript"
    assert data["counts"] == {
        "files": 1,
        "symbols": 2,
        "references": 1,
        "scopes": 1,
        "edges": 2,
        "file_imports": 0,
        "impact_files": 1,
    }
    assert data["profile_options"]["module_resolution"] == "bundler"
    assert data["exports_meta"]["files"]["rows"] == 1
    assert data["exports_meta"]["files"]["sha256"]
    assert "jsx" in data["capabilities"]
    assert "project_references" in data["unsupported"]
    assert data["contract"]["version"] == "stitcher.map.contract.1"
    assert data["workspace_info"]["detection"] in {"declared", "inferred", "unknown"}
    assert manifest.profile == TYPESCRIPT_PROFILE

    for name in (
        "files",
        "symbols",
        "references",
        "scopes",
        "edges",
        "file_imports",
        "impact_files",
    ):
        assert (out / "exports" / f"{name}.jsonl").is_file()
    assert not (out / ".gitignore").exists()

    conn = sqlite3.connect(str(out / "index.sqlite"))
    try:
        for table in (
            "files",
            "symbols",
            "scopes",
            "scope_bindings",
            "references",
            "edges",
            "impact_files",
        ):
            count = conn.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0]
            assert count > 0
        assert conn.execute("SELECT COUNT(*) FROM file_imports").fetchone()[0] >= 0
        row = conn.execute(
            'SELECT imported_name, resolution FROM "references" LIMIT 1'
        ).fetchone()
        assert row == (None, "internal")
    finally:
        conn.close()


def test_typescript_map_is_deterministic(tmp_path):
    source = _source_dir(tmp_path)
    first = tmp_path / "one"
    second = tmp_path / "two"

    write_typescript_map(
        root=tmp_path,
        source_dir=source,
        out_dir=first,
        output_format="both",
        generated_at="2026-12-05T00:00:00+08:00",
    )
    write_typescript_map(
        root=tmp_path,
        source_dir=source,
        out_dir=second,
        output_format="both",
        generated_at="2026-12-05T00:00:00+08:00",
    )

    for name in ("files", "symbols", "references", "scopes", "edges"):
        assert (first / "exports" / f"{name}.jsonl").read_bytes() == (
            second / "exports" / f"{name}.jsonl"
        ).read_bytes()
    assert (first / "manifest.json").read_bytes() == (
        second / "manifest.json"
    ).read_bytes()


def test_typescript_map_formats(tmp_path):
    source = _source_dir(tmp_path)

    sqlite_only = tmp_path / "sqlite-only"
    write_typescript_map(
        root=tmp_path, source_dir=source, out_dir=sqlite_only, output_format="sqlite"
    )
    assert (sqlite_only / "index.sqlite").is_file()
    assert not (sqlite_only / "exports").exists()
    manifest = json.loads((sqlite_only / "manifest.json").read_text())
    assert manifest["index"] == "index.sqlite"

    jsonl_only = tmp_path / "jsonl-only"
    write_typescript_map(
        root=tmp_path, source_dir=source, out_dir=jsonl_only, output_format="jsonl"
    )
    assert (jsonl_only / "exports" / "files.jsonl").is_file()
    assert not (jsonl_only / "index.sqlite").exists()
    manifest = json.loads((jsonl_only / "manifest.json").read_text())
    assert manifest["index"] is None


def test_typescript_map_rejects_unsafe_paths(tmp_path):
    rows = _rows()
    rows["files"][0]["id"] = "file:../app.ts"
    rows["files"][0]["path"] = "../app.ts"
    source = _source_dir(tmp_path, rows)
    with pytest.raises(MapError):
        write_typescript_map(
            root=tmp_path, source_dir=source, out_dir=tmp_path / "map"
        )


def test_typescript_map_rejects_invalid_resolution(tmp_path):
    rows = _rows()
    rows["references"][0]["resolution"] = "maybe"
    source = _source_dir(tmp_path, rows)
    with pytest.raises(MapError):
        write_typescript_map(
            root=tmp_path, source_dir=source, out_dir=tmp_path / "map"
        )


def test_typescript_map_has_no_host_paths(tmp_path):
    source = _source_dir(tmp_path)
    out = tmp_path / "map"
    write_typescript_map(root=tmp_path, source_dir=source, out_dir=out)
    for path in list(out.rglob("*.json*")):
        text = path.read_text(encoding="utf-8")
        assert str(tmp_path) not in text
        assert "/home/" not in text


def test_typescript_map_language_can_be_javascript(tmp_path):
    source = _source_dir(tmp_path)
    meta = json.loads((source / "meta.json").read_text())
    meta["language"] = "javascript"
    meta["profile_options"]["source_languages"] = ["javascript"]
    (source / "meta.json").write_text(json.dumps(meta), encoding="utf-8")

    out = tmp_path / "map"
    manifest = write_typescript_map(
        root=tmp_path, source_dir=source, out_dir=out, output_format="both"
    )

    assert manifest.language == "javascript"
    assert manifest.profile_options["source_languages"] == ["javascript"]
    data = json.loads((out / "manifest.json").read_text())
    assert data["language"] == "javascript"


def test_typescript_map_self_ignores_state_directory(tmp_path):
    source = _source_dir(tmp_path)
    out = tmp_path / ".stitcher" / "map"

    write_typescript_map(
        root=tmp_path,
        source_dir=source,
        out_dir=out,
        output_format="both",
        generated_at="2026-12-05T00:00:00+08:00",
    )

    assert (out / ".gitignore").read_text(encoding="utf-8") == "*\n"
