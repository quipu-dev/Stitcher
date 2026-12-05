import assert from 'node:assert/strict';
import test from 'node:test';

import {
  isAssetSpecifier,
  isCodeFile,
  isPathAlias,
  isRelativeSpecifier,
} from '../src/constants.mjs';

test('asset specifiers cover Vite queries and non-code files', () => {
  assert.equal(isAssetSpecifier('./styles.css?raw'), true);
  assert.equal(isAssetSpecifier('./worker.ts?worker'), true);
  assert.equal(isAssetSpecifier('../locales/en-US.json'), true);
  assert.equal(isAssetSpecifier('./logo.svg?url'), true);
  assert.equal(isAssetSpecifier('./module.ts'), false);
  assert.equal(isAssetSpecifier('preact'), false);
});

test('code files are recognized by extension', () => {
  assert.equal(isCodeFile('src/a.ts'), true);
  assert.equal(isCodeFile('src/a.tsx'), true);
  assert.equal(isCodeFile('src/a.mts'), true);
  assert.equal(isCodeFile('src/a.mjs'), true);
  assert.equal(isCodeFile('src/a.cjs'), true);
  assert.equal(isCodeFile('src/a.js'), true);
  assert.equal(isCodeFile('src/a.jsx'), true);
  assert.equal(isCodeFile('src/a.json'), false);
});

test('relative and alias specifiers are distinguished from packages', () => {
  assert.equal(isRelativeSpecifier('./a'), true);
  assert.equal(isRelativeSpecifier('../a'), true);
  assert.equal(isRelativeSpecifier('@/a'), false);
  assert.equal(isPathAlias('@/a'), true);
  assert.equal(isPathAlias('@formsight/card-sdk'), false);
});
