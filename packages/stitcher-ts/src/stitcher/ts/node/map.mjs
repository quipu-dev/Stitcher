#!/usr/bin/env node
/**
 * TypeScript map extraction.
 *
 * Writes profile rows as JSONL; the Python bridge adds the stable envelope,
 * manifest, and SQLite projection.
 *
 * Usage:
 *   node map.mjs --root <project> --out <dir> --ts-morph-from <package.json> \
 *     [--tsconfig <tsconfig.json>]
 */
import fs from 'node:fs';
import path from 'node:path';

import { collectProject } from './src/collect.mjs';
import { writeJson, writeJsonl } from './src/output.mjs';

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
      'usage: map.mjs --root <project> --out <dir> --ts-morph-from <package.json> [--tsconfig <file>]',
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

  const exportsDir = path.join(out, 'exports');
  fs.mkdirSync(exportsDir, { recursive: true });
  for (const name of ['files', 'symbols', 'references', 'scopes', 'edges']) {
    writeJsonl(path.join(exportsDir, `${name}.jsonl`), result.rows[name]);
  }
  writeJson(path.join(out, 'meta.json'), {
    profile_options: result.profile_options,
    language: result.language,
    counts: {
      files: result.stats.files,
      symbols: result.stats.symbols,
      references: result.stats.references,
      scopes: result.stats.scopes,
      edges: result.stats.edges,
    },
    timing_ms: {
      total: Math.round(result.timing.total * 10) / 10,
    },
  });

  process.stdout.write(
    `mapped ${result.stats.files} files, ${result.stats.symbols} symbols, ` +
      `${result.stats.references} references, ${result.stats.scopes} scopes, ` +
      `${result.stats.edges} edges in ${Math.round(result.timing.total)} ms\n`,
  );
}

try {
  main();
} catch (error) {
  process.stderr.write(`stitcher-ts: ${String(error?.stack || error)}\n`);
  process.exit(2);
}
