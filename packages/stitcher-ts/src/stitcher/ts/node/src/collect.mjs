import fs from 'node:fs';
import path from 'node:path';
import { performance } from 'node:perf_hooks';

import { CODE_EXT } from './constants.mjs';
import {
  createProject,
  createProjectFromOptions,
  loadTsMorph,
  makeIsInternal,
  makeModuleKindOf,
  makePackageOf,
  makeRel,
} from './project.mjs';
import { collectSymbols } from './symbols.mjs';
import { collectScopes } from './scopes.mjs';
import { collectReferences } from './references.mjs';
import { collectEdges } from './edges.mjs';
import { countBy, sortFiles, sortReferences, sortScopes, sortSymbols } from './output.mjs';

function moduleResolutionName(ts, options) {
  const value = options.moduleResolution;
  if (value === undefined) return 'unknown';
  const name = ts.ModuleResolutionKind?.[value];
  if (!name) return 'unknown';
  return String(name).toLowerCase();
}

function readPackageType(root) {
  try {
    const parsed = JSON.parse(
      fs.readFileSync(path.join(root, 'package.json'), 'utf8'),
    );
    return parsed.type === 'module' || parsed.type === 'commonjs'
      ? parsed.type
      : null;
  } catch {
    return null;
  }
}

function readScope(ts, root, tsconfig, source) {
  if (!tsconfig) {
    return { source: 'synthesized', include: ['.'], exclude: [] };
  }
  try {
    const parsed = ts.readConfigFile(tsconfig, ts.sys.readFile);
    const config = parsed.config || {};
    const normalize = (value) =>
      (Array.isArray(value) ? value : [])
        .map((entry) => {
          const absolute = path.resolve(path.dirname(tsconfig), entry);
          const relative = relativeOrNull(root, absolute);
          if (relative !== null) return relative;
          // Never leak an absolute or parent-escaping pattern into the map.
          return path.isAbsolute(entry) || entry.startsWith('..') ? null : entry;
        })
        .filter((entry) => entry !== null);
    return {
      source,
      include: normalize(config.include),
      exclude: normalize(config.exclude),
      include_defaulted: config.include === undefined,
    };
  } catch {
    return { source, include: [], exclude: [], include_defaulted: true };
  }
}

function relativeOrNull(root, value) {
  if (!value) return null;
  const absolute = path.resolve(value);
  const relative = path.relative(root, absolute);
  if (relative === '') return '.';
  if (relative.startsWith('..') || path.isAbsolute(relative)) {
    return null;
  }
  return relative.split(path.sep).join('/');
}

/**
 * Collect the language-neutral map rows for one TypeScript project.
 *
 * This is the single extraction path shared by `status.mjs` and `map.mjs`.
 */
export function collectProject({ root, tsconfig, tsMorphFrom, language = 'auto' }) {
  const started = performance.now();
  const loadStarted = performance.now();
  const tsMorph = loadTsMorph(path.resolve(tsMorphFrom));
  const { ts } = tsMorph;

  let project;
  let configSource = 'synthesized';
  if (tsconfig) {
    configSource = path.basename(tsconfig) === 'jsconfig.json' ? 'jsconfig' : 'tsconfig';
    project = createProject(tsMorph, tsconfig, { allowJs: true });
  } else {
    const packageType = readPackageType(root);
    const esm =
      packageType === 'module' ||
      language === 'ts' ||
      language === 'typescript';
    project = createProjectFromOptions(tsMorph, root, {
      allowJs: true,
      checkJs: false,
      noEmit: true,
      target: ts.ScriptTarget.ES2022,
      module: esm ? ts.ModuleKind.ESNext : ts.ModuleKind.CommonJS,
      moduleResolution: esm
        ? ts.ModuleResolutionKind.Bundler
        : ts.ModuleResolutionKind.Node10,
      jsx: ts.JsxEmit.Preserve,
      resolveJsonModule: true,
      esModuleInterop: true,
      skipLibCheck: true,
    });
  }
  const loadMs = performance.now() - loadStarted;

  const relOf = makeRel(root);
  const isInternal = makeIsInternal(root);
  const packageOf = makePackageOf(root);
  const moduleKindOf = makeModuleKindOf(root);
  const fileIdOf = (relative) => `file:${relative}`;

  const allSourceFiles = project.getSourceFiles();
  const sourceFiles = allSourceFiles.filter(
    (sf) => isInternal(sf.getFilePath()) && CODE_EXT.test(sf.getFilePath()),
  );

  const symbolsStarted = performance.now();
  const { symbols, files, declToId, declScopeKey, moduleIdByFile } =
    collectSymbols({
      sourceFiles,
      Node: tsMorph.Node,
      SyntaxKind: tsMorph.SyntaxKind,
      relOf,
      packageOf,
      moduleKindOf,
    });
  const symbolsMs = performance.now() - symbolsStarted;

  const scopesStarted = performance.now();
  const { scopes, scopeIdOf, scopeForDecl } = collectScopes({
    sourceFiles,
    Node: tsMorph.Node,
    SyntaxKind: tsMorph.SyntaxKind,
    VariableDeclarationKind: tsMorph.VariableDeclarationKind,
    declToId,
    moduleIdByFile,
    relOf,
    fileIdOf,
    moduleKindOf,
  });
  for (const symbol of symbols) {
    symbol.scope_id =
      scopeForDecl.get(declScopeKey.get(symbol.id)) || null;
  }
  const scopesMs = performance.now() - scopesStarted;

  const referencesStarted = performance.now();
  const referenceResult = collectReferences({
    sourceFiles,
    Node: tsMorph.Node,
    SyntaxKind: tsMorph.SyntaxKind,
    project,
    ts,
    symbols,
    declToId,
    moduleIdByFile,
    relOf,
    fileIdOf,
    scopeIdOf,
    isInternal,
  });
  const referencesMs = performance.now() - referencesStarted;

  const edgesStarted = performance.now();
  const edges = collectEdges({
    symbols,
    references: referenceResult.references,
  });
  const edgesMs = performance.now() - edgesStarted;

  const options = project.getCompilerOptions();
  const sourceLanguages = [
    ...new Set(
      files
        .filter((file) => !file.is_declaration)
        .map((file) => file.language),
    ),
  ].sort();
  const callRows = referenceResult.references.filter(
    (row) => row.kind === 'call',
  ).length;
  const globRows = referenceResult.references.filter(
    (row) => row.kind === 'glob',
  ).length;
  const profileOptions = {
    config_source: configSource,
    scope: readScope(ts, root, tsconfig, configSource),
    call_scope: 'all',
    call_coverage: {
      rows: callRows,
      internal: referenceResult.callStats.internal,
      external: referenceResult.callStats.external,
      unresolved: referenceResult.callStats.unresolved,
      glob: globRows,
    },
    allow_js: true,
    source_languages: sourceLanguages,
    module_resolution: moduleResolutionName(ts, options),
    tsconfig: tsconfig
      ? relativeOrNull(root, tsconfig) || path.basename(tsconfig)
      : null,
    base_url: relativeOrNull(root, options.baseUrl),
    paths: options.paths || {},
  };
  const mapLanguage = files.some(
    (file) => file.language === 'typescript' && !file.is_declaration,
  )
    ? 'typescript'
    : 'javascript';

  const moduleByResolution = {};
  for (const item of referenceResult.moduleSpecifiers.values()) {
    moduleByResolution[item.resolution] =
      (moduleByResolution[item.resolution] || 0) + 1;
  }
  const bindingTotal =
    referenceResult.importBindings.internal +
    referenceResult.importBindings.external +
    referenceResult.importBindings.unresolved;

  return {
    rows: {
      files: sortFiles(files),
      symbols: sortSymbols(symbols),
      references: sortReferences(referenceResult.references),
      scopes: sortScopes(scopes),
      edges,
    },
    stats: {
      files: files.length,
      symbols: symbols.length,
      references: referenceResult.references.length,
      scopes: scopes.length,
      edges: edges.length,
      skipped_non_code: allSourceFiles.filter(
        (sf) => isInternal(sf.getFilePath()) && !CODE_EXT.test(sf.getFilePath()),
      ).length,
      module_specifiers: referenceResult.moduleSpecifiers.size,
      import_bindings: bindingTotal,
      calls:
        referenceResult.callStats.internal +
        referenceResult.callStats.external +
        referenceResult.callStats.unresolved +
        referenceResult.callStats.glob,
      call_rows: callRows,
      glob_rows: globRows,
      jsx_tags:
        referenceResult.jsxStats.internal +
        referenceResult.jsxStats.external +
        referenceResult.jsxStats.unresolved,
      symbol_kinds: countBy(symbols, 'kind'),
      reference_kinds: countBy(referenceResult.references, 'kind'),
      module_resolution: moduleByResolution,
      import_binding_resolution: referenceResult.importBindings,
      call_resolution: referenceResult.callStats,
      jsx_resolution: referenceResult.jsxStats,
      import_binding_internal_pct: bindingTotal
        ? Math.round((referenceResult.importBindings.internal / bindingTotal) * 1000) /
          10
        : 0,
      unresolved_samples: referenceResult.unresolvedSamples.slice(0, 25),
      unresolved_call_top: referenceResult.unresolvedCallTop,
    },
    profile_options: profileOptions,
    language: mapLanguage,
    timing: {
      load: loadMs,
      symbols: symbolsMs,
      scopes: scopesMs,
      references: referencesMs,
      edges: edgesMs,
      total: performance.now() - started,
    },
  };
}

export function writeProjectMeta(outDir, result) {
  fs.writeFileSync(
    path.join(outDir, 'meta.json'),
    `${JSON.stringify(
      {
        profile_options: result.profile_options,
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
      },
      null,
      2,
    )}\n`,
    'utf8',
  );
}
