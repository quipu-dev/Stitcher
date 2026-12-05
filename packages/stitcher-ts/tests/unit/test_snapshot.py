import json

from stitcher.ts.snapshot import snapshot_from_dir


def _write(path, data):
    path.write_text(json.dumps(data), encoding="utf-8")


def test_snapshot_normalizes_resolution_and_tests(tmp_path):
    out = tmp_path / "out"
    out.mkdir()
    _write(
        out / "files.json",
        [
            {"path": "src/a.ts", "bytes": 10, "lines": 1},
            {"path": "src/a.test.ts", "bytes": 5, "lines": 1},
        ],
    )
    _write(
        out / "symbols.json",
        [
            {
                "id": "ts://src/a.ts#A",
                "file": "src/a.ts",
                "name": "A",
                "kind": "class",
                "logical_path": "A",
                "canonical_fqn": "src/a#A",
                "exported": True,
                "lineno": 1,
                "end_lineno": 1,
            },
            {
                "id": "ts://src/a.test.ts#T",
                "file": "src/a.test.ts",
                "name": "T",
                "kind": "function",
                "logical_path": "T",
                "canonical_fqn": "src/a.test#T",
                "exported": False,
                "lineno": 1,
                "end_lineno": 1,
            },
        ],
    )
    _write(
        out / "references.json",
        [
            {
                "source_file": "src/a.ts",
                "kind": "import",
                "resolution": "internal",
                "target_id": "ts://src/a.ts#A",
                "lineno": 1,
            },
            {
                "source_file": "src/a.ts",
                "kind": "import",
                "resolution": "external",
                "lineno": 2,
            },
            {
                "source_file": "src/a.ts",
                "kind": "import",
                "resolution": "asset",
                "lineno": 3,
            },
            {
                "source_file": "src/a.test.ts",
                "kind": "import",
                "resolution": "internal",
                "lineno": 1,
            },
        ],
    )

    snapshot = snapshot_from_dir(out, tmp_path)

    assert snapshot.language == "typescript"
    assert [file.path for file in snapshot.files] == ["src/a.ts"]
    assert [symbol.name for symbol in snapshot.symbols] == ["A"]
    assert len(snapshot.references) == 3
    assert snapshot.references[1].resolution == "external"
    assert snapshot.asset_reference_count == 1
    assert snapshot.external_reference_count == 1
    assert snapshot.test_file_count == 1
    assert snapshot.test_reference_count == 1


def test_snapshot_can_include_tests(tmp_path):
    out = tmp_path / "out"
    out.mkdir()
    _write(out / "files.json", [{"path": "src/a.test.ts", "bytes": 1, "lines": 1}])
    _write(out / "symbols.json", [])
    _write(out / "references.json", [])

    snapshot = snapshot_from_dir(out, tmp_path, include_tests=True)

    assert [file.path for file in snapshot.files] == ["src/a.test.ts"]
