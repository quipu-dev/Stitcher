#!/usr/bin/env node
/**
 * Production TypeScript status projection.
 *
 * Usage:
 *   node status.mjs --root <project> --out <dir> --ts-morph-from <package.json> \
 *     [--tsconfig <tsconfig.json>]
 *
 * Emits files.json, symbols.json, references.json, and meta.json.
 */
import fs from 'node:fs';
import path from 'node:path';
import { performance } from 'node:perf_hooks';

import { CODE_EXT } from './src/constants.mjs';
import { createProject, loadTsMorph, makeIsInternal, makeRel } from './src/project.mjs';
import { collectSymbols } from './src/symbols.mjs';
import { collectReferences } from './src/references.mjs';
import { countBy, sortReferences, sortSymbols, writeJson } from './src/output.mjs';

function parseArgs(argv) {
  const args = {};
  for (let index = 0; index < argv.length; index += 1) {
    const token = argv[index];
    if (!token.startsWith('--')) throw new Error(`unexpected argument: ${token}`);
    const key = token.slice(2);
    const value = argv[index + 1];
    if (!value || value.startsWith('--')) throw new Error(`missing value for ${token}`);
    args[key] = value;
    index += 1;
  }
  return args;
}

function main() {
  const started = performance.now();
  const args = parseArgs(process.argv.slice(2));
  if (!args.root || !args.out || !args['ts-morph-from']) {
    throw new Error(
      'usage: status.mjs --root <project> --out <dir> --ts-morph-from <package.json> [--tsconfig <file>]',
    );
  }

  const root = path.resolve(args.root);
  const out = path.resolve(args.out);
  const tsconfig = path.resolve(args.tsconfig || path.join(root, 'tsconfig.json'));
  if (!fs.existsSync(tsconfig)) {
    throw new Error(`tsconfig not found: ${tsconfig}`);
  }
  fs.mkdirSync(out, { recursive: true });

  const loadStarted = performance.now();
  const tsMorph = loadTsMorph(path.resolve(args['ts-morph-from']));
  const { Node, SyntaxKind, ts } = tsMorph;
  const project = createProject(tsMorph, tsconfig);
  const loadMs = performance.now() - loadStarted;

  const relOf = makeRel(root);
  const isInternal = makeIsInternal(root);
  const allSourceFiles = project.getSourceFiles();
  const sourceFiles = allSourceFiles.filter(
    (sf) => isInternal(sf.getFilePath()) && CODE_EXT.test(sf.getFilePath()),
  );
  const skippedNonCode = allSourceFiles.filter(
    (sf) => isInternal(sf.getFilePath()) && !CODE_EXT.test(sf.getFilePath()),
  ).length;

  const symbolsStarted = performance.now();
  const { symbols, declToId, moduleIdByFile, files } = collectSymbols({
    sourceFiles,
    Node,
    relOf,
  });
  const symbolsMs = performance.now() - symbolsStarted;

  const referencesStarted = performance.now();
  const {
    references,
    moduleSpecifiers,
    importBindings,
    callStats,
    jsxStats,
    unresolvedSamples,
  } = collectReferences({
    sourceFiles,
    Node,
    SyntaxKind,
    project,
    ts,
    symbols,
    declToId,
    moduleIdByFile,
    relOf,
    isInternal,
  });
  const referencesMs = performance.now() - referencesStarted;

  const perFileSymbols = new Map();
  const perFileReferences = new Map();
  for (const symbol of symbols) {
    perFileSymbols.set(symbol.file, (perFileSymbols.get(symbol.file) || 0) + 1);
  }
  for (const reference of references) {
    perFileReferences.set(
      reference.source_file,
      (perFileReferences.get(reference.source_file) || 0) + 1,
    );
  }
  for (const file of files) {
    file.symbols = perFileSymbols.get(file.path) || 0;
    file.references = perFileReferences.get(file.path) || 0;
  }

  const moduleByResolution = Object.create(null);
  for (const item of moduleSpecifiers.values()) {
    moduleByResolution[item.resolution] =
      (moduleByResolution[item.resolution] || 0) + 1;
  }
  const bindingTotal =
    importBindings.internal +
    importBindings.external +
    importBindings.unresolved;

  const meta = {
    schema: 'stitcher.ts.v1',
    tool_version: '0.3.0',
    generated_at: new Date().toISOString(),
    project: path.basename(root),
    root: path.basename(root),
    tsconfig: path.basename(tsconfig),
    timing_ms: {
      load: Math.round(loadMs * 10) / 10,
      symbols: Math.round(symbolsMs * 10) / 10,
      references: Math.round(referencesMs * 10) / 10,
      total: Math.round((performance.now() - started) * 10) / 10,
    },
    memory_mb: {
      heap_used: Math.round(process.memoryUsage().heapUsed / 1024 / 1024),
    },
    counts: {
      files: files.length,
      symbols: symbols.length,
      references: references.length,
      non_code_internal_files_skipped: skippedNonCode,
      module_specifiers: moduleSpecifiers.size,
      import_bindings: bindingTotal,
      jsx_tags: jsxStats.internal + jsxStats.external + jsxStats.unresolved,
      calls: callStats.internal + callStats.external + callStats.unresolved,
    },
    symbol_kinds: countBy(symbols, 'kind'),
    reference_kinds: countBy(references, 'kind'),
    resolution: {
      module_specifiers: moduleByResolution,
      import_bindings: importBindings,
      calls: callStats,
      jsx: jsxStats,
      import_binding_internal_pct: bindingTotal
        ? Math.round((importBindings.internal / bindingTotal) * 1000) / 10
        : 0,
    },
    unresolved_samples: unresolvedSamples.slice(0, 25),
    errors: [],
  };

  writeJson(path.join(out, 'files.json'), [...files].sort((a, b) => a.path.localeCompare(b.path)));
  writeJson(path.join(out, 'symbols.json'), sortSymbols(symbols));
  writeJson(path.join(out, 'references.json'), sortReferences(references));
  writeJson(path.join(out, 'meta.json'), meta);

  process.stdout.write(
    `projected ${files.length} files, ${symbols.length} symbols, ${references.length} references in ${meta.timing_ms.total} ms\n`,
  );
}

try {
  main();
} catch (error) {
  process.stderr.write(`stitcher-ts: ${String(error?.stack || error)}\n`);
  process.exit(2);
}
