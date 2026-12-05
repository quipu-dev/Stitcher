import {
  classifyDeclaration,
  classifyModule,
} from './classify.mjs';
import { isRelativeSpecifier } from './constants.mjs';

function edgeKindFor(kind, explicit) {
  if (explicit) return explicit;
  switch (kind) {
    case 'import':
      return 'imports';
    case 'export':
    case 'export_clause':
    case 'reexport':
      return 'exports';
    case 'call':
    case 'instantiate':
      return 'calls';
    case 'glob':
      return 'imports';
    case 'type':
      return 'type_ref';
    case 'jsx':
      return 'jsx';
    default:
      return 'references';
  }
}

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
  fileIdOf,
  scopeIdOf,
  isInternal,
}) {
  const references = [];
  const moduleSpecifiers = new Map();
  const importBindings = { internal: 0, external: 0, unresolved: 0, asset: 0 };
  const callStats = { internal: 0, external: 0, unresolved: 0, glob: 0 };
  const jsxStats = { internal: 0, external: 0, unresolved: 0 };
  const unresolvedSamples = [];
  const unresolvedCallTop = new Map();
  const symbolById = new Map(symbols.map((symbol) => [symbol.id, symbol]));
  const skipIds = new WeakSet();

  const skipNodeTree = (node) => {
    if (!node) return;
    if (Node.isIdentifier(node)) skipIds.add(node);
    for (const descendant of node.getDescendantsOfKind(SyntaxKind.Identifier)) {
      skipIds.add(descendant);
    }
  };

  const isDeclarationName = (node) => {
    const parent = node.getParent();
    if (!parent) return false;
    try {
      if (parent.getNameNode?.() === node) return true;
    } catch {
      // Not every parent exposes getNameNode.
    }
    if (
      Node.isImportSpecifier(parent) ||
      Node.isExportSpecifier(parent) ||
      Node.isNamespaceImport(parent) ||
      Node.isImportClause(parent) ||
      Node.isBindingElement(parent) ||
      Node.isTypeParameterDeclaration(parent)
    ) {
      return true;
    }
    return false;
  };

  const declKey = (node) =>
    `${node.getSourceFile().getFilePath()}:${node.getStart()}`;

  const rangeOf = (node) => {
    const sf = node.getSourceFile();
    const start = sf.getLineAndColumnAtPos(node.getStart());
    const end = sf.getLineAndColumnAtPos(node.getEnd());
    // ts-morph columns are 1-based; the map contract is 0-based.
    return {
      start: [start.line, Math.max(0, start.column - 1)],
      end: [end.line, Math.max(0, end.column - 1)],
    };
  };

  const sourceSymbolOf = (node) => {
    let current = node.getParent();
    while (current) {
      const id = declToId.get(declKey(current));
      if (id) return id;
      current = current.getParent();
    }
    return null;
  };

  const hasOptionalChain = (node) => {
    let current = node;
    while (current) {
      try {
        if (current.getQuestionDotToken?.()) return true;
      } catch {
        // Not every node exposes a question-dot token.
      }
      current = current.getParent();
    }
    return false;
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

  const resolveSymbol = (initial, seen = new Set()) => {
    if (!initial) return null;
    try {
      let symbol = initial;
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
      // Unresolvable symbols degrade to null.
    }
    return null;
  };

  const resolveNodeSymbol = (node, seen = new Set()) => {
    if (!node) return null;
    try {
      return resolveSymbol(node.getSymbol(), seen);
    } catch {
      return null;
    }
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

  const resolveModuleSourceFile = (spec, fromFile) => {
    if (!spec) return null;
    try {
      const resolved = ts.resolveModuleName(
        spec,
        fromFile,
        project.getCompilerOptions(),
        ts.sys,
      ).resolvedModule;
      if (!resolved) return null;
      return project.getSourceFile(resolved.resolvedFileName) || null;
    } catch {
      return null;
    }
  };

  const propertyNameOf = (node) => {
    try {
      if (Node.isPropertyAccessExpression(node)) return node.getName();
      if (Node.isElementAccessExpression(node)) {
        const argument = node.getArgumentExpression();
        if (argument && Node.isStringLiteral(argument)) {
          return argument.getLiteralValue();
        }
      }
    } catch {
      // Fall through.
    }
    return null;
  };

  const isModuleExports = (node) =>
    Node.isPropertyAccessExpression(node) &&
    Node.isIdentifier(node.getExpression()) &&
    node.getExpression().getText() === 'module' &&
    node.getName() === 'exports';

  const isExportsMember = (node) => {
    if (!Node.isPropertyAccessExpression(node)) return false;
    const expression = node.getExpression();
    if (Node.isIdentifier(expression) && expression.getText() === 'exports') {
      return true;
    }
    return isModuleExports(expression);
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
    skipNodeTree(node);
    const sf = node.getSourceFile();
    const relative = relOf(sf.getFilePath());
    const range = rangeOf(node);
    const target = opts.target ? symbolById.get(opts.target) : null;
    const module = opts.module ?? null;
    const moduleRange = opts.moduleNode ? rangeOf(opts.moduleNode) : null;
    references.push({
      source_file_id: fileIdOf(relative),
      target_id: opts.target ?? null,
      target_fqn: opts.targetFqn ?? target?.canonical_fqn ?? null,
      target_file: target?.file_id?.slice('file:'.length) ?? null,
      kind,
      edge_kind: edgeKindFor(kind, opts.edgeKind),
      range,
      resolution: opts.resolution ?? null,
      scope_id: opts.scopeId ?? scopeIdOf(node),
      source_symbol_id: opts.sourceSymbolId ?? sourceSymbolOf(node),
      module_specifier: module,
      module_specifier_range: moduleRange,
      imported_name: opts.imported ?? null,
      local_name:
        opts.local !== undefined
          ? opts.local
          : Node.isIdentifier(node)
            ? node.getText()
            : null,
      import_kind: opts.importKind ?? null,
      is_type_only: !!opts.typeOnly,
      is_relative: opts.isRelative ?? (module ? isRelativeSpecifier(module) : false),
      is_reexport: !!opts.isReexport,
      is_optional_chain: opts.isOptionalChain ?? hasOptionalChain(node),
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

  const requireCallOf = (node) => {
    if (!Node.isCallExpression(node)) return null;
    const expression = node.getExpression();
    const text = expression.getText();
    const isRequire = text === 'require';
    const isDynamic = expression.getKind() === SyntaxKind.ImportKeyword;
    if (!isRequire && !isDynamic) return null;
    const argument = node.getArguments()[0];
    let spec = null;
    try {
      if (argument && Node.isStringLiteral(argument)) {
        spec = argument.getLiteralValue();
      }
    } catch {
      // Keep unresolved.
    }
    return { spec, argument, isRequire, isDynamic };
  };

  const calleeNodeOf = (expression) =>
    Node.isPropertyAccessExpression(expression)
      ? expression.getNameNode()
      : expression;

  const calleeLabelOf = (expression) => {
    try {
      if (
        Node.isIdentifier(expression) ||
        Node.isPropertyAccessExpression(expression) ||
        Node.isElementAccessExpression(expression)
      ) {
        return expression.getText();
      }
    } catch {
      // Fall through.
    }
    return '<expression>';
  };

  // `import.meta.glob(...)` is a bundler primitive: it names module patterns
  // that cannot be resolved to a single file, but the dependency site must
  // still be visible. Both string and array first arguments are accepted.
  const globPatternsOf = (node) => {
    const expression = node.getExpression();
    if (!Node.isPropertyAccessExpression(expression)) return null;
    const name = expression.getName();
    if (name !== 'glob' && name !== 'globEager') return null;
    let ownerText = '';
    try {
      ownerText = expression.getExpression().getText();
    } catch {
      return null;
    }
    if (ownerText !== 'import.meta') return null;
    const patterns = [];
    const collect = (argument) => {
      if (!argument) return;
      try {
        if (
          Node.isStringLiteral(argument) ||
          Node.isNoSubstitutionTemplateLiteral(argument)
        ) {
          patterns.push({ node: argument, spec: argument.getLiteralValue() });
          return;
        }
        if (Node.isArrayLiteralExpression(argument)) {
          for (const element of argument.getElements()) collect(element);
        }
      } catch {
        // Ignore malformed patterns.
      }
    };
    collect(node.getArguments()[0]);
    return patterns.length > 0 ? patterns : null;
  };

  const noteUnresolved = (kind, name, resolution, sf, node) => {
    if (unresolvedSamples.length >= 25) return;
    const point = sf.getLineAndColumnAtPos(node.getStart());
    unresolvedSamples.push({
      file: relOf(sf.getFilePath()),
      line: point.line,
      kind,
      name,
      resolution,
    });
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

        const anyNamed = declaration.getNamedImports().length > 0;
        const defaultImport = declaration.getDefaultImport();
        const namespace = declaration.getNamespaceImport();
        if (!anyNamed && !defaultImport && !namespace) {
          // Side-effect import: `import "./styles.css"`.
          addRef('import', declaration.getModuleSpecifier() || declaration, {
            module: spec,
            moduleNode: declaration.getModuleSpecifier(),
            imported: null,
            local: null,
            importKind: 'side_effect',
            typeOnly: declaration.isTypeOnly(),
            resolution,
            target: modSf ? moduleIdByFile.get(modSf.getFilePath()) : null,
          });
          recordBinding(resolution);
          continue;
        }

        for (const named of declaration.getNamedImports()) {
          const imported = named.getName();
          const target = resolveImportName(imported, modSf, named.getNameNode());
          recordBinding(resolution);
          addRef('import', named.getNameNode(), {
            module: spec,
            moduleNode: declaration.getModuleSpecifier(),
            imported,
            local: named.getAliasNode()?.getText?.() ?? imported,
            importKind:
              declaration.isTypeOnly() || named.isTypeOnly()
                ? 'type_only'
                : 'named',
            typeOnly: declaration.isTypeOnly() || named.isTypeOnly(),
            resolution,
            target,
          });
        }

        if (defaultImport) {
          const target = resolveImportName('default', modSf, defaultImport);
          recordBinding(resolution);
          addRef('import', defaultImport, {
            module: spec,
            moduleNode: declaration.getModuleSpecifier(),
            imported: 'default',
            local: defaultImport.getText(),
            importKind: declaration.isTypeOnly() ? 'type_only' : 'default',
            typeOnly: declaration.isTypeOnly(),
            resolution,
            target,
          });
        }

        if (namespace) {
          const target = modSf ? moduleIdByFile.get(modSf.getFilePath()) : null;
          recordBinding(resolution);
          addRef('import', namespace, {
            module: spec,
            moduleNode: declaration.getModuleSpecifier(),
            imported: '*',
            local: namespace.getText(),
            importKind: declaration.isTypeOnly() ? 'type_only' : 'namespace',
            typeOnly: declaration.isTypeOnly(),
            resolution,
            target,
          });
        }
      }

      for (const declaration of sf.getDescendantsOfKind(
        SyntaxKind.VariableDeclaration,
      )) {
        const initializer = declaration.getInitializer?.();
        const call = requireCallOf(initializer);
        if (!call) continue;
        const nameNode = declaration.getNameNode();
        if (!Node.isObjectBindingPattern(nameNode)) continue;
        const modSf = resolveModuleSourceFile(call.spec, sf.getFilePath());
        const resolution = call.spec
          ? classifyModule(call.spec, modSf, sf.getFilePath(), {
              project,
              ts,
              isInternal,
            })
          : 'unresolved';
        for (const element of nameNode.getElements()) {
          if (!Node.isBindingElement(element)) continue;
          const propertyNode = element.getPropertyNameNode?.() || element.getNameNode();
          const imported = propertyNode.getText().replace(/^['"]|['"]$/g, '');
          const local = element.getName();
          const target = resolveImportName(imported, modSf, propertyNode);
          addRef('import', propertyNode, {
            module: call.spec,
            moduleNode: call.argument,
            imported,
            local,
            importKind: 'require',
            edgeKind: 'imports',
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
          addRef('reexport', declaration.getModuleSpecifier() || declaration, {
            module: spec,
            moduleNode: declaration.getModuleSpecifier(),
            imported: '*',
            resolution,
            target,
            isReexport: true,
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
          addRef(spec ? 'reexport' : 'export_clause', named.getNameNode(), {
            module: spec ?? null,
            moduleNode: declaration.getModuleSpecifier(),
            imported: name,
            local: named.getAliasNode()?.getText?.() ?? name,
            typeOnly: declaration.isTypeOnly() || named.isTypeOnly(),
            resolution,
            target,
            isReexport: Boolean(spec),
          });
        }

        if (
          spec &&
          !declaration.isNamespaceExport() &&
          declaration.getNamedExports().length === 0
        ) {
          // Plain `export * from "./x"` has no named exports and no namespace.
          const target = modSf ? moduleIdByFile.get(modSf.getFilePath()) : null;
          addRef('reexport', declaration.getModuleSpecifier() || declaration, {
            module: spec,
            moduleNode: declaration.getModuleSpecifier(),
            imported: '*',
            resolution,
            target,
            isReexport: true,
          });
        }
      }

      for (const declaration of sf.getImportEqualsDeclarations?.() || []) {
        const ref = declaration.getModuleReference?.();
        let spec = null;
        try {
          if (ref && Node.isExternalModuleReference(ref)) {
            const expression = ref.getExpression();
            if (expression && Node.isStringLiteral(expression)) {
              spec = expression.getLiteralValue();
            }
          }
        } catch {
          // Keep unresolved.
        }
        const target = resolveNodeSymbol(declaration.getNameNode());
        addRef('import', declaration.getNameNode(), {
          module: spec,
          moduleNode:
            ref && Node.isExternalModuleReference(ref)
              ? ref.getExpression()
              : null,
          imported: '*',
          local: declaration.getName(),
          importKind: 'namespace',
          resolution: spec
            ? classifyModule(spec, null, sf.getFilePath(), {
                project,
                ts,
                isInternal,
              })
            : 'unresolved',
          target,
        });
      }

      for (const statement of sf.getStatements()) {
        if (!Node.isExportAssignment(statement)) continue;
        const { target, resolution } = classifyTarget(statement.getExpression());
        addRef('export_clause', statement, {
          module: null,
          imported: 'default',
          resolution,
          target,
        });
      }

      const addCommonJsExport = (valueNode, exportedName) => {
        if (!valueNode || !exportedName) return;
        if (Node.isObjectLiteralExpression(valueNode)) {
          for (const property of valueNode.getProperties()) {
            if (Node.isPropertyAssignment(property)) {
              const nameNode = property.getNameNode();
              const name = nameNode.getText().replace(/^['"]|['"]$/g, '');
              addCommonJsExport(property.getInitializer(), name);
            } else if (Node.isShorthandPropertyAssignment(property)) {
              const name = property.getName();
              const target =
                resolveNodeSymbol(property.getNameNode()) ||
                resolveSymbol(property.getValueSymbol?.());
              addRef('export_clause', property.getNameNode(), {
                module: null,
                imported: name,
                local: name,
                resolution: target ? 'internal' : 'unresolved',
                target,
                edgeKind: 'exports',
              });
            }
          }
          return;
        }
        const { target, resolution } = classifyTarget(valueNode);
        addRef('export_clause', valueNode, {
          module: null,
          imported: exportedName,
          local: valueNode.getText(),
          resolution: target ? 'internal' : resolution,
          target,
          edgeKind: 'exports',
        });
      };

      for (const node of sf.getDescendantsOfKind(SyntaxKind.BinaryExpression)) {
        if (node.getOperatorToken().getText() !== '=') continue;
        const left = node.getLeft();
        const right = node.getRight();
        if (isModuleExports(left)) {
          addCommonJsExport(right, 'default');
        } else if (isExportsMember(left)) {
          const name = propertyNameOf(left);
          if (name) addCommonJsExport(right, name);
        } else if (Node.isIdentifier(left) && left.getText() === 'exports') {
          addRef('export_clause', left, {
            module: null,
            imported: 'default',
            resolution: 'unresolved',
            target: null,
            edgeKind: 'exports',
          });
        }
      }

      const jsxNodes = [
        ...sf.getDescendantsOfKind(SyntaxKind.JsxOpeningElement),
        ...sf.getDescendantsOfKind(SyntaxKind.JsxSelfClosingElement),
      ];
      for (const node of jsxNodes) {
        const tag = node.getTagNameNode();
        const text = tag.getText();
        if (!text || /^[a-z]/.test(text) || text.includes('-')) continue;
        const { target, resolution } = classifyTarget(tag);
        if (resolution === 'internal') jsxStats.internal++;
        else if (resolution === 'external' || resolution === 'asset') {
          jsxStats.external++;
        } else {
          jsxStats.unresolved++;
          noteUnresolved('jsx', text, resolution, sf, tag);
        }
        addRef('jsx', tag, {
          resolution,
          target,
          imported: text,
          local: text,
        });
      }

      for (const node of sf.getDescendantsOfKind(SyntaxKind.TypeReference)) {
        if (node.getFirstAncestorByKind(SyntaxKind.HeritageClause)) continue;
        const typeName = node.getTypeName();
        // `as const` surfaces as a TypeReference named `const`; it is a
        // const assertion, not a type usage.
        if (typeName.getText() === 'const') continue;
        const { target, resolution } = classifyTarget(typeName);
        addRef('type', typeName, {
          typeOnly: true,
          resolution,
          target,
        });
      }

      for (const node of sf.getDescendantsOfKind(SyntaxKind.HeritageClause)) {
        const token = node.getToken();
        const kind =
          token === SyntaxKind.ImplementsKeyword ? 'implements' : 'inherits';
        for (const typeNode of node.getTypeNodes()) {
          const { target, resolution } = classifyTarget(typeNode.getExpression());
          addRef('heritage', typeNode, {
            edgeKind: kind,
            resolution,
            target,
          });
        }
      }

      for (const node of sf.getDescendantsOfKind(SyntaxKind.CallExpression)) {
        const expression = node.getExpression();
        const text = expression.getText();
        const globPatterns = globPatternsOf(node);
        if (globPatterns) {
          for (const pattern of globPatterns) {
            addRef('glob', pattern.node, {
              module: pattern.spec,
              moduleNode: pattern.node,
              imported: null,
              local: null,
              importKind: 'glob',
              edgeKind: 'imports',
              resolution: 'pattern',
              isRelative: isRelativeSpecifier(pattern.spec),
            });
            callStats.glob++;
          }
          continue;
        }
        if (text === 'require' && node.getArguments().length > 0) {
          const argument = node.getArguments()[0];
          let spec = null;
          try {
            if (Node.isStringLiteral(argument)) spec = argument.getLiteralValue();
          } catch {
            // Keep unresolved.
          }
          const modSf = resolveModuleSourceFile(spec, sf.getFilePath());
          const resolution = spec
            ? classifyModule(spec, modSf, sf.getFilePath(), {
                project,
                ts,
                isInternal,
              })
            : 'unresolved';
          addRef('require', node, {
            module: spec,
            moduleNode: argument,
            local: null,
            imported: null,
            importKind: 'require',
            edgeKind: 'imports',
            resolution,
            target: modSf ? moduleIdByFile.get(modSf.getFilePath()) : null,
          });
          continue;
        }
        if (expression.getKind() === SyntaxKind.ImportKeyword) {
          const argument = node.getArguments()[0];
          let spec = null;
          try {
            if (argument && Node.isStringLiteral(argument)) {
              spec = argument.getLiteralValue();
            }
          } catch {
            // Keep unresolved.
          }
          const modSf = resolveModuleSourceFile(spec, sf.getFilePath());
          const resolution = spec
            ? classifyModule(spec, modSf, sf.getFilePath(), {
                project,
                ts,
                isInternal,
              })
            : 'unresolved';
          addRef('dynamic_import', node, {
            module: spec,
            moduleNode: argument,
            local: null,
            imported: null,
            importKind: 'dynamic',
            edgeKind: 'imports',
            resolution,
            target: modSf ? moduleIdByFile.get(modSf.getFilePath()) : null,
          });
          continue;
        }

        const { target, resolution } = classifyTarget(expression);
        const calleeNode = calleeNodeOf(expression);
        const label = calleeLabelOf(expression);
        if (resolution === 'internal') {
          callStats.internal++;
          addRef('call', calleeNode, { resolution, target });
          continue;
        }
        if (resolution === 'external' || resolution === 'asset') {
          callStats.external++;
          addRef('call', calleeNode, { resolution, targetFqn: label });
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
        addRef('call', calleeNode, { resolution });
        noteUnresolved('call', callee, resolution, sf, node);
      }

      for (const node of sf.getDescendantsOfKind(SyntaxKind.NewExpression)) {
        const expression = node.getExpression();
        const { target, resolution } = classifyTarget(expression);
        const calleeNode = calleeNodeOf(expression);
        if (target) {
          addRef('instantiate', calleeNode, {
            edgeKind: 'calls',
            resolution,
            target,
          });
        } else if (resolution === 'external' || resolution === 'asset') {
          addRef('instantiate', calleeNode, {
            edgeKind: 'calls',
            resolution,
            targetFqn: calleeLabelOf(expression),
          });
        } else {
          addRef('instantiate', calleeNode, {
            edgeKind: 'calls',
            resolution,
          });
        }
      }

      // Generic identifier usages make the map edit-complete for renames
      // that are neither imports, calls, types, heritage nor JSX.
      for (const node of sf.getDescendantsOfKind(SyntaxKind.Identifier)) {
        if (skipIds.has(node) || isDeclarationName(node)) continue;
        const target = resolveNodeSymbol(node);
        if (!target || !symbolById.has(target)) continue;
        addRef('reference', node, {
          edgeKind: 'references',
          resolution: 'internal',
          target,
          local: node.getText(),
        });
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
      .sort((a, b) => b.n - a.n || (a.name < b.name ? -1 : a.name > b.name ? 1 : 0))
      .slice(0, 25),
  };
}
