import fs from 'node:fs';
import { createRequire } from 'node:module';
import path from 'node:path';

export function loadTsMorph(tsMorphFrom) {
  const require = createRequire(tsMorphFrom);
  return require('ts-morph');
}

export function createProject(tsMorph, tsconfigPath, overrides = {}) {
  return new tsMorph.Project({
    tsConfigFilePath: tsconfigPath,
    skipAddingFilesFromTsConfig: false,
    compilerOptions: { skipLibCheck: true, ...overrides },
  });
}

export function makeRel(root) {
  return (filePath) => path.relative(root, filePath).split(path.sep).join('/');
}

export function makeIsInternal(root) {
  const rootWithSep = root.endsWith(path.sep) ? root : root + path.sep;
  return (filePath) =>
    filePath.startsWith(rootWithSep) &&
    !filePath.includes(`${path.sep}node_modules${path.sep}`);
}

/** Resolve the nearest package.json `name` for a file. */
export function makePackageOf(root) {
  const rootResolved = path.resolve(root);
  const cache = new Map();

  const packageName = (dir) => {
    if (cache.has(dir)) return cache.get(dir);
    let name = null;
    try {
      const parsed = JSON.parse(
        fs.readFileSync(path.join(dir, 'package.json'), 'utf8'),
      );
      if (typeof parsed.name === 'string' && parsed.name) name = parsed.name;
    } catch {
      // Not every directory has a package.json.
    }
    cache.set(dir, name);
    return name;
  };

  return (filePath) => {
    let dir = path.dirname(path.resolve(filePath));
    while (dir === rootResolved || dir.startsWith(`${rootResolved}${path.sep}`)) {
      const name = packageName(dir);
      if (name) return name;
      const parent = path.dirname(dir);
      if (parent === dir) break;
      dir = parent;
    }
    return null;
  };
}

const SKIP_DIRS = new Set([
  'node_modules',
  '.git',
  '.hg',
  '.svn',
  'dist',
  'build',
  'coverage',
  'out',
  '.next',
  '.nuxt',
  '.output',
  '.cache',
  'vendor',
  '__pycache__',
  '.venv',
]);

const SOURCE_EXT = /\.(tsx?|mts|cts|jsx?|mjs|cjs)$/i;

/** Discover source files without requiring a tsconfig include list. */
export function discoverSourceFiles(root) {
  const rootResolved = path.resolve(root);
  const files = [];

  const walk = (dir) => {
    let entries;
    try {
      entries = fs.readdirSync(dir, { withFileTypes: true });
    } catch {
      return;
    }
    for (const entry of entries) {
      if (entry.name.startsWith('.') && entry.name !== '.') continue;
      const full = path.join(dir, entry.name);
      if (entry.isDirectory()) {
        if (SKIP_DIRS.has(entry.name)) continue;
        walk(full);
      } else if (entry.isFile() && SOURCE_EXT.test(entry.name)) {
        files.push(full);
      }
    }
  };

  walk(rootResolved);
  return files.sort();
}

export function createProjectFromOptions(tsMorph, root, compilerOptions) {
  const project = new tsMorph.Project({
    compilerOptions,
    skipAddingFilesFromTsConfig: true,
  });
  const files = discoverSourceFiles(root);
  if (files.length > 0) {
    project.addSourceFilesAtPaths(files);
  }
  return project;
}

/** Read the nearest package.json `type` field for a JS file. */
export function makeModuleKindOf(root) {
  const rootResolved = path.resolve(root);
  const cache = new Map();

  const packageType = (dir) => {
    if (cache.has(dir)) return cache.get(dir);
    let type = null;
    try {
      const parsed = JSON.parse(
        fs.readFileSync(path.join(dir, 'package.json'), 'utf8'),
      );
      // Node's default for a package without an explicit `type` is CommonJS.
      type = parsed.type === 'module' ? 'module' : 'commonjs';
    } catch {
      // Not every directory has a package.json.
    }
    cache.set(dir, type);
    return type;
  };

  return (filePath) => {
    if (/\.mjs$/i.test(filePath) || /\.mts$/i.test(filePath)) return 'esm';
    if (/\.cjs$/i.test(filePath) || /\.cts$/i.test(filePath)) return 'commonjs';
    if (!/\.(?:jsx?|tsx?)$/i.test(filePath)) return null;
    let dir = path.dirname(path.resolve(filePath));
    while (dir === rootResolved || dir.startsWith(`${rootResolved}${path.sep}`)) {
      const type = packageType(dir);
      if (type) return type === 'module' ? 'esm' : 'commonjs';
      const parent = path.dirname(dir);
      if (parent === dir) break;
      dir = parent;
    }
    return null;
  };
}
