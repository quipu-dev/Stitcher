import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import test from 'node:test';

import { collectEdges } from '../src/edges.mjs';
import {
  compareText,
  sortReferences,
  sortSymbols,
  writeJsonl,
} from '../src/output.mjs';
import {
  isDeclarationFile,
  isGeneratedFile,
  isTestFile,
} from '../src/constants.mjs';

test('compareText is locale independent', () => {
  assert.deepEqual(['b', 'A', 'a'].sort(compareText), ['A', 'a', 'b']);
  assert.equal(compareText('a', 'a'), 0);
});

test('writeJsonl writes one compact object per line', () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'stitcher-map-'));
  try {
    const file = path.join(dir, 'rows.jsonl');
    const count = writeJsonl(file, [{ b: 2, a: 1 }, { a: 3 }]);
    const lines = fs.readFileSync(file, 'utf8').trim().split('\n');
    assert.equal(count, 2);
    assert.equal(lines[0], '{"a":1,"b":2}');
    assert.equal(lines[1], '{"a":3}');
  } finally {
    fs.rmSync(dir, { recursive: true, force: true });
  }
});

test('symbols and references sort by file, range, then id', () => {
  const symbols = [
    { id: 'b', file_id: 'file:b.ts', logical_path: 'B', range: { start: [1, 0] } },
    { id: 'a', file_id: 'file:a.ts', logical_path: 'A', range: { start: [1, 0] } },
  ];
  assert.deepEqual(
    sortSymbols(symbols).map((item) => item.id),
    ['a', 'b'],
  );
  const refs = [
    {
      source_file_id: 'file:a.ts',
      range: { start: [2, 0], end: [2, 1] },
      kind: 'import',
      target_id: 'b',
    },
    {
      source_file_id: 'file:a.ts',
      range: { start: [1, 0], end: [1, 1] },
      kind: 'import',
      target_id: 'a',
    },
  ];
  assert.deepEqual(
    sortReferences(refs).map((item) => item.target_id),
    ['a', 'b'],
  );
});

test('edge derivation keeps exports, reexports and imports distinct', () => {
  const symbols = [
    {
      id: 'ts://src/mod.ts#Old',
      file_id: 'file:src/mod.ts',
      kind: 'class',
      range: { start: [1, 0], end: [1, 3] },
      scope_id: 'scope:src/mod.ts:module',
      exported: true,
    },
  ];
  const references = [
    {
      source_file_id: 'file:src/app.ts',
      target_id: 'ts://src/mod.ts#Old',
      edge_kind: 'imports',
      range: { start: [1, 0], end: [1, 3] },
      resolution: 'internal',
      scope_id: 'scope:src/app.ts:module',
      module_specifier: './mod',
      imported_name: 'Old',
      local_name: 'Old',
      is_type_only: false,
      is_reexport: false,
      import_kind: 'named',
    },
    {
      source_file_id: 'file:src/index.ts',
      target_id: 'ts://src/mod.ts#Old',
      edge_kind: 'exports',
      range: { start: [2, 0], end: [2, 3] },
      resolution: 'internal',
      scope_id: 'scope:src/index.ts:module',
      module_specifier: './mod',
      imported_name: 'Old',
      local_name: 'Old',
      is_type_only: false,
      is_reexport: true,
      import_kind: null,
    },
  ];
  const edges = collectEdges({ symbols, references });
  assert.ok(edges.some((edge) => edge.kind === 'contains'));
  assert.ok(edges.some((edge) => edge.kind === 'exports' && !edge.is_reexport));
  assert.ok(
    edges.some((edge) => edge.kind === 'exports' && edge.is_reexport),
  );
  assert.ok(edges.some((edge) => edge.kind === 'imports'));
  assert.equal(
    edges.filter((edge) => edge.kind === 'imports').length,
    1,
  );
});

test('file classification helpers', () => {
  assert.equal(isDeclarationFile('src/types.d.ts'), true);
  assert.equal(isDeclarationFile('src/app.ts'), false);
  assert.equal(isGeneratedFile('src/generated/api.ts', ''), true);
  assert.equal(isGeneratedFile('src/app.ts', '// @generated\n'), true);
  assert.equal(isGeneratedFile('src/app.ts', 'export const x = 1;'), false);
  assert.equal(isTestFile('src/app.test.ts'), true);
  assert.equal(isTestFile('src/app.ts'), false);
});
