import assert from 'node:assert/strict';
import test from 'node:test';

import { countBy, sortReferences, sortSymbols } from '../src/output.mjs';

test('symbols are sorted deterministically', () => {
  const symbols = [
    { id: 'b', file: 'b.ts', lineno: 2, col_offset: 1, logical_path: 'B' },
    { id: 'a', file: 'a.ts', lineno: 2, col_offset: 1, logical_path: 'A' },
    { id: 'a2', file: 'a.ts', lineno: 1, col_offset: 1, logical_path: 'A2' },
  ];
  assert.deepEqual(
    sortSymbols(symbols).map((symbol) => symbol.id),
    ['a2', 'a', 'b'],
  );
});

test('references are sorted deterministically', () => {
  const references = [
    { source_file: 'b.ts', lineno: 2, col_offset: 1, kind: 'import', target_id: null },
    { source_file: 'a.ts', lineno: 2, col_offset: 1, kind: 'import', target_id: 'x' },
    { source_file: 'a.ts', lineno: 1, col_offset: 1, kind: 'import', target_id: null },
  ];
  assert.deepEqual(
    sortReferences(references).map((reference) => reference.source_file),
    ['a.ts', 'a.ts', 'b.ts'],
  );
});

test('counts are stable', () => {
  assert.deepEqual(
    countBy([{ kind: 'a' }, { kind: 'a' }, { kind: 'b' }], 'kind'),
    { a: 2, b: 1 },
  );
});
