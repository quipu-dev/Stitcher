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
  const rootWithSep = root.endsWith(path.sep) ? root : root + path.sep;
  return (filePath) => path.relative(root, filePath).split(path.sep).join('/');
}

export function makeIsInternal(root) {
  const rootWithSep = root.endsWith(path.sep) ? root : root + path.sep;
  return (filePath) =>
    filePath.startsWith(rootWithSep) &&
    !filePath.includes(`${path.sep}node_modules${path.sep}`);
}
