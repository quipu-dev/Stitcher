import assert from 'node:assert/strict';
import test from 'node:test';

import { classifyDeclaration, classifyModule } from '../src/classify.mjs';

const root = '/project';
const deps = {
  isInternal: (filePath) =>
    filePath.startsWith(`${root}/`) && !filePath.includes('/node_modules/'),
  project: { getCompilerOptions: () => ({}) },
  ts: { resolveModuleName: () => ({}) },
};

test('assets are classified before resolution', () => {
  assert.equal(
    classifyModule('./styles.css?raw', null, `${root}/src/a.ts`, deps),
    'asset',
  );
  assert.equal(
    classifyModule('../locales/en.json', null, `${root}/src/a.ts`, deps),
    'asset',
  );
});

test('loaded internal and external modules are classified', () => {
  const internal = { getFilePath: () => `${root}/src/b.ts` };
  const external = {
    getFilePath: () => '/project/node_modules/preact/index.d.ts',
  };
  assert.equal(
    classifyModule('./b', internal, `${root}/src/a.ts`, deps),
    'internal',
  );
  assert.equal(
    classifyModule('preact', external, `${root}/src/a.ts`, deps),
    'external',
  );
});

test('unresolved relative and alias imports stay visible', () => {
  assert.equal(
    classifyModule('./missing', null, `${root}/src/a.ts`, deps),
    'unresolved',
  );
  assert.equal(
    classifyModule('@/missing', null, `${root}/src/a.ts`, deps),
    'unresolved',
  );
  assert.equal(
    classifyModule('preact', null, `${root}/src/a.ts`, deps),
    'external',
  );
});

test('declaration classification distinguishes internal, external, asset', () => {
  assert.equal(classifyDeclaration(`${root}/src/a.ts`, deps.isInternal), 'internal');
  assert.equal(
    classifyDeclaration('/project/node_modules/preact/index.d.ts', deps.isInternal),
    'external',
  );
  assert.equal(classifyDeclaration(`${root}/src/a.json`, deps.isInternal), 'asset');
  assert.equal(classifyDeclaration(null, deps.isInternal), 'unresolved');
});
