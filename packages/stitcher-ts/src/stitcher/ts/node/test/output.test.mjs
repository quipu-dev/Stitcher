import assert from 'node:assert/strict';
import test from 'node:test';

import { countBy, sortReferences, sortSymbols } from '../src/output.mjs';

test('symbols are sorted deterministically', () => {
  const symbols = [
    { id: 'b', file_id: 'file:b.ts', range: { start: [2, 1] }, logical_path: 'B' },
    { id: 'a', file_id: 'file:a.ts', range: { start: [2, 1] }, logical_path: 'A' },
    { id: 'a2', file_id: 'file:a.ts', range: { start: [1, 1] }, logical_path: 'A2' },
  ];
  assert.deepEqual(
    sortSymbols(symbols).map((symbol) => symbol.id),
    ['a2', 'a', 'b'],
  );
});

test('references are sorted deterministically', () => {
  const references = [
    {
      source_file_id: 'file:b.ts',
      range: { start: [2, 1], end: [2, 2] },
      kind: 'import',
      target_id: null,
    },
    {
      source_file_id: 'file:a.ts',
      range: { start: [2, 1], end: [2, 2] },
      kind: 'import',
      target_id: 'x',
    },
    {
      source_file_id: 'file:a.ts',
      range: { start: [1, 1], end: [1, 2] },
      kind: 'import',
      target_id: null,
    },
  ];
  assert.deepEqual(
    sortReferences(references).map((reference) => reference.source_file_id),
    ['file:a.ts', 'file:a.ts', 'file:b.ts'],
  );
});

test('counts are stable', () => {
  assert.deepEqual(
    countBy([{ kind: 'a' }, { kind: 'a' }, { kind: 'b' }], 'kind'),
    { a: 2, b: 1 },
  );
});
