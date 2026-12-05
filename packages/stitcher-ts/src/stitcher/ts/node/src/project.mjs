import fs from 'node:fs';
import { createRequire } from 'node:module';
import path from 'node:path';

export function loadTsMorph(tsMorphFrom) {
  const require = createRequire(tsMorphFrom);
  return require('ts-morph');
}

export function createProject(tsMorph, tsconfigPath) {
  return new tsMorph.Project({
    tsConfigFilePath: tsconfigPath,
    skipAddingFilesFromTsConfig: false,
    compilerOptions: { skipLibCheck: true },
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
