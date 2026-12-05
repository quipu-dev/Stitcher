from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from stitcher.ts import TypeScriptStatusService

TS_MORPH_FROM = os.environ.get("STITCHER_TEST_TS_MORPH_FROM")
pytestmark = pytest.mark.skipif(
    not TS_MORPH_FROM or not shutil.which("node"),
    reason="set STITCHER_TEST_TS_MORPH_FROM to a package.json with ts-morph",
)


def _write(root: Path, relative: str, content: str) -> None:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def _export(root: Path, language: str = "js"):
    return TypeScriptStatusService(
        root=root, ts_morph_from=Path(TS_MORPH_FROM), language=language
    ).export_map(out_dir=root / ".stitcher" / "map", output_format="both")


def _jsonl(path: Path):
    return [json.loads(line) for line in path.read_text().splitlines()]


def test_javascript_esm_map_without_config(tmp_path):
    root = tmp_path / "esm"
    _write(root, "package.json", json.dumps({"name": "esm", "type": "module"}))
    _write(
        root,
        "src/mod.js",
        "export class OldHelper {\n  run() { return 1; }\n}\n",
    )
    _write(
        root,
        "src/app.js",
        "import { OldHelper as Helper } from './mod.js';\n"
        "export function use() {\n"
        "  const helper = new Helper();\n"
        "  return helper.run();\n"
        "}\n",
    )
    _write(root, "src/types.d.ts", "export interface Shape { value: number }\n")

    target, manifest = _export(root)
    data = json.loads((target / "manifest.json").read_text())
    assert data["language"] == "javascript"
    assert data["profile_options"]["config_source"] == "synthesized"
    assert data["profile_options"]["source_languages"] == ["javascript"]
    assert data["counts"]["files"] == 3  # package.json is not a source file
    assert data["counts"]["symbols"] >= 3
    assert data["counts"]["scopes"] >= 3

    files = {row["path"]: row for row in _jsonl(target / "exports/files.jsonl")}
    assert files["src/mod.js"]["module_kind"] == "esm"

    references = _jsonl(target / "exports/references.jsonl")
    import_ref = [
        ref
        for ref in references
        if ref.get("module_specifier") == "./mod.js"
        and ref.get("imported_name") == "OldHelper"
    ]
    assert import_ref
    assert import_ref[0]["import_kind"] == "named"
    assert import_ref[0]["local_name"] == "Helper"
    assert import_ref[0]["resolution"] == "internal"
    assert any(ref["kind"] == "instantiate" for ref in references)
    assert any(ref["kind"] == "call" for ref in references)


def test_javascript_commonjs_map(tmp_path):
    root = tmp_path / "cjs"
    _write(root, "package.json", json.dumps({"name": "cjs", "version": "0.1.0"}))
    _write(
        root,
        "src/a.js",
        "function OldHelper() {}\nmodule.exports = { OldHelper };\n",
    )
    _write(
        root,
        "src/b.js",
        "const { OldHelper } = require('./a');\n"
        "module.exports = { OldHelper };\n",
    )
    _write(
        root,
        "src/c.js",
        "const a = require('./a');\nexports.foo = a.OldHelper;\n",
    )
    _write(root, "src/esm.mjs", "export const M = 1;\n")
    _write(root, "src/cjs.cjs", "module.exports = { C: 1 };\n")

    target, manifest = _export(root)
    data = json.loads((target / "manifest.json").read_text())
    assert data["language"] == "javascript"
    assert data["profile_options"]["module_resolution"] == "node10"

    files = {row["path"]: row for row in _jsonl(target / "exports/files.jsonl")}
    assert files["src/a.js"]["module_kind"] == "commonjs"
    assert files["src/esm.mjs"]["module_kind"] == "esm"
    assert files["src/cjs.cjs"]["module_kind"] == "commonjs"

    scopes = {row["id"]: row for row in _jsonl(target / "exports/scopes.jsonl")}
    module_scope = scopes["scope:src/a.js:module"]
    for name in ("require", "module", "exports", "__filename", "__dirname"):
        assert name in module_scope["bindings"]

    references = _jsonl(target / "exports/references.jsonl")
    require_refs = [ref for ref in references if ref["import_kind"] == "require"]
    assert require_refs
    assert any(
        ref["module_specifier"] == "./a"
        and ref["imported_name"] == "OldHelper"
        and ref["resolution"] == "internal"
        for ref in require_refs
    )
    export_refs = [ref for ref in references if ref["kind"] == "export_clause"]
    assert export_refs
    assert any(
        ref["imported_name"] == "OldHelper"
        and ref["target_id"] == "ts://src/a.js#OldHelper"
        for ref in export_refs
    )
    assert any(
        ref["imported_name"] == "foo"
        and ref["target_id"] == "ts://src/a.js#OldHelper"
        for ref in export_refs
    )

    edge_kinds = {edge["kind"] for edge in _jsonl(target / "exports/edges.jsonl")}
    assert {"imports", "exports", "contains"} <= edge_kinds
    assert manifest.language == "javascript"


RENAME_SCRIPT = r"""
import fs from 'node:fs';
import path from 'node:path';

const root = process.cwd();
const exportsDir = path.join(root, '.stitcher', 'map', 'exports');
const oldName = 'OldHelper';
const newName = 'NewHelper';

function load(name) {
  return fs.readFileSync(path.join(exportsDir, `${name}.jsonl`), 'utf8')
    .split('\n').filter(Boolean).map((line) => JSON.parse(line));
}

const symbols = load('symbols');
const references = load('references');
const target = symbols.find(
  (symbol) => symbol.canonical_fqn.endsWith('#OldHelper') && symbol.kind === 'class',
);
if (!target) throw new Error('target symbol not found');

const sites = new Map();
for (const symbol of symbols) {
  if (symbol.id !== target.id) continue;
  sites.set(`${symbol.file_id}:${symbol.range.start.join(',')}`, symbol.range);
}
for (const ref of references) {
  if (ref.target_id !== target.id) continue;
  const isImportSite = ref.edge_kind === 'imports' && ref.imported_name === oldName;
  if (ref.local_name !== null && ref.local_name !== oldName && !isImportSite) continue;
  sites.set(`${ref.source_file_id}:${ref.range.start.join(',')}`, ref.range);
}

const byFile = new Map();
for (const [key, range] of sites) {
  const fileId = key.slice(0, key.lastIndexOf(':'));
  if (!byFile.has(fileId)) byFile.set(fileId, []);
  byFile.get(fileId).push(range);
}

for (const [fileId, ranges] of byFile) {
  const file = path.join(root, fileId.slice('file:'.length));
  let text = fs.readFileSync(file, 'utf8');
  const lines = text.split(/\n/);
  const offsets = [0];
  for (let i = 0; i < lines.length; i += 1) offsets.push(offsets[i] + lines[i].length + 1);
  const edits = ranges.map((range) => [
    offsets[range.start[0] - 1] + range.start[1],
    offsets[range.end[0] - 1] + range.end[1],
  ]);
  for (const [start, end] of edits.sort((a, b) => b[0] - a[0])) {
    if (text.slice(start, end) !== oldName) {
      throw new Error(`unexpected slice ${text.slice(start, end)} in ${file}`);
    }
    text = text.slice(0, start) + newName + text.slice(end);
  }
  fs.writeFileSync(file, text);
}
"""


MOVE_SCRIPT = r"""
import fs from 'node:fs';
import path from 'node:path';

const root = process.cwd();
const exportsDir = path.join(root, '.stitcher', 'map', 'exports');
const oldSpec = './mod.js';
const newSpec = './core/mod.js';

const references = fs.readFileSync(
  path.join(exportsDir, 'references.jsonl'), 'utf8',
).split('\n').filter(Boolean).map((line) => JSON.parse(line));

const byFile = new Map();
for (const ref of references) {
  if (ref.module_specifier !== oldSpec || !ref.module_specifier_range) continue;
  if (!byFile.has(ref.source_file_id)) byFile.set(ref.source_file_id, []);
  byFile.get(ref.source_file_id).push(ref.module_specifier_range);
}

for (const [fileId, ranges] of byFile) {
  const file = path.join(root, fileId.slice('file:'.length));
  let text = fs.readFileSync(file, 'utf8');
  const lines = text.split(/\n/);
  const offsets = [0];
  for (let i = 0; i < lines.length; i += 1) offsets.push(offsets[i] + lines[i].length + 1);
  const edits = ranges.map((range) => [
    offsets[range.start[0] - 1] + range.start[1],
    offsets[range.end[0] - 1] + range.end[1],
  ]);
  for (const [start, end] of edits.sort((a, b) => b[0] - a[0])) {
    const slice = text.slice(start, end);
    const quote = slice[0];
    if (slice !== `${quote}${oldSpec}${quote}`) {
      throw new Error(`unexpected specifier ${slice} in ${file}`);
    }
    text = text.slice(0, start) + `${quote}${newSpec}${quote}` + text.slice(end);
  }
  fs.writeFileSync(file, text);
}

const source = path.join(root, 'src', 'mod.js');
const target = path.join(root, 'src', 'core', 'mod.js');
fs.mkdirSync(path.dirname(target), { recursive: true });
fs.renameSync(source, target);
"""


def _run_node(root: Path, script: str) -> None:
    (root / "apply.mjs").write_text(script, encoding="utf-8")
    result = subprocess.run(
        [shutil.which("node"), "apply.mjs"],
        cwd=root,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stdout + result.stderr


def _import_smoke(root: Path) -> None:
    result = subprocess.run(
        [
            shutil.which("node"),
            "--input-type=module",
            "-e",
            "await import('./src/app.js')",
        ],
        cwd=root,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stdout + result.stderr


def test_javascript_rename_with_map_only(tmp_path):
    root = tmp_path / "rename"
    _write(root, "package.json", json.dumps({"name": "rename", "type": "module"}))
    _write(
        root,
        "src/mod.js",
        "export class OldHelper {}\n",
    )
    _write(
        root,
        "src/app.js",
        "import { OldHelper as Helper } from './mod.js';\n"
        "export function use() { return new Helper(); }\n",
    )
    _export(root)
    _run_node(root, RENAME_SCRIPT)

    assert "class NewHelper" in (root / "src/mod.js").read_text()
    assert "NewHelper as Helper" in (root / "src/app.js").read_text()
    assert "new Helper()" in (root / "src/app.js").read_text()
    _import_smoke(root)


def test_javascript_move_with_map_only(tmp_path):
    root = tmp_path / "move"
    _write(root, "package.json", json.dumps({"name": "move", "type": "module"}))
    _write(root, "src/mod.js", "export class OldHelper {}\n")
    _write(
        root,
        "src/app.js",
        "import { OldHelper } from './mod.js';\n"
        "export function use() { return new OldHelper(); }\n",
    )
    _export(root)
    _run_node(root, MOVE_SCRIPT)

    assert not (root / "src/mod.js").exists()
    assert (root / "src/core/mod.js").exists()
    assert "./core/mod.js" in (root / "src/app.js").read_text()
    _import_smoke(root)
