"""Contract tests for the derived ``file_imports`` and ``impact_files`` rows."""

from stitcher.analysis.map.derived import (
    build_file_imports,
    build_impact_files,
)


def _symbol(symbol_id, kind, file_id):
    return {"id": symbol_id, "kind": kind, "file_id": file_id}


def test_file_imports_resolve_symbol_and_file_targets():
    symbols = [
        _symbol("ts://a#A", "class", "file:a.ts"),
        _symbol("ts://b#B", "class", "file:b.ts"),
        _symbol("ts://a", "module", "file:a.ts"),
    ]
    edges = [
        {
            "source": "file:a.ts",
            "target": "ts://b#B",
            "kind": "imports",
            "resolution": "internal",
        },
        {
            "source": "file:b.ts",
            "target": "ts://a",
            "kind": "reexports",
            "resolution": "internal",
        },
        {
            "source": "file:a.ts",
            "target": "module:react",
            "kind": "imports",
            "resolution": "external",
        },
        {
            "source": "file:a.ts",
            "target": "ts://b#B",
            "kind": "calls",
            "resolution": "internal",
        },
    ]

    rows = build_file_imports(symbols, edges)

    assert {(row["source_file_id"], row["target_file_id"]) for row in rows} == {
        ("file:a.ts", "file:b.ts"),
        ("file:b.ts", "file:a.ts"),
    }
    assert {row["kind"] for row in rows} == {"imports", "reexports"}


def test_impact_files_is_direct_references_plus_import_closure():
    symbols = [
        _symbol("ts://a", "module", "file:a.ts"),
        _symbol("ts://b", "module", "file:b.ts"),
        _symbol("ts://c", "module", "file:c.ts"),
        _symbol("ts://b#Target", "class", "file:b.ts"),
    ]
    references = [
        {
            "source_file_id": "file:a.ts",
            "target_id": "ts://b#Target",
            "resolution": "internal",
        },
        {
            "source_file_id": "file:b.ts",
            "target_id": "ts://b#Target",
            "resolution": "internal",
        },
        {
            "source_file_id": "file:c.ts",
            "target_id": "ts://b#Target",
            "resolution": "external",
        },
    ]
    file_imports = [
        {
            "source_file_id": "file:b.ts",
            "target_file_id": "file:a.ts",
            "kind": "imports",
        },
        {
            "source_file_id": "file:c.ts",
            "target_file_id": "file:b.ts",
            "kind": "imports",
        },
    ]

    rows = build_impact_files(symbols, references, file_imports)

    by_distance = {(row["file_id"], row["distance"]) for row in rows}
    assert ("file:a.ts", 1) in by_distance
    assert ("file:b.ts", 1) in by_distance
    assert ("file:c.ts", 2) in by_distance
    assert all(row["symbol_id"] == "ts://b#Target" for row in rows)
    # A file reached directly is never re-emitted as a transitive hit.
    assert len({row["file_id"] for row in rows}) == 3


def test_impact_files_skips_unknown_and_module_symbols():
    symbols = [_symbol("ts://a", "module", "file:a.ts")]
    references = [
        {
            "source_file_id": "file:a.ts",
            "target_id": "ts://missing#X",
            "resolution": "internal",
        },
        {
            "source_file_id": "file:a.ts",
            "target_id": "ts://a",
            "resolution": "internal",
        },
    ]

    assert build_impact_files(symbols, references, []) == []
