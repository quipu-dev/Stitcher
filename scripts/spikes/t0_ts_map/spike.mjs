/**
 * T0 spike: project a TypeScript codebase into Stitcher-shaped tables.
 *
 * Usage:
 *   TS_MORPH_FROM=<pkg.json with ts-morph> node spike.mjs <project-root> [out-dir]
 *
 * Emits files.json, symbols.json, references.json, summary.json, summary.md.
 * The projections are intentionally close to stitcher-index's tables so they
 * can be compared with the Python index schema.
 */
import fs from 'node:fs';
import path from 'node:path';
import { createRequire } from 'node:module';
import { performance } from 'node:perf_hooks';

const ROOT = process.argv[2] ? path.resolve(process.argv[2]) : null;
if (!ROOT) {
  console.error('usage: node spike.mjs <project-root> [out-dir]');
  process.exit(2);
}
const OUT = path.resolve(
  process.argv[3] || path.join(process.cwd(), 'out', path.basename(ROOT)),
);
fs.mkdirSync(OUT, { recursive: true });

// ts-morph is resolved from TS_MORPH_FROM (a package.json path), because the
// target project may not have ts-morph installed. Example:
//   TS_MORPH_FROM=<repo-with-ts-morph>/package.json node spike.mjs <target>
const morphFrom = process.env.TS_MORPH_FROM
  ? path.resolve(process.env.TS_MORPH_FROM)
  : path.join(ROOT, 'package.json');
let morphRequire;
try {
  morphRequire = createRequire(morphFrom);
  morphRequire.resolve('ts-morph');
} catch {
  console.error(
    `ts-morph could not be resolved from ${morphFrom}. ` +
      'Set TS_MORPH_FROM to the package.json of a project that has ts-morph installed.',
  );
  process.exit(2);
}
const { Project, Node, SyntaxKind, ts } = morphRequire('ts-morph');

const T0 = performance.now();
const T = {};
const mark = (k, t0) => (T[k] = Math.round((performance.now() - t0) * 10) / 10);
const tick = () => performance.now();

const ROOT_SEP = ROOT.endsWith(path.sep) ? ROOT : ROOT + path.sep;
const relOf = (fp) => path.relative(ROOT, fp).split(path.sep).join('/');
const isInternal = (fp) =>
  fp.startsWith(ROOT_SEP) && !fp.includes(`${path.sep}node_modules${path.sep}`);

// ---------------------------------------------------------------------------
// Load
// ---------------------------------------------------------------------------
let t = tick();
const project = new Project({
  tsConfigFilePath: path.join(ROOT, 'tsconfig.json'),
  skipAddingFilesFromTsConfig: false,
  compilerOptions: { skipLibCheck: true },
});
mark('load_ms', t);
const loadMem = process.memoryUsage().heapUsed;

const CODE_EXT = /\.(tsx?|mts|cts|jsx?)$/i;
const allSourceFiles = project.getSourceFiles();
const sourceFiles = allSourceFiles.filter(
  (sf) => isInternal(sf.getFilePath()) && CODE_EXT.test(sf.getFilePath()),
);
const externalFiles = allSourceFiles.filter((sf) => !isInternal(sf.getFilePath())).length;
const nonCodeInternal = allSourceFiles.filter(
  (sf) => isInternal(sf.getFilePath()) && !CODE_EXT.test(sf.getFilePath()),
).length;

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------
const symbols = [];
const references = [];
const files = [];
const declToId = new Map();
const moduleIdByFile = new Map();
const usedIds = new Set();
const errors = [];

const declKey = (n) => `${n.getSourceFile().getFilePath()}:${n.getStart()}`;

function loc(sf, pos) {
  const p = sf.getLineAndColumnAtPos(pos);
  return { line: p.line, column: p.column };
}

function uniqueId(base, sf, pos) {
  let id = base;
  if (usedIds.has(id)) {
    const p = sf.getLineAndColumnAtPos(pos);
    id = `${base}@L${p.line}C${p.column}`;
  }
  let i = 2;
  while (usedIds.has(id)) id = `${base}@${i++}`;
  usedIds.add(id);
  return id;
}

function addSymbol(node, opts) {
  const sf = node.getSourceFile();
  const start = node.getStart();
  const end = node.getEnd();
  const a = loc(sf, start);
  const b = loc(sf, end);
  const logical = opts.logical;
  const rel = relOf(sf.getFilePath());
  const id = uniqueId(`ts://${rel}#${logical}`, sf, start);
  const rec = {
    id,
    file: rel,
    name: opts.name,
    kind: opts.kind,
    logical_path: logical,
    canonical_fqn: `${rel.replace(/\.(tsx?|mts|cts)$/, '')}#${logical}`,
    exported: !!opts.exported,
    is_default: !!opts.isDefault,
    is_type_only: !!opts.isTypeOnly,
    lineno: a.line,
    col_offset: a.column,
    end_lineno: b.line,
    end_col_offset: b.column,
    signature_text: (opts.signature || '').slice(0, 300),
  };
  symbols.push(rec);
  declToId.set(declKey(node), id);
  return id;
}

function exportedInfo(node) {
  let exported = false;
  let isDefault = false;
  try { exported = node.isExported(); } catch {}
  try { isDefault = node.isDefaultExport(); } catch {}
  return { exported, isDefault };
}

function firstLine(node) {
  try { return node.getText().split('\n')[0].trim(); } catch { return ''; }
}

function resolveNodeSymbol(node, seen = new Set()) {
  if (!node) return null;
  try {
    let sym = node.getSymbol();
    if (!sym) return null;
    if (sym.isAlias && sym.isAlias()) {
      try { sym = sym.getAliasedSymbol(); } catch {}
    }
    const decls = sym.getDeclarations() || [];
    for (const d of decls) {
      const id = declToId.get(declKey(d));
      if (id) return id;
      if (seen.has(d)) continue;
      seen.add(d);
      if (Node.isExportAssignment(d)) {
        const r = resolveNodeSymbol(d.getExpression(), seen);
        if (r) return r;
      }
      if (Node.isExportSpecifier(d)) {
        try {
          const local = d.getLocalTargetSymbol();
          if (local) {
            for (const dd of local.getDeclarations() || []) {
              const i2 = declToId.get(declKey(dd));
              if (i2) return i2;
            }
          }
        } catch {}
      }
      if (Node.isImportSpecifier(d) || Node.isImportClause(d)) {
        try {
          const aliased = d.getSymbol()?.getAliasedSymbol();
          for (const dd of aliased?.getDeclarations() || []) {
            const i2 = declToId.get(declKey(dd));
            if (i2) return i2;
          }
        } catch {}
      }
    }
  } catch {}
  return null;
}

const exportMapCache = new Map();
function exportedDeclsOf(modSf) {
  const fp = modSf.getFilePath();
  if (!exportMapCache.has(fp)) {
    try { exportMapCache.set(fp, modSf.getExportedDeclarations()); }
    catch { exportMapCache.set(fp, new Map()); }
  }
  return exportMapCache.get(fp);
}

function resolveImportName(name, modSf, nameNode) {
  const direct = resolveNodeSymbol(nameNode);
  if (direct) return direct;
  if (!modSf) return null;
  const decls = exportedDeclsOf(modSf).get(name) || [];
  for (const d of decls) {
    const id = declToId.get(declKey(d));
    if (id) return id;
    if (Node.isExportAssignment(d)) {
      const r = resolveNodeSymbol(d.getExpression());
      if (r) return r;
    }
  }
  return null;
}

function classifyModule(spec, modSf, fromFile) {
  if (modSf) return isInternal(modSf.getFilePath()) ? 'internal' : 'external';
  try {
    const res = ts.resolveModuleName(
      spec,
      fromFile,
      project.getCompilerOptions(),
      ts.sys,
    ).resolvedModule;
    if (res) {
      const fn = res.resolvedFileName;
      if (fn.includes(`${path.sep}node_modules${path.sep}`)) return 'external';
      return isInternal(fn) ? 'internal-not-loaded' : 'external';
    }
  } catch {}
  if (spec.startsWith('.') || spec.startsWith('@/') || spec.startsWith('~/')) {
    return 'unresolved';
  }
  return 'external';
}

function addRef(kind, node, opts = {}) {
  const sf = node.getSourceFile();
  const a = loc(sf, node.getStart());
  const b = loc(sf, node.getEnd());
  references.push({
    source_file: relOf(sf.getFilePath()),
    kind,
    lineno: a.line,
    col_offset: a.column,
    end_lineno: b.line,
    end_col_offset: b.column,
    module_specifier: opts.module ?? null,
    imported_name: opts.imported ?? null,
    local_name: opts.local ?? null,
    is_type_only: !!opts.typeOnly,
    resolution: opts.resolution ?? null,
    target_id: opts.target ?? null,
    target_fqn: opts.targetFqn ?? null,
    target_file: opts.targetFile ?? null,
  });
}

// ---------------------------------------------------------------------------
// Files + symbols
// ---------------------------------------------------------------------------
t = tick();
for (const sf of sourceFiles) {
  const fp = sf.getFilePath();
  const rel = relOf(fp);
  const text = sf.getFullText();
  const rec = {
    path: rel,
    bytes: Buffer.byteLength(text),
    lines: text.length ? text.split('\n').length : 0,
    language: 'typescript',
    symbols: 0,
    references: 0,
  };
  files.push(rec);

  // module symbol
  const moduleLogical = '<module>';
  const id = uniqueId(`ts://${rel}`, sf, 0);
  const moduleRec = {
    id,
    file: rel,
    name: path.basename(rel).replace(/\.(tsx?|mts|cts)$/, ''),
    kind: 'module',
    logical_path: moduleLogical,
    canonical_fqn: rel.replace(/\.(tsx?|mts|cts)$/, ''),
    exported: true,
    is_default: false,
    is_type_only: false,
    lineno: 1, col_offset: 0, end_lineno: rec.lines, end_col_offset: 0,
    signature_text: '',
  };
  symbols.push(moduleRec);
  moduleIdByFile.set(fp, id);

  try {
    for (const stmt of sf.getStatements()) {
      if (Node.isClassDeclaration(stmt)) {
        const name = stmt.getName() || '<default>';
        const info = exportedInfo(stmt);
        addSymbol(stmt, {
          name, kind: 'class', logical: name, signature: firstLine(stmt),
          ...info,
        });
        for (const m of stmt.getMembers()) {
          let mname = null, mkind = null, typeOnly = false;
          if (Node.isMethodDeclaration(m)) { mname = m.getName() || '<method>'; mkind = 'method'; }
          else if (Node.isConstructorDeclaration(m)) { mname = 'constructor'; mkind = 'constructor'; }
          else if (Node.isPropertyDeclaration(m)) { mname = m.getName() || '<prop>'; mkind = 'property'; }
          else if (Node.isGetAccessorDeclaration(m)) { mname = `get ${m.getName()}`; mkind = 'accessor'; }
          else if (Node.isSetAccessorDeclaration(m)) { mname = `set ${m.getName()}`; mkind = 'accessor'; }
          if (mname) {
            addSymbol(m, {
              name: mname, kind: mkind, logical: `${name}.${mname}`,
              signature: firstLine(m), exported: false, isDefault: false, isTypeOnly: typeOnly,
            });
          }
        }
      } else if (Node.isInterfaceDeclaration(stmt)) {
        const name = stmt.getName();
        const info = exportedInfo(stmt);
        addSymbol(stmt, {
          name, kind: 'interface', logical: name, signature: firstLine(stmt),
          ...info, isTypeOnly: true,
        });
        for (const m of stmt.getMembers()) {
          let mname = null, mkind = null;
          if (Node.isPropertySignature(m)) { mname = m.getName(); mkind = 'property'; }
          else if (Node.isMethodSignature(m)) { mname = m.getName(); mkind = 'method'; }
          if (mname) {
            addSymbol(m, {
              name: mname, kind: mkind, logical: `${name}.${mname}`,
              signature: firstLine(m), exported: false, isDefault: false, isTypeOnly: true,
            });
          }
        }
      } else if (Node.isTypeAliasDeclaration(stmt)) {
        const name = stmt.getName();
        const info = exportedInfo(stmt);
        addSymbol(stmt, {
          name, kind: 'type_alias', logical: name, signature: firstLine(stmt),
          ...info, isTypeOnly: true,
        });
      } else if (Node.isEnumDeclaration(stmt)) {
        const name = stmt.getName();
        const info = exportedInfo(stmt);
        addSymbol(stmt, {
          name, kind: 'enum', logical: name, signature: firstLine(stmt), ...info,
        });
        for (const m of stmt.getMembers()) {
          const mname = m.getName();
          addSymbol(m, {
            name: mname, kind: 'enum_member', logical: `${name}.${mname}`,
            signature: firstLine(m), exported: false, isDefault: false, isTypeOnly: false,
          });
        }
      } else if (Node.isFunctionDeclaration(stmt)) {
        const name = stmt.getName() || '<default>';
        const info = exportedInfo(stmt);
        addSymbol(stmt, {
          name, kind: 'function', logical: name, signature: firstLine(stmt), ...info,
        });
      } else if (Node.isVariableStatement(stmt)) {
        const info = exportedInfo(stmt);
        for (const d of stmt.getDeclarations()) {
          const name = d.getName();
          if (name.startsWith('{') || name.startsWith('[')) continue;
          addSymbol(d, {
            name, kind: 'variable', logical: name, signature: firstLine(d),
            ...info,
          });
        }
      } else if (Node.isModuleDeclaration(stmt)) {
        const name = stmt.getName();
        const info = exportedInfo(stmt);
        addSymbol(stmt, {
          name, kind: 'namespace', logical: name, signature: firstLine(stmt), ...info,
        });
      }
    }
  } catch (e) {
    errors.push({ file: rel, phase: 'symbols', error: String(e?.message || e) });
  }
}
mark('symbols_ms', t);
const symbolsMem = process.memoryUsage().heapUsed;

// ---------------------------------------------------------------------------
// References
// ---------------------------------------------------------------------------
t = tick();
const moduleSpecifiers = new Map();
const importBindings = { internal: 0, external: 0, unresolved: 0, other: 0 };
let callTotal = 0;
let callResolvedInternal = 0;
let jsxTotal = 0;
let jsxResolvedInternal = 0;
const unresolvedCallNames = new Map();
const unresolvedCallSamples = [];
const unresolvedJsxSamples = [];

for (const sf of sourceFiles) {
  const rel = relOf(sf.getFilePath());
  try {
    // ---- imports ----
    for (const imp of sf.getImportDeclarations()) {
      const spec = imp.getModuleSpecifierValue();
      const modSf = imp.getModuleSpecifierSourceFile();
      const resolution = classifyModule(spec, modSf, sf.getFilePath());
      const mkey = `${rel}:${spec}`;
      if (!moduleSpecifiers.has(mkey)) moduleSpecifiers.set(mkey, { spec, from: rel, resolution });

      const named = imp.getNamedImports();
      const def = imp.getDefaultImport();
      const ns = imp.getNamespaceImport();

      for (const ni of named) {
        const imported = ni.getName();
        const target = resolveImportName(imported, modSf, ni.getNameNode());
        if (target) importBindings.internal++;
        else if (resolution === 'external') importBindings.external++;
        else importBindings.unresolved++;
        addRef('import', ni, {
          module: spec,
          imported,
          local: ni.getAliasNode()?.getText?.() ?? imported,
          typeOnly: imp.isTypeOnly() || ni.isTypeOnly(),
          resolution,
          target,
          targetFqn: target ? symbols.find((s) => s.id === target)?.canonical_fqn : null,
          targetFile: target ? symbols.find((s) => s.id === target)?.file : null,
        });
      }
      if (def) {
        const imported = 'default';
        const target = resolveImportName(imported, modSf, def);
        if (target) importBindings.internal++;
        else if (resolution === 'external') importBindings.external++;
        else importBindings.unresolved++;
        addRef('import', def, {
          module: spec, imported, local: def.getText(), typeOnly: imp.isTypeOnly(),
          resolution, target,
          targetFqn: target ? symbols.find((s) => s.id === target)?.canonical_fqn : null,
          targetFile: target ? symbols.find((s) => s.id === target)?.file : null,
        });
      }
      if (ns) {
        const target = modSf ? moduleIdByFile.get(modSf.getFilePath()) : null;
        if (target) importBindings.internal++;
        else if (resolution === 'external') importBindings.external++;
        else importBindings.unresolved++;
        addRef('import', ns, {
          module: spec, imported: '*', local: ns.getText(), typeOnly: imp.isTypeOnly(),
          resolution, target,
          targetFqn: target ? symbols.find((s) => s.id === target)?.canonical_fqn : null,
          targetFile: target ? symbols.find((s) => s.id === target)?.file : null,
        });
      }
    }

    // ---- exports ----
    for (const ex of sf.getExportDeclarations()) {
      const spec = ex.getModuleSpecifierValue();
      const modSf = ex.getModuleSpecifierSourceFile();
      const resolution = spec
        ? classifyModule(spec, modSf, sf.getFilePath())
        : 'local';
      if (ex.isNamespaceExport()) {
        const target = modSf ? moduleIdByFile.get(modSf.getFilePath()) : null;
        addRef('export', ex, {
          module: spec, imported: '*', resolution, target,
          targetFqn: target ? symbols.find((s) => s.id === target)?.canonical_fqn : null,
          targetFile: target ? symbols.find((s) => s.id === target)?.file : null,
        });
      }
      for (const n of ex.getNamedExports()) {
        const name = n.getName();
        let target = null;
        try { target = resolveNodeSymbol(n.getNameNode()); } catch {}
        if (!target) target = resolveImportName(name, modSf, n.getNameNode());
        addRef('export', n, {
          module: spec ?? null,
          imported: name,
          local: n.getAliasNode()?.getText?.() ?? name,
          typeOnly: ex.isTypeOnly() || n.isTypeOnly(),
          resolution,
          target,
          targetFqn: target ? symbols.find((s) => s.id === target)?.canonical_fqn : null,
          targetFile: target ? symbols.find((s) => s.id === target)?.file : null,
        });
      }
    }

    // ---- export default expression ----
    for (const stmt of sf.getStatements()) {
      if (Node.isExportAssignment(stmt)) {
        const target = resolveNodeSymbol(stmt.getExpression());
        addRef('export', stmt, {
          module: null, imported: 'default', resolution: 'local', target,
          targetFqn: target ? symbols.find((s) => s.id === target)?.canonical_fqn : null,
          targetFile: target ? symbols.find((s) => s.id === target)?.file : null,
        });
      }
    }

    // ---- JSX tags ----
    const jsxNodes = [
      ...sf.getDescendantsOfKind(SyntaxKind.JsxOpeningElement),
      ...sf.getDescendantsOfKind(SyntaxKind.JsxSelfClosingElement),
    ];
    for (const node of jsxNodes) {
      const tag = node.getTagNameNode();
      const text = tag.getText();
      if (/^[a-z]/.test(text) || text.includes('-')) continue; // intrinsic
      jsxTotal++;
      const target = resolveNodeSymbol(tag);
      if (target) jsxResolvedInternal++;
      else if (unresolvedJsxSamples.length < 25) {
        const a = loc(sf, tag.getStart());
        unresolvedJsxSamples.push({ file: rel, line: a.line, tag: text });
      }
      addRef('jsx', tag, {
        target,
        targetFqn: target ? symbols.find((s) => s.id === target)?.canonical_fqn : null,
        targetFile: target ? symbols.find((s) => s.id === target)?.file : null,
      });
    }

    // ---- type references ----
    for (const node of sf.getDescendantsOfKind(SyntaxKind.TypeReference)) {
      const tn = node.getTypeName();
      const target = resolveNodeSymbol(tn);
      addRef('type', tn, {
        typeOnly: true,
        target,
        targetFqn: target ? symbols.find((s) => s.id === target)?.canonical_fqn : null,
        targetFile: target ? symbols.find((s) => s.id === target)?.file : null,
      });
    }

    // ---- heritage ----
    for (const node of sf.getDescendantsOfKind(SyntaxKind.HeritageClause)) {
      for (const t2 of node.getTypeNodes()) {
        const target = resolveNodeSymbol(t2.getExpression());
        addRef('heritage', t2, {
          target,
          targetFqn: target ? symbols.find((s) => s.id === target)?.canonical_fqn : null,
          targetFile: target ? symbols.find((s) => s.id === target)?.file : null,
        });
      }
    }

    // ---- calls (internal only, for fan-in) ----
    for (const node of sf.getDescendantsOfKind(SyntaxKind.CallExpression)) {
      callTotal++;
      const target = resolveNodeSymbol(node.getExpression());
      const callee = (() => { try { return node.getExpression().getText().slice(0, 80); } catch { return '?'; } })();
      if (!target) {
        unresolvedCallNames.set(callee, (unresolvedCallNames.get(callee) || 0) + 1);
        if (unresolvedCallSamples.length < 25) {
          const a = loc(sf, node.getStart());
          unresolvedCallSamples.push({ file: rel, line: a.line, callee });
        }
        continue;
      }
      callResolvedInternal++;
      addRef('call', node, {
        target,
        targetFqn: target ? symbols.find((s) => s.id === target)?.canonical_fqn : null,
        targetFile: target ? symbols.find((s) => s.id === target)?.file : null,
      });
    }
  } catch (e) {
    errors.push({ file: rel, phase: 'references', error: String(e?.message || e) });
  }
}
mark('references_ms', t);
const refsMem = process.memoryUsage().heapUsed;

// ---------------------------------------------------------------------------
// Aggregate
// ---------------------------------------------------------------------------
const aggStart = tick();
const symById = new Map(symbols.map((s) => [s.id, s]));
for (const r of references) {
  if (r.target_id && symById.has(r.target_id)) {
    const s = symById.get(r.target_id);
    r.target_fqn = s.canonical_fqn;
    r.target_file = s.file;
  }
}

const perFileSymbols = new Map();
const perFileRefs = new Map();
for (const s of symbols) perFileSymbols.set(s.file, (perFileSymbols.get(s.file) || 0) + 1);
for (const r of references) perFileRefs.set(r.source_file, (perFileRefs.get(r.source_file) || 0) + 1);
for (const f of files) {
  f.symbols = perFileSymbols.get(f.path) || 0;
  f.references = perFileRefs.get(f.path) || 0;
}

const kindCounts = Object.create(null);
for (const s of symbols) kindCounts[s.kind] = (kindCounts[s.kind] || 0) + 1;
const refKindCounts = Object.create(null);
for (const r of references) refKindCounts[r.kind] = (refKindCounts[r.kind] || 0) + 1;

// resolution coverage
const modTotal = moduleSpecifiers.size;
const modByRes = { internal: 0, 'internal-not-loaded': 0, external: 0, unresolved: 0 };
for (const v of moduleSpecifiers.values()) modByRes[v.resolution] = (modByRes[v.resolution] || 0) + 1;

// symbol-level coverage: import bindings
const bindingTotal = importBindings.internal + importBindings.external + importBindings.unresolved;
const bindingInternalPct = bindingTotal ? (importBindings.internal / bindingTotal) : 0;

// fan-in: target file -> count
const fanInFile = new Map();
const fanInSymbol = new Map();
for (const r of references) {
  if (r.target_id && r.target_file) {
    fanInFile.set(r.target_file, (fanInFile.get(r.target_file) || 0) + 1);
    fanInSymbol.set(r.target_id, (fanInSymbol.get(r.target_id) || 0) + 1);
  }
}
const topFanInFiles = [...fanInFile.entries()].sort((a, b) => b[1] - a[1]).slice(0, 15);
const topFanInSymbols = [...fanInSymbol.entries()]
  .sort((a, b) => b[1] - a[1]).slice(0, 15)
  .map(([id, n]) => ({ id, n, fqn: symById.get(id)?.canonical_fqn, kind: symById.get(id)?.kind }));

// god classes: members per owner, split by owner kind
const ownerKind = new Map();
for (const s of symbols) {
  if (!['class', 'interface'].includes(s.kind)) continue;
  ownerKind.set(s.logical_path, s.kind);
}
const memberCount = new Map();
for (const s of symbols) {
  if (!['method', 'property', 'accessor', 'constructor'].includes(s.kind)) continue;
  const parent = s.logical_path.includes('.') ? s.logical_path.slice(0, s.logical_path.lastIndexOf('.')) : null;
  if (parent) memberCount.set(parent, (memberCount.get(parent) || 0) + 1);
}
const topClasses = [...memberCount.entries()]
  .filter(([c]) => ownerKind.get(c) === 'class')
  .sort((a, b) => b[1] - a[1]).slice(0, 15);
const topInterfaces = [...memberCount.entries()]
  .filter(([c]) => ownerKind.get(c) === 'interface')
  .sort((a, b) => b[1] - a[1]).slice(0, 15);

const topFilesBySymbols = files.slice().sort((a, b) => b.symbols - a.symbols).slice(0, 15);

// unresolved samples (only internal-looking ones are interesting)
const unresolvedRefs = references.filter(
  (r) => !r.target_id && ['import', 'export'].includes(r.kind) && r.resolution !== 'external',
);
const unresolvedSamples = unresolvedRefs.slice(0, 20).map((r) => ({
  from: r.source_file, line: r.lineno, kind: r.kind,
  module: r.module_specifier, imported: r.imported_name, resolution: r.resolution,
}));
const unresolvedCallTop = [...unresolvedCallNames.entries()]
  .sort((a, b) => b[1] - a[1]).slice(0, 25)
  .map(([name, n]) => ({ name, n }));

// symbols with duplicate logical paths (declaration merging candidates)
const logicalCount = new Map();
for (const s of symbols) {
  if (s.kind === 'module') continue;
  const key = `${s.canonical_fqn}`;
  logicalCount.set(key, (logicalCount.get(key) || 0) + 1);
}
const merged = [...logicalCount.entries()].filter(([, n]) => n > 1).slice(0, 20);

t = tick();

// ---------------------------------------------------------------------------
// Module-level cycles (SCC) — the thing regex import checkers cannot see
// ---------------------------------------------------------------------------
function computeSccs(edges) {
  const adj = new Map();
  for (const [u, v] of edges) {
    if (!adj.has(u)) adj.set(u, []);
    if (!adj.has(v)) adj.set(v, []);
    adj.get(u).push(v);
  }
  let index = 0;
  const idx = new Map(), low = new Map(), onStack = new Set(), stack = [], out = [];
  function strong(v) {
    idx.set(v, index); low.set(v, index); index += 1;
    stack.push(v); onStack.add(v);
    for (const w of adj.get(v) || []) {
      if (!idx.has(w)) {
        strong(w);
        low.set(v, Math.min(low.get(v), low.get(w)));
      } else if (onStack.has(w)) {
        low.set(v, Math.min(low.get(v), idx.get(w)));
      }
    }
    if (low.get(v) === idx.get(v)) {
      const comp = [];
      let w;
      do { w = stack.pop(); onStack.delete(w); comp.push(w); } while (w !== v);
      if (comp.length > 1) out.push(comp.sort());
    }
  }
  for (const n of adj.keys()) if (!idx.has(n)) strong(n);
  return out.sort((a, b) => b.length - a.length);
}

const cycleEdgesAll = new Set();
const cycleEdgesValue = new Set();
for (const r of references) {
  if (!['import', 'export'].includes(r.kind)) continue;
  if (!r.target_file || r.target_file === r.source_file) continue;
  const key = `${r.source_file}\u0000${r.target_file}`;
  cycleEdgesAll.add(key);
  if (!r.is_type_only) cycleEdgesValue.add(key);
}
const toEdges = (set) => [...set].map((k) => k.split('\u0000'));
const sccAll = computeSccs(toEdges(cycleEdgesAll));
const sccValue = computeSccs(toEdges(cycleEdgesValue));
const cycleSummary = {
  all_edges: { count: sccAll.length, largest: sccAll[0]?.length ?? 0, top: sccAll.slice(0, 3) },
  value_only: { count: sccValue.length, largest: sccValue[0]?.length ?? 0, top: sccValue.slice(0, 3) },
};

mark('aggregate_ms', aggStart);
const totalMs = Math.round((performance.now() - T0) * 10) / 10;

// ---------------------------------------------------------------------------
// Write
// ---------------------------------------------------------------------------
t = tick();
const summary = {
  project: path.basename(ROOT),
  generated_at: new Date().toISOString(),
  timing_ms: { ...T, total: totalMs },
  memory_mb: {
    after_load: +(loadMem / 1048576).toFixed(1),
    after_symbols: +(symbolsMem / 1048576).toFixed(1),
    after_references: +(refsMem / 1048576).toFixed(1),
  },
  counts: {
    files: files.length,
    non_code_internal_files_skipped: nonCodeInternal,
    external_source_files_loaded: externalFiles,
    symbols: symbols.length,
    references: references.length,
    module_specifiers: modTotal,
    import_bindings: bindingTotal,
    jsx_tags: jsxTotal,
    calls: callTotal,
  },
  symbol_kinds: kindCounts,
  reference_kinds: refKindCounts,
  resolution: {
    module_specifiers: modByRes,
    module_internal_pct: modTotal ? +((modByRes.internal / modTotal) * 100).toFixed(1) : 0,
    import_bindings: importBindings,
    import_binding_internal_pct: +(bindingInternalPct * 100).toFixed(1),
    jsx_internal_pct: jsxTotal ? +((jsxResolvedInternal / jsxTotal) * 100).toFixed(1) : 0,
    call_internal_pct: callTotal ? +((callResolvedInternal / callTotal) * 100).toFixed(1) : 0,
  },
  top_fan_in_files: topFanInFiles,
  top_fan_in_symbols: topFanInSymbols,
  top_classes_by_members: topClasses,
  top_interfaces_by_members: topInterfaces,
  unresolved_call_samples: unresolvedCallSamples,
  unresolved_call_top: unresolvedCallTop,
  unresolved_jsx_samples: unresolvedJsxSamples,
  top_files_by_symbols: topFilesBySymbols,
  duplicate_canonical_fqns: merged,
  cycles: cycleSummary,
  unresolved_samples: unresolvedSamples,
  errors,
};

fs.writeFileSync(path.join(OUT, 'files.json'), JSON.stringify(files));
fs.writeFileSync(path.join(OUT, 'symbols.json'), JSON.stringify(symbols));
fs.writeFileSync(path.join(OUT, 'references.json'), JSON.stringify(references));
fs.writeFileSync(path.join(OUT, 'summary.json'), JSON.stringify(summary, null, 2));
mark('write_ms', t);

// Markdown summary
const md = [];
md.push(`# T0 spike — ${path.basename(ROOT)}`);
md.push('');
md.push(`Generated: ${summary.generated_at}`);
md.push('');
md.push('## Timing');
md.push('');
md.push('| phase | ms |');
md.push('|---|---:|');
for (const [k, v] of Object.entries(summary.timing_ms)) md.push(`| ${k} | ${v} |`);
md.push('');
md.push('## Counts');
md.push('');
md.push('| metric | value |');
md.push('|---|---:|');
for (const [k, v] of Object.entries(summary.counts)) {
  if (typeof v === 'number') md.push(`| ${k} | ${v.toLocaleString()} |`);
}
md.push('');
md.push('## Resolution coverage');
md.push('');
md.push(`- module specifiers: **${summary.resolution.module_internal_pct}% internal** (${JSON.stringify(summary.resolution.module_specifiers)})`);
md.push(`- import bindings: **${summary.resolution.import_binding_internal_pct}% internal** (${JSON.stringify(summary.resolution.import_bindings)})`);
md.push(`- JSX tags resolved: **${summary.resolution.jsx_internal_pct}%**`);
md.push(`- calls resolved: **${summary.resolution.call_internal_pct}%**`);
md.push('');
md.push('## Symbol kinds');
md.push('');
for (const [k, v] of Object.entries(kindCounts).sort((a, b) => b[1] - a[1])) md.push(`- ${k}: ${v}`);
md.push('');
md.push('## Top fan-in files');
md.push('');
md.push('| refs | file |');
md.push('|---:|---|');
for (const [f, n] of topFanInFiles) md.push(`| ${n} | \`${f}\` |`);
md.push('');
md.push('## Top classes by members');
md.push('');
md.push('| members | class |');
md.push('|---:|---|');
for (const [c, n] of topClasses) md.push(`| ${n} | \`${c}\` |`);
md.push('');
if (topInterfaces.length) {
  md.push('## Top interfaces by members');
  md.push('');
  md.push('| members | interface |');
  md.push('|---:|---|');
  for (const [c, n] of topInterfaces) md.push(`| ${n} | \`${c}\` |`);
  md.push('');
}
md.push('## Unresolved call callees (top)');
md.push('');
for (const x of unresolvedCallTop) md.push(`- \`${x.name}\` × ${x.n}`);
md.push('');
md.push('## Top files by symbols');
md.push('');
md.push('| symbols | file |');
md.push('|---:|---|');
for (const f of topFilesBySymbols) md.push(`| ${f.symbols} | \`${f.path}\` |`);
md.push('');
if (merged.length) {
  md.push('## Duplicate canonical FQNs (merging candidates)');
  md.push('');
  for (const [k, n] of merged) md.push(`- \`${k}\` × ${n}`);
  md.push('');
}
md.push('## Unresolved import/export samples');
md.push('');
for (const s of unresolvedSamples) md.push(`- \`${s.from}:${s.line}\` ${s.kind} \`${s.module}\` (${s.resolution})`);
md.push('');
if (errors.length) {
  md.push('## Errors');
  md.push('');
  for (const e of errors.slice(0, 30)) md.push(`- ${e.file} [${e.phase}]: ${e.error}`);
  md.push('');
}
fs.writeFileSync(path.join(OUT, 'summary.md'), md.join('\n'));

console.log(JSON.stringify({
  out: OUT,
  timing_ms: summary.timing_ms,
  counts: summary.counts,
  resolution: summary.resolution,
  symbol_kinds: kindCounts,
  ref_kinds: refKindCounts,
  errors: errors.length,
}, null, 2));
