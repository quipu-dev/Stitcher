export function collectSymbols({ sourceFiles, Node, relOf }) {
  const symbols = [];
  const declToId = new Map();
  const moduleIdByFile = new Map();
  const usedIds = new Set();
  const files = [];

  const declKey = (node) =>
    `${node.getSourceFile().getFilePath()}:${node.getStart()}`;

  const loc = (sf, pos) => {
    const point = sf.getLineAndColumnAtPos(pos);
    return { line: point.line, column: point.column };
  };

  const uniqueId = (base, sf, pos) => {
    let id = base;
    if (usedIds.has(id)) {
      const point = sf.getLineAndColumnAtPos(pos);
      id = `${base}@L${point.line}C${point.column}`;
    }
    let index = 2;
    while (usedIds.has(id)) id = `${base}@${index++}`;
    usedIds.add(id);
    return id;
  };

  const addSymbol = (node, opts) => {
    const sf = node.getSourceFile();
    const start = node.getStart();
    const end = node.getEnd();
    const begin = loc(sf, start);
    const finish = loc(sf, end);
    const relative = relOf(sf.getFilePath());
    const id = uniqueId(`ts://${relative}#${opts.logical}`, sf, start);
    symbols.push({
      id,
      file: relative,
      name: opts.name,
      kind: opts.kind,
      logical_path: opts.logical,
      canonical_fqn: `${relative.replace(/\.(tsx?|mts|cts)$/, '')}#${opts.logical}`,
      exported: !!opts.exported,
      is_default: !!opts.isDefault,
      is_type_only: !!opts.isTypeOnly,
      lineno: begin.line,
      col_offset: begin.column,
      end_lineno: finish.line,
      end_col_offset: finish.column,
    });
    declToId.set(declKey(node), id);
    return id;
  };

  const exportedInfo = (node) => {
    let exported = false;
    let isDefault = false;
    try {
      exported = node.isExported();
    } catch {
      // Ignore unsupported nodes.
    }
    try {
      isDefault = node.isDefaultExport();
    } catch {
      // Ignore unsupported nodes.
    }
    return { exported, isDefault };
  };

  for (const sf of sourceFiles) {
    const relative = relOf(sf.getFilePath());
    const text = sf.getFullText();
    files.push({
      path: relative,
      bytes: Buffer.byteLength(text),
      lines: text.length ? text.split('\n').length : 0,
      language: 'typescript',
    });

    const moduleId = uniqueId(`ts://${relative}`, sf, 0);
    symbols.push({
      id: moduleId,
      file: relative,
      name: relative.split('/').pop().replace(/\.(tsx?|mts|cts)$/, ''),
      kind: 'module',
      logical_path: '<module>',
      canonical_fqn: relative.replace(/\.(tsx?|mts|cts)$/, ''),
      exported: true,
      is_default: false,
      is_type_only: false,
      lineno: 1,
      col_offset: 0,
      end_lineno: text.length ? text.split('\n').length : 0,
      end_col_offset: 0,
    });
    moduleIdByFile.set(sf.getFilePath(), moduleId);

    for (const stmt of sf.getStatements()) {
      if (Node.isClassDeclaration(stmt)) {
        const name = stmt.getName() || '<default>';
        addSymbol(stmt, {
          name,
          kind: 'class',
          logical: name,
          ...exportedInfo(stmt),
        });
        for (const member of stmt.getMembers()) {
          let memberName = null;
          let memberKind = null;
          if (Node.isMethodDeclaration(member)) {
            memberName = member.getName() || '<method>';
            memberKind = 'method';
          } else if (Node.isConstructorDeclaration(member)) {
            memberName = 'constructor';
            memberKind = 'constructor';
          } else if (Node.isPropertyDeclaration(member)) {
            memberName = member.getName() || '<prop>';
            memberKind = 'property';
          } else if (Node.isGetAccessorDeclaration(member)) {
            memberName = `get ${member.getName()}`;
            memberKind = 'accessor';
          } else if (Node.isSetAccessorDeclaration(member)) {
            memberName = `set ${member.getName()}`;
            memberKind = 'accessor';
          }
          if (memberName) {
            addSymbol(member, {
              name: memberName,
              kind: memberKind,
              logical: `${name}.${memberName}`,
              exported: false,
              isDefault: false,
              isTypeOnly: false,
            });
          }
        }
      } else if (Node.isInterfaceDeclaration(stmt)) {
        const name = stmt.getName();
        addSymbol(stmt, {
          name,
          kind: 'interface',
          logical: name,
          ...exportedInfo(stmt),
          isTypeOnly: true,
        });
        for (const member of stmt.getMembers()) {
          let memberName = null;
          let memberKind = null;
          if (Node.isPropertySignature(member)) {
            memberName = member.getName();
            memberKind = 'property';
          } else if (Node.isMethodSignature(member)) {
            memberName = member.getName();
            memberKind = 'method';
          }
          if (memberName) {
            addSymbol(member, {
              name: memberName,
              kind: memberKind,
              logical: `${name}.${memberName}`,
              exported: false,
              isDefault: false,
              isTypeOnly: true,
            });
          }
        }
      } else if (Node.isTypeAliasDeclaration(stmt)) {
        const name = stmt.getName();
        addSymbol(stmt, {
          name,
          kind: 'type_alias',
          logical: name,
          ...exportedInfo(stmt),
          isTypeOnly: true,
        });
      } else if (Node.isEnumDeclaration(stmt)) {
        const name = stmt.getName();
        addSymbol(stmt, {
          name,
          kind: 'enum',
          logical: name,
          ...exportedInfo(stmt),
        });
        for (const member of stmt.getMembers()) {
          const memberName = member.getName();
          addSymbol(member, {
            name: memberName,
            kind: 'enum_member',
            logical: `${name}.${memberName}`,
            exported: false,
            isDefault: false,
            isTypeOnly: false,
          });
        }
      } else if (Node.isFunctionDeclaration(stmt)) {
        const name = stmt.getName() || '<default>';
        addSymbol(stmt, {
          name,
          kind: 'function',
          logical: name,
          ...exportedInfo(stmt),
        });
      } else if (Node.isVariableStatement(stmt)) {
        const info = exportedInfo(stmt);
        for (const declaration of stmt.getDeclarations()) {
          const name = declaration.getName();
          if (name.startsWith('{') || name.startsWith('[')) continue;
          addSymbol(declaration, {
            name,
            kind: 'variable',
            logical: name,
            ...info,
          });
        }
      } else if (Node.isModuleDeclaration(stmt)) {
        const name = stmt.getName();
        addSymbol(stmt, {
          name,
          kind: 'namespace',
          logical: name,
          ...exportedInfo(stmt),
        });
      }
    }
  }

  return { symbols, declToId, moduleIdByFile, files };
}
