import {
  isAssetSpecifier,
  isCodeFile,
  isPathAlias,
  isRelativeSpecifier,
} from './constants.mjs';

export function classifyModule(spec, modSf, fromFile, deps) {
  const { project, ts, isInternal } = deps;

  if (isAssetSpecifier(spec)) return 'asset';

  if (modSf) {
    const filePath = modSf.getFilePath();
    if (!isInternal(filePath)) return 'external';
    if (!isCodeFile(filePath)) return 'asset';
    return 'internal';
  }

  try {
    const resolved = ts.resolveModuleName(
      spec,
      fromFile,
      project.getCompilerOptions(),
      ts.sys,
    ).resolvedModule;
    if (resolved) {
      const fileName = resolved.resolvedFileName;
      if (fileName.includes(`${pathSep()}node_modules${pathSep()}`)) {
        return 'external';
      }
      if (!isInternal(fileName)) return 'external';
      if (!isCodeFile(fileName)) return 'asset';
      return 'internal-not-loaded';
    }
  } catch {
    // Fall through to the heuristic below.
  }

  if (isRelativeSpecifier(spec) || isPathAlias(spec)) return 'unresolved';
  return 'external';
}

function pathSep() {
  return process.platform === 'win32' ? '\\' : '/';
}

export function classifyDeclaration(filePath, isInternal) {
  if (!filePath) return 'unresolved';
  if (filePath.includes(`${pathSep()}node_modules${pathSep()}`)) return 'external';
  if (!isInternal(filePath)) return 'external';
  if (!isCodeFile(filePath)) return 'asset';
  return 'internal';
}
