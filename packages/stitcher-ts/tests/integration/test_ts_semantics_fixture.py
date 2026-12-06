from __future__ import annotations

import json
import os
import shutil
import sqlite3
from pathlib import Path

import pytest

from stitcher.ts import TypeScriptStatusService

TS_MORPH_FROM = os.environ.get("STITCHER_TEST_TS_MORPH_FROM")
FIXTURE = Path(__file__).resolve().parent.parent / "fixtures" / "ts-semantics"

pytestmark = pytest.mark.skipif(
    not TS_MORPH_FROM or not shutil.which("node"),
    reason="set STITCHER_TEST_TS_MORPH_FROM to a package.json with ts-morph",
)


def _workspace(tmp_path: Path) -> Path:
    root = tmp_path / "ts-semantics"
    shutil.copytree(FIXTURE, root)
    return root


def _export(root: Path, name: str = "map"):
    return TypeScriptStatusService(
        root=root, ts_morph_from=Path(TS_MORPH_FROM), language="ts"
    ).export_map(out_dir=root / ".stitcher" / name, output_format="both")


def _jsonl(target: Path, name: str):
    return [
        json.loads(line)
        for line in (target / "exports" / f"{name}.jsonl").read_text().splitlines()
    ]


def _slice(root: Path, ref: dict) -> str:
    relative = ref["source_file_id"].removeprefix("file:")
    lines = (root / relative).read_text(encoding="utf-8").split("\n")
    start, end = ref["range"]["start"], ref["range"]["end"]
    if start[0] != end[0]:
        return "\n".join([lines[start[0] - 1][start[1] :], *lines[start[0] : end[0] - 1], lines[end[0] - 1][: end[1]]])
    return lines[start[0] - 1][start[1] : end[1]]


@pytest.fixture(scope="module")
def exported(tmp_path_factory):
    root = _workspace(tmp_path_factory.mktemp("ts-semantics"))
    target, manifest = _export(root)
    return root, target, manifest


def test_generic_calls_are_kept(exported):
    root, target, _ = exported
    calls = [
        ref
        for ref in _jsonl(target, "references")
        if ref["kind"] == "call" and ref["local_name"] == "identity"
    ]
    assert calls, "generic internal calls must be recorded"
    assert calls[0]["resolution"] == "internal"
    assert calls[0]["target_id"] == "ts://src/generics.ts#identity"
    assert _slice(root, calls[0]) == "identity"


def test_external_calls_and_instantiations_are_recorded(exported):
    _, target, _ = exported
    references = _jsonl(target, "references")
    external_calls = {
        (ref["local_name"], ref["target_fqn"])
        for ref in references
        if ref["kind"] == "call" and ref["resolution"] == "external"
    }
    assert ("max", "Math.max") in external_calls
    assert ("resolve", "Promise.resolve") in external_calls

    instantiations = [
        ref
        for ref in references
        if ref["kind"] == "instantiate" and ref["resolution"] == "external"
    ]
    assert any(ref["target_fqn"] == "Map" for ref in instantiations)

    edges = _jsonl(target, "edges")
    external_targets = {edge["target"] for edge in edges if edge["resolution"] == "external"}
    assert "external:Math.max" in external_targets
    assert "external:Promise.resolve" in external_targets
    assert "external:Map" in external_targets


def test_import_meta_glob_is_a_dependency(exported):
    _, target, _ = exported
    references = _jsonl(target, "references")
    globs = [ref for ref in references if ref["kind"] == "glob"]
    specs = {ref["module_specifier"] for ref in globs}
    assert specs == {
        "./*.ts",
        "./cards/*.ts",
        "./plans/*.json",
    }
    for ref in globs:
        assert ref["resolution"] == "pattern"
        assert ref["import_kind"] == "glob"
        assert ref["edge_kind"] == "imports"

    edges = _jsonl(target, "edges")
    assert any(
        edge["kind"] == "imports"
        and edge["target"] == "module:./cards/*.ts"
        and edge["resolution"] == "pattern"
        for edge in edges
    )


def test_as_const_does_not_create_type_refs_or_unresolved(exported):
    _, target, _ = exported
    references = _jsonl(target, "references")
    assert not [
        ref
        for ref in references
        if ref["kind"] == "type" and ref["local_name"] == "const"
    ]
    assert not [
        ref
        for ref in references
        if ref["resolution"] == "unresolved" and ref["local_name"] == "const"
    ]


def test_export_clause_and_reexport_are_distinct(exported):
    root, target, _ = exported
    references = _jsonl(target, "references")
    clauses = [ref for ref in references if ref["kind"] == "export_clause"]
    reexports = [ref for ref in references if ref["kind"] == "reexport"]

    renamed = [ref for ref in clauses if ref["local_name"] == "renamed"]
    assert renamed
    assert renamed[0]["imported_name"] == "aliased"
    assert _slice(root, renamed[0]) == "aliased"

    shared_alias = [ref for ref in reexports if ref["local_name"] == "sharedAlias"]
    assert shared_alias
    assert _slice(root, shared_alias[0]) == "shared"
    assert shared_alias[0]["imported_name"] == "shared"
    assert shared_alias[0]["module_specifier"] == "./shared"

    stars = [ref for ref in reexports if ref["imported_name"] == "*"]
    assert stars and stars[0]["is_reexport"] is True

    edges = _jsonl(target, "edges")
    assert any(
        edge["kind"] == "exports"
        and edge["target"] == "ts://src/exports.ts#localValue"
        for edge in edges
    )


def test_side_effect_import_has_null_imported_name(exported):
    _, target, _ = exported
    side_effects = [
        ref
        for ref in _jsonl(target, "references")
        if ref["kind"] == "import" and ref["module_specifier"] == "./styles.css"
    ]
    assert side_effects
    assert side_effects[0]["imported_name"] is None
    assert side_effects[0]["import_kind"] == "side_effect"
    assert side_effects[0]["resolution"] == "asset"


def test_ranges_slice_to_names(exported):
    root, target, _ = exported
    references = _jsonl(target, "references")
    checked = 0
    for ref in references:
        if ref["kind"] not in {"call", "type", "jsx", "heritage", "instantiate"}:
            continue
        if not ref["local_name"]:
            continue
        assert _slice(root, ref) == ref["local_name"], ref
        checked += 1
    assert checked >= 10


def test_constructor_range_covers_keyword(exported):
    root, target, _ = exported
    constructors = [
        symbol
        for symbol in _jsonl(target, "symbols")
        if symbol["kind"] == "constructor"
    ]
    assert constructors
    for symbol in constructors:
        lines = (root / symbol["file_id"].removeprefix("file:")).read_text(
            encoding="utf-8"
        ).split("\n")
        start, end = symbol["range"]["start"], symbol["range"]["end"]
        assert lines[start[0] - 1][start[1] : end[1]] == "constructor"


def test_lines_match_splitlines_and_module_range(exported):
    root, target, _ = exported
    files = _jsonl(target, "files")
    symbols = _jsonl(target, "symbols")
    modules = {symbol["file_id"]: symbol for symbol in symbols if symbol["kind"] == "module"}
    for row in files:
        text = (root / row["path"]).read_text(encoding="utf-8")
        assert row["lines"] == len(text.splitlines())
        module = modules[row["id"]]
        assert module["range"]["start"] == [1, 0]
        if row["lines"]:
            last = text.split("\n")[row["lines"] - 1]
            assert module["range"]["end"] == [row["lines"], len(last)]
        else:
            assert module["range"]["end"] == [1, 0]


def test_module_kind_is_esm(exported):
    _, target, _ = exported
    files = _jsonl(target, "files")
    assert files
    assert {row["module_kind"] for row in files} == {"esm"}


def test_scopes_have_stable_kind_and_anchor(exported):
    _, target, _ = exported
    scopes = _jsonl(target, "scopes")
    assert scopes
    for scope in scopes:
        assert scope["id_kind"] in {"named", "anonymous"}
        assert scope["anchor_symbol_id"]
    arrows = [scope for scope in scopes if "<arrow>" in scope["id"]]
    assert arrows
    assert all(scope["id_kind"] == "anonymous" for scope in arrows)


def test_manifest_v2_metadata_and_checksums(exported):
    _, target, manifest = exported
    assert manifest.profile == "stitcher.map.typescript.v3"
    data = json.loads((target / "manifest.json").read_text())
    assert data["schema"] == "stitcher.map.v1"
    assert data["profile"] == "stitcher.map.typescript.v3"
    assert "glob_dependencies" in data["capabilities"]
    assert "glob_expansion" in data["unsupported"]
    assert "aliases" not in data["capabilities"]
    assert data["profile_options"]["scope"]["include"] == ["src"]
    assert data["profile_options"]["call_scope"] == "all"
    coverage = data["profile_options"]["call_coverage"]
    assert coverage["internal"] > 0
    assert coverage["external"] > 0
    assert coverage["glob"] == 3
    for name, meta in data["exports_meta"].items():
        payload = (target / meta["path"]).read_bytes()
        assert meta["bytes"] == len(payload)
        assert meta["rows"] == len(payload.splitlines())
        assert len(meta["sha256"]) == 64


def test_sqlite_v2_schema(exported):
    _, target, _ = exported
    conn = sqlite3.connect(str(target / "index.sqlite"))
    try:
        symbol_columns = {
            row[1] for row in conn.execute("PRAGMA table_info(symbols)")
        }
        assert "alias_target_id" not in symbol_columns
        scope_columns = {row[1] for row in conn.execute("PRAGMA table_info(scopes)")}
        assert {"id_kind", "anchor_symbol_id"} <= scope_columns
        binding_columns = {
            row[1] for row in conn.execute("PRAGMA table_info(scope_bindings)")
        }
        assert "target_fqn" not in binding_columns
        assert (
            conn.execute(
                "SELECT COUNT(*) FROM scopes WHERE id_kind = 'anonymous'"
            ).fetchone()[0]
            > 0
        )
    finally:
        conn.close()


def test_export_is_deterministic(exported):
    root, first, _ = exported
    second, _ = _export(root, "map-again")
    for name in ("files", "symbols", "references", "scopes", "edges"):
        assert (first / "exports" / f"{name}.jsonl").read_bytes() == (
            second / "exports" / f"{name}.jsonl"
        ).read_bytes()
    manifest_a = json.loads((first / "manifest.json").read_text())
    manifest_b = json.loads((second / "manifest.json").read_text())
    manifest_a.pop("generated_at")
    manifest_b.pop("generated_at")
    assert manifest_a == manifest_b
