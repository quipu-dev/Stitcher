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

import { collectProject } from './src/collect.mjs';
import { writeJson } from './src/output.mjs';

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
  const args = parseArgs(process.argv.slice(2));
  if (!args.root || !args.out || !args['ts-morph-from']) {
    throw new Error(
      'usage: status.mjs --root <project> --out <dir> --ts-morph-from <package.json> [--tsconfig <file>]',
    );
  }

  const root = path.resolve(args.root);
  const out = path.resolve(args.out);
  let tsconfig = null;
  if (args.tsconfig) {
    tsconfig = path.resolve(args.tsconfig);
    if (!fs.existsSync(tsconfig)) {
      throw new Error(`tsconfig not found: ${tsconfig}`);
    }
  } else {
    for (const name of ['tsconfig.json', 'jsconfig.json']) {
      const candidate = path.join(root, name);
      if (fs.existsSync(candidate)) {
        tsconfig = candidate;
        break;
      }
    }
  }
  fs.mkdirSync(out, { recursive: true });

  const result = collectProject({
    root,
    tsconfig,
    tsMorphFrom: path.resolve(args['ts-morph-from']),
    language: args.lang || 'auto',
  });
  const stats = result.stats;

  const meta = {
    schema: 'stitcher.ts.v1',
    language: result.language,
    tool_version: '0.4.0',
    generated_at: new Date().toISOString(),
    project: path.basename(root),
    root: path.basename(root),
    tsconfig: tsconfig ? path.basename(tsconfig) : null,
    timing_ms: {
      load: Math.round(result.timing.load * 10) / 10,
      symbols: Math.round(result.timing.symbols * 10) / 10,
      scopes: Math.round(result.timing.scopes * 10) / 10,
      references: Math.round(result.timing.references * 10) / 10,
      edges: Math.round(result.timing.edges * 10) / 10,
      total: Math.round(result.timing.total * 10) / 10,
    },
    memory_mb: {
      heap_used: Math.round(process.memoryUsage().heapUsed / 1024 / 1024),
    },
    counts: {
      files: stats.files,
      symbols: stats.symbols,
      references: stats.references,
      scopes: stats.scopes,
      edges: stats.edges,
      non_code_internal_files_skipped: stats.skipped_non_code,
      module_specifiers: stats.module_specifiers,
      import_bindings: stats.import_bindings,
      jsx_tags: stats.jsx_tags,
      calls: stats.calls,
    },
    symbol_kinds: stats.symbol_kinds,
    reference_kinds: stats.reference_kinds,
    resolution: {
      module_specifiers: stats.module_resolution,
      import_bindings: stats.import_binding_resolution,
      calls: stats.call_resolution,
      jsx: stats.jsx_resolution,
      import_binding_internal_pct: stats.import_binding_internal_pct,
    },
    unresolved_samples: stats.unresolved_samples.slice(0, 25),
    errors: [],
  };

  writeJson(path.join(out, 'files.json'), result.rows.files);
  writeJson(path.join(out, 'symbols.json'), result.rows.symbols);
  writeJson(path.join(out, 'references.json'), result.rows.references);
  writeJson(path.join(out, 'meta.json'), meta);

  process.stdout.write(
    `projected ${stats.files} files, ${stats.symbols} symbols, ${stats.references} references in ${meta.timing_ms.total} ms\n`,
  );
}

try {
  main();
} catch (error) {
  process.stderr.write(`stitcher-ts: ${String(error?.stack || error)}\n`);
  process.exit(2);
}
