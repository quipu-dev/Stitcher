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


FILES = {
    "src/mod.ts": "export class OldHelper {\n  run(): number { return 1; }\n}\n",
    "src/other.ts": (
        "import { OldHelper } from './mod';\n"
        "export class Other extends OldHelper {}\n"
    ),
    "src/index.ts": "export { OldHelper } from './mod';\n",
    "src/app.ts": (
        "import { OldHelper as Helper } from './mod';\n"
        "import { Other } from './other';\n"
        "export function use(value: Other) {\n"
        "  const helper = new Helper();\n"
        "  return helper.run();\n"
        "}\n"
    ),
}


def _workspace(tmp_path: Path) -> Path:
    root = tmp_path / "workflow"
    for relative, content in FILES.items():
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
    (root / "package.json").write_text(
        json.dumps({"name": "workflow", "version": "0.1.0"}), encoding="utf-8"
    )
    (root / "tsconfig.json").write_text(
        json.dumps(
            {
                "compilerOptions": {
                    "target": "ES2022",
                    "module": "ESNext",
                    "moduleResolution": "Bundler",
                    "strict": True,
                    "skipLibCheck": True,
                },
                "include": ["src"],
            }
        ),
        encoding="utf-8",
    )
    TypeScriptStatusService(
        root=root, ts_morph_from=Path(TS_MORPH_FROM)
    ).export_map(out_dir=root / ".stitcher" / "map")
    return root


def _run_node(root: Path, script: str) -> None:
    (root / "apply.mjs").write_text(script, encoding="utf-8")
    result = subprocess.run(
        [shutil.which("node"), "apply.mjs"],
        cwd=root,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stdout + result.stderr


def _tsc(root: Path) -> None:
    tsc = Path(TS_MORPH_FROM).parent / "node_modules" / "typescript" / "bin" / "tsc"
    if not tsc.is_file():
        return
    result = subprocess.run(
        [shutil.which("node"), str(tsc), "--noEmit", "-p", "tsconfig.json"],
        cwd=root,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stdout + result.stderr


RENAME_SCRIPT = r"""
import fs from 'node:fs';
import path from 'node:path';

const root = process.cwd();
const exportsDir = path.join(root, '.stitcher', 'map', 'exports');
const oldName = 'OldHelper';
const newName = 'NewHelper';

function load(name) {
  return fs.readFileSync(path.join(exportsDir, `${name}.jsonl`), 'utf8')
    .split('\n')
    .filter(Boolean)
    .map((line) => JSON.parse(line));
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
  sites.set(
    `${symbol.file_id}:${symbol.range.start.join(',')}`,
    { fileId: symbol.file_id, range: symbol.range },
  );
}
for (const ref of references) {
  if (ref.target_id !== target.id) continue;
  const isImportSite =
    ref.edge_kind === 'imports' && ref.imported_name === oldName;
  if (ref.local_name !== null && ref.local_name !== oldName && !isImportSite) {
    continue;
  }
  sites.set(
    `${ref.source_file_id}:${ref.range.start.join(',')}`,
    { fileId: ref.source_file_id, range: ref.range },
  );
}

const byFile = new Map();
for (const site of sites.values()) {
  if (!byFile.has(site.fileId)) byFile.set(site.fileId, []);
  byFile.get(site.fileId).push(site.range);
}

for (const [fileId, ranges] of byFile) {
  const file = path.join(root, fileId.slice('file:'.length));
  let text = fs.readFileSync(file, 'utf8');
  const lines = text.split(/\n/);
  const offsets = [0];
  for (let i = 0; i < lines.length; i += 1) {
    offsets.push(offsets[i] + lines[i].length + 1);
  }
  const edits = ranges.map((range) => {
    const start = offsets[range.start[0] - 1] + range.start[1];
    const end = offsets[range.end[0] - 1] + range.end[1];
    return [start, end];
  });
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
const oldSpec = './mod';
const newSpec = './core/mod';

const references = fs.readFileSync(
  path.join(exportsDir, 'references.jsonl'),
  'utf8',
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
  for (let i = 0; i < lines.length; i += 1) {
    offsets.push(offsets[i] + lines[i].length + 1);
  }
  const edits = ranges.map((range) => {
    const start = offsets[range.start[0] - 1] + range.start[1];
    const end = offsets[range.end[0] - 1] + range.end[1];
    return [start, end];
  });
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

const source = path.join(root, 'src', 'mod.ts');
const target = path.join(root, 'src', 'core', 'mod.ts');
fs.mkdirSync(path.dirname(target), { recursive: true });
fs.renameSync(source, target);
"""


def test_typescript_rename_with_map_only(tmp_path):
    root = _workspace(tmp_path)
    _run_node(root, RENAME_SCRIPT)

    assert 'class NewHelper' in (root / 'src/mod.ts').read_text()
    assert 'NewHelper as Helper' in (root / 'src/app.ts').read_text()
    assert 'new Helper()' in (root / 'src/app.ts').read_text()
    assert 'NewHelper' in (root / 'src/other.ts').read_text()
    assert 'NewHelper' in (root / 'src/index.ts').read_text()
    _tsc(root)


def test_typescript_move_with_map_only(tmp_path):
    root = _workspace(tmp_path)
    _run_node(root, MOVE_SCRIPT)

    assert not (root / 'src/mod.ts').exists()
    assert (root / 'src/core/mod.ts').exists()
    for relative in ('src/app.ts', 'src/other.ts', 'src/index.ts'):
        assert './core/mod' in (root / relative).read_text()
    _tsc(root)
