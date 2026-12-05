import { classifyDeclaration, classifyModule } from './classify.mjs';

export function collectReferences({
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
}) {
  const references = [];
  const moduleSpecifiers = new Map();
  const importBindings = { internal: 0, external: 0, unresolved: 0, asset: 0 };
  const callStats = { internal: 0, external: 0, unresolved: 0 };
  const jsxStats = { internal: 0, external: 0, unresolved: 0 };
  const unresolvedSamples = [];
  const unresolvedCallTop = new Map();
  const symbolById = new Map(symbols.map((symbol) => [symbol.id, symbol]));

  const declKey = (node) =>
    `${node.getSourceFile().getFilePath()}:${node.getStart()}`;

  const loc = (sf, pos) => {
    const point = sf.getLineAndColumnAtPos(pos);
    return { line: point.line, column: point.column };
  };

  const declarationFileOf = (node) => {
    if (!node) return null;
    try {
      let symbol = node.getSymbol();
      if (!symbol) return null;
      if (symbol.isAlias && symbol.isAlias()) {
        try {
          symbol = symbol.getAliasedSymbol();
        } catch {
          // Keep the alias symbol when resolution fails.
        }
      }
      for (const declaration of symbol.getDeclarations() || []) {
        const sf = declaration.getSourceFile?.();
        if (sf) return sf.getFilePath();
      }
    } catch {
      // Unresolvable nodes degrade to "no declaration".
    }
    return null;
  };

  const resolveNodeSymbol = (node, seen = new Set()) => {
    if (!node) return null;
    try {
      let symbol = node.getSymbol();
      if (!symbol) return null;
      if (symbol.isAlias && symbol.isAlias()) {
        try {
          symbol = symbol.getAliasedSymbol();
        } catch {
          // Keep the alias symbol when resolution fails.
        }
      }
      for (const declaration of symbol.getDeclarations() || []) {
        const id = declToId.get(declKey(declaration));
        if (id) return id;
        if (seen.has(declaration)) continue;
        seen.add(declaration);
        if (Node.isExportAssignment(declaration)) {
          const resolved = resolveNodeSymbol(declaration.getExpression(), seen);
          if (resolved) return resolved;
        }
        if (Node.isExportSpecifier(declaration)) {
          try {
            const local = declaration.getLocalTargetSymbol();
            for (const candidate of local?.getDeclarations() || []) {
              const resolved = declToId.get(declKey(candidate));
              if (resolved) return resolved;
            }
          } catch {
            // Ignore unresolved export specifiers.
          }
        }
        if (
          Node.isImportSpecifier(declaration) ||
          Node.isImportClause(declaration)
        ) {
          try {
            const aliased = declaration.getSymbol()?.getAliasedSymbol();
            for (const candidate of aliased?.getDeclarations() || []) {
              const resolved = declToId.get(declKey(candidate));
              if (resolved) return resolved;
            }
          } catch {
            // Ignore unresolved import specifiers.
          }
        }
      }
    } catch {
      // Unresolvable nodes degrade to null.
    }
    return null;
  };

  const exportMapCache = new Map();
  const exportedDeclsOf = (modSf) => {
    const filePath = modSf.getFilePath();
    if (!exportMapCache.has(filePath)) {
      try {
        exportMapCache.set(filePath, modSf.getExportedDeclarations());
      } catch {
        exportMapCache.set(filePath, new Map());
      }
    }
    return exportMapCache.get(filePath);
  };

  const resolveImportName = (name, modSf, nameNode) => {
    const direct = resolveNodeSymbol(nameNode);
    if (direct) return direct;
    if (!modSf) return null;
    for (const declaration of exportedDeclsOf(modSf).get(name) || []) {
      const id = declToId.get(declKey(declaration));
      if (id) return id;
      if (Node.isExportAssignment(declaration)) {
        const resolved = resolveNodeSymbol(declaration.getExpression());
        if (resolved) return resolved;
      }
    }
    return null;
  };

  const addRef = (kind, node, opts = {}) => {
    const sf = node.getSourceFile();
    const start = loc(sf, node.getStart());
    const end = loc(sf, node.getEnd());
    const target = opts.target ? symbolById.get(opts.target) : null;
    references.push({
      source_file: relOf(sf.getFilePath()),
      kind,
      lineno: start.line,
      col_offset: start.column,
      end_lineno: end.line,
      end_col_offset: end.column,
      module_specifier: opts.module ?? null,
      imported_name: opts.imported ?? null,
      local_name: opts.local ?? null,
      is_type_only: !!opts.typeOnly,
      resolution: opts.resolution ?? null,
      target_id: opts.target ?? null,
      target_fqn: target?.canonical_fqn ?? null,
      target_file: target?.file ?? null,
    });
  };

  const classifyTarget = (node) => {
    const target = resolveNodeSymbol(node);
    if (target) return { target, resolution: 'internal' };
    const declarationFile = declarationFileOf(node);
    return {
      target: null,
      resolution: classifyDeclaration(declarationFile, isInternal),
    };
  };

  const recordBinding = (resolution) => {
    if (resolution === 'internal') importBindings.internal++;
    else if (resolution === 'asset') importBindings.asset++;
    else if (resolution === 'unresolved' || resolution === 'internal-not-loaded') {
      importBindings.unresolved++;
    } else importBindings.external++;
  };

  for (const sf of sourceFiles) {
    const relative = relOf(sf.getFilePath());
    try {
      for (const declaration of sf.getImportDeclarations()) {
        const spec = declaration.getModuleSpecifierValue();
        const modSf = declaration.getModuleSpecifierSourceFile();
        const resolution = classifyModule(spec, modSf, sf.getFilePath(), {
          project,
          ts,
          isInternal,
        });
        const key = `${relative}:${spec}`;
        if (!moduleSpecifiers.has(key)) {
          moduleSpecifiers.set(key, { spec, from: relative, resolution });
        }

        for (const named of declaration.getNamedImports()) {
          const imported = named.getName();
          const target = resolveImportName(imported, modSf, named.getNameNode());
          recordBinding(resolution);
          addRef('import', named, {
            module: spec,
            imported,
            local: named.getAliasNode()?.getText?.() ?? imported,
            typeOnly: declaration.isTypeOnly() || named.isTypeOnly(),
            resolution,
            target,
          });
        }

        const defaultImport = declaration.getDefaultImport();
        if (defaultImport) {
          const target = resolveImportName('default', modSf, defaultImport);
          recordBinding(resolution);
          addRef('import', defaultImport, {
            module: spec,
            imported: 'default',
            local: defaultImport.getText(),
            typeOnly: declaration.isTypeOnly(),
            resolution,
            target,
          });
        }

        const namespace = declaration.getNamespaceImport();
        if (namespace) {
          const target = modSf ? moduleIdByFile.get(modSf.getFilePath()) : null;
          recordBinding(resolution);
          addRef('import', namespace, {
            module: spec,
            imported: '*',
            local: namespace.getText(),
            typeOnly: declaration.isTypeOnly(),
            resolution,
            target,
          });
        }
      }

      for (const declaration of sf.getExportDeclarations()) {
        const spec = declaration.getModuleSpecifierValue();
        const modSf = declaration.getModuleSpecifierSourceFile();
        const resolution = spec
          ? classifyModule(spec, modSf, sf.getFilePath(), {
              project,
              ts,
              isInternal,
            })
          : 'internal';
        if (declaration.isNamespaceExport()) {
          const target = modSf ? moduleIdByFile.get(modSf.getFilePath()) : null;
          addRef('export', declaration, {
            module: spec,
            imported: '*',
            resolution,
            target,
          });
        }
        for (const named of declaration.getNamedExports()) {
          const name = named.getName();
          let target = null;
          try {
            target = resolveNodeSymbol(named.getNameNode());
          } catch {
            target = null;
          }
          if (!target) target = resolveImportName(name, modSf, named.getNameNode());
          addRef('export', named, {
            module: spec ?? null,
            imported: name,
            local: named.getAliasNode()?.getText?.() ?? name,
            typeOnly: declaration.isTypeOnly() || named.isTypeOnly(),
            resolution,
            target,
          });
        }
      }

      for (const statement of sf.getStatements()) {
        if (!Node.isExportAssignment(statement)) continue;
        const { target, resolution } = classifyTarget(statement.getExpression());
        addRef('export', statement, {
          module: null,
          imported: 'default',
          resolution,
          target,
        });
      }

      const jsxNodes = [
        ...sf.getDescendantsOfKind(SyntaxKind.JsxOpeningElement),
        ...sf.getDescendantsOfKind(SyntaxKind.JsxSelfClosingElement),
      ];
      for (const node of jsxNodes) {
        const tag = node.getTagNameNode();
        const text = tag.getText();
        if (/^[a-z]/.test(text) || text.includes('-')) continue;
        const { target, resolution } = classifyTarget(tag);
        if (resolution === 'internal') jsxStats.internal++;
        else if (resolution === 'external' || resolution === 'asset') {
          jsxStats.external++;
        } else {
          jsxStats.unresolved++;
          if (unresolvedSamples.length < 25) {
            const point = loc(sf, tag.getStart());
            unresolvedSamples.push({
              file: relative,
              line: point.line,
              kind: 'jsx',
              name: text,
              resolution,
            });
          }
        }
        addRef('jsx', tag, { resolution, target });
      }

      for (const node of sf.getDescendantsOfKind(SyntaxKind.TypeReference)) {
        const typeName = node.getTypeName();
        const { target, resolution } = classifyTarget(typeName);
        addRef('type', typeName, {
          typeOnly: true,
          resolution,
          target,
        });
      }

      for (const node of sf.getDescendantsOfKind(SyntaxKind.HeritageClause)) {
        for (const typeNode of node.getTypeNodes()) {
          const { target, resolution } = classifyTarget(typeNode.getExpression());
          addRef('heritage', typeNode, { resolution, target });
        }
      }

      for (const node of sf.getDescendantsOfKind(SyntaxKind.CallExpression)) {
        const expression = node.getExpression();
        const { target, resolution } = classifyTarget(expression);
        if (resolution === 'internal') {
          callStats.internal++;
          addRef('call', node, { resolution, target });
          continue;
        }
        if (resolution === 'external' || resolution === 'asset') {
          callStats.external++;
          continue;
        }
        callStats.unresolved++;
        const callee = (() => {
          try {
            return expression.getText().slice(0, 80);
          } catch {
            return '?';
          }
        })();
        unresolvedCallTop.set(callee, (unresolvedCallTop.get(callee) || 0) + 1);
        if (unresolvedSamples.length < 25) {
          const point = loc(sf, node.getStart());
          unresolvedSamples.push({
            file: relative,
            line: point.line,
            kind: 'call',
            name: callee,
            resolution,
          });
        }
      }
    } catch (error) {
      unresolvedSamples.push({
        file: relative,
        kind: 'parser',
        name: String(error?.message || error),
        resolution: 'error',
      });
    }
  }

  return {
    references,
    moduleSpecifiers,
    importBindings,
    callStats,
    jsxStats,
    unresolvedSamples,
    unresolvedCallTop: [...unresolvedCallTop.entries()]
      .map(([name, count]) => ({ name, n: count }))
      .sort((a, b) => b.n - a.n || a.name.localeCompare(b.name))
      .slice(0, 25),
  };
}
