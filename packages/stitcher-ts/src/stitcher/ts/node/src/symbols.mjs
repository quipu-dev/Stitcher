import { createHash } from 'node:crypto';

import {
  isDeclarationFile,
  isGeneratedFile,
  isTestFile,
  languageOf,
} from './constants.mjs';

const CODE_EXT_RE = /\.(tsx?|mts|cts|jsx?|mjs|cjs)$/i;

function stripExtension(path) {
  return path.replace(CODE_EXT_RE, '');
}

function hashText(text) {
  return `sha256:${createHash('sha256').update(text, 'utf8').digest('hex')}`;
}

// Map `files.lines` counts content lines, matching Python's
// `len(text.splitlines())`: a trailing newline does not add a final line.
function lineCount(text) {
  if (!text) return 0;
  const parts = text.split('\n');
  return text.endsWith('\n') ? parts.length - 1 : parts.length;
}

function lastLineLength(text) {
  if (!text) return 0;
  const end = text.endsWith('\n') ? text.length - 1 : text.length;
  const start = text.lastIndexOf('\n', end - 1) + 1;
  const last = text.slice(start, end);
  return last.endsWith('\r') ? last.length - 1 : last.length;
}

export function collectSymbols({
  sourceFiles,
  Node,
  SyntaxKind,
  relOf,
  packageOf,
  moduleKindOf,
}) {
  const symbols = [];
  const files = [];
  const declToId = new Map();
  const declScopeKey = new Map();
  const moduleIdByFile = new Map();
  const symbolByLogical = new Map();
  const usedModuleIds = new Set();

  const declKey = (node) =>
    `${node.getSourceFile().getFilePath()}:${node.getStart()}`;

  // ts-morph's getLineAndColumnAtPos uses 1-based lines and 1-based
  // columns; the map contract uses 1-based lines and 0-based columns.
  const pointOf = (sf, pos) => {
    const point = sf.getLineAndColumnAtPos(pos);
    return [point.line, Math.max(0, point.column - 1)];
  };

  const rangeOf = (sf, node, nameNode = null) => {
    const target = nameNode || node;
    return {
      start: pointOf(sf, target.getStart()),
      end: pointOf(sf, target.getEnd()),
    };
  };

  const declarationRangeOf = (sf, node) => {
    let start = node.getStart();
    const decorators = node.getDecorators?.() || [];
    if (decorators.length) {
      start = decorators[decorators.length - 1].getEnd();
      const text = sf.getFullText();
      while (start < text.length && /\s/.test(text[start])) start += 1;
    }
    return { start: pointOf(sf, start), end: pointOf(sf, node.getEnd()) };
  };

  const mergeRange = (left, right) => ({
    start:
      left.start[0] < right.start[0] ||
      (left.start[0] === right.start[0] && left.start[1] <= right.start[1])
        ? left.start
        : right.start,
    end:
      left.end[0] > right.end[0] ||
      (left.end[0] === right.end[0] && left.end[1] >= right.end[1])
        ? left.end
        : right.end,
  });

  const modifiersOf = (node) => {
    try {
      return (node.getModifiers?.() || []).map((item) => item.getText());
    } catch {
      return [];
    }
  };

  const visibilityOf = (node) => {
    const modifiers = modifiersOf(node);
    if (modifiers.includes('private')) return 'private';
    if (modifiers.includes('protected')) return 'protected';
    return 'public';
  };

  const isAmbient = (node, filePath) =>
    isDeclarationFile(filePath) ||
    modifiersOf(node).includes('declare') ||
    Boolean(node.hasModifier?.(SyntaxKind.DeclareKeyword));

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

  const addSymbol = (node, opts) => {
    const sf = node.getSourceFile();
    const filePath = sf.getFilePath();
    const relative = relOf(filePath);
    const fileId = `file:${relative}`;
    const range = rangeOf(sf, node, opts.nameNode || null);
    const declarationRange = declarationRangeOf(sf, node);
    const logical = opts.logical;
    const baseId = `ts://${relative}#${logical}`;
    const existing = symbolByLogical.get(baseId);
    if (existing) {
      declToId.set(declKey(node), existing.id);
      if (!existing.declarations) {
        existing.declarations = [
          { file_id: existing.file_id, range: existing.range },
        ];
      }
      existing.declarations.push({ file_id: fileId, range });
      existing.declaration_range = mergeRange(
        existing.declaration_range,
        declarationRange
      );
      if (opts.exported) existing.exported = true;
      if (opts.isDefault) existing.is_default = true;
      return existing.id;
    }

    const symbol = {
      id: baseId,
      file_id: fileId,
      name: opts.name,
      kind: opts.kind,
      canonical_fqn: `${stripExtension(relative)}#${logical}`,
      logical_path: logical,
      range,
      name_range: range,
      declaration_range: declarationRange,
      scope_id: null,
      exported: !!opts.exported,
      is_default: !!opts.isDefault,
      is_type_only: !!opts.isTypeOnly,
      visibility: opts.visibility ?? 'public',
      is_ambient: !!opts.isAmbient,
      is_declared: !!opts.isDeclared,
      is_optional: !!opts.isOptional,
    };
    symbols.push(symbol);
    symbolByLogical.set(baseId, symbol);
    declToId.set(declKey(node), symbol.id);
    declScopeKey.set(symbol.id, declKey(node));
    return symbol.id;
  };

  for (const sf of sourceFiles) {
    const filePath = sf.getFilePath();
    const relative = relOf(filePath);
    const text = sf.getFullText();
    const declaration = isDeclarationFile(relative);
    const ambient = declaration;

    files.push({
      id: `file:${relative}`,
      path: relative,
      language: languageOf(relative),
      module_fqn: stripExtension(relative),
      package: packageOf(filePath),
      content_hash: hashText(text),
      bytes: Buffer.byteLength(text),
      lines: lineCount(text),
      is_test: isTestFile(relative),
      is_declaration: declaration,
      is_generated: isGeneratedFile(relative, text),
      module_kind: moduleKindOf ? moduleKindOf(filePath) : null,
    });

    let moduleId = `ts://${relative}`;
    if (usedModuleIds.has(moduleId)) {
      moduleId = `${moduleId}#module`;
    }
    usedModuleIds.add(moduleId);
    symbols.push({
      id: moduleId,
      file_id: `file:${relative}`,
      name: relative.split('/').pop().replace(CODE_EXT_RE, ''),
      kind: 'module',
      canonical_fqn: stripExtension(relative),
      logical_path: '<module>',
      range: {
        start: [1, 0],
        end: [
          Math.max(1, lineCount(text)),
          lineCount(text) ? lastLineLength(text) : 0,
        ],
      },
      name_range: {
        start: [1, 0],
        end: [
          Math.max(1, lineCount(text)),
          lineCount(text) ? lastLineLength(text) : 0,
        ],
      },
      declaration_range: {
        start: [1, 0],
        end: [
          Math.max(1, lineCount(text)),
          lineCount(text) ? lastLineLength(text) : 0,
        ],
      },
      scope_id: null,
      exported: true,
      is_default: false,
      is_type_only: false,
      visibility: 'public',
      is_ambient: ambient,
      is_declared: true,
      is_optional: false,
    });
    moduleIdByFile.set(filePath, moduleId);
    declScopeKey.set(moduleId, declKey(sf));

    for (const stmt of sf.getStatements()) {
      const exported = exportedInfo(stmt);
      if (Node.isClassDeclaration(stmt)) {
        const name = stmt.getName() || '<default>';
        addSymbol(stmt, {
          name,
          kind: 'class',
          logical: name,
          nameNode: stmt.getNameNode?.(),
          ...exported,
          isAmbient: isAmbient(stmt, relative),
          isDeclared: isAmbient(stmt, relative),
        });
        for (const member of stmt.getMembers()) {
          let memberName = null;
          let memberKind = null;
          let memberNameNode = member.getNameNode?.() ?? null;
          if (Node.isMethodDeclaration(member)) {
            memberName = member.getName() || '<method>';
            memberKind = 'method';
          } else if (Node.isConstructorDeclaration(member)) {
            memberName = 'constructor';
            memberKind = 'constructor';
            // A constructor has no name node; point the range at the
            // `constructor` keyword instead of the whole member.
            memberNameNode =
              member.getFirstChildByKind(SyntaxKind.ConstructorKeyword) || member;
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
              nameNode: memberNameNode,
              exported: false,
              isDefault: false,
              isTypeOnly: false,
              visibility: visibilityOf(member),
              isOptional: Boolean(member.hasQuestionToken?.()),
              isAmbient: isAmbient(member, relative),
              isDeclared: isAmbient(member, relative),
            });
          }
        }
      } else if (Node.isInterfaceDeclaration(stmt)) {
        const name = stmt.getName();
        addSymbol(stmt, {
          name,
          kind: 'interface',
          logical: name,
          nameNode: stmt.getNameNode?.(),
          ...exported,
          isTypeOnly: true,
          isDeclared: true,
          isAmbient: isAmbient(stmt, relative),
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
              nameNode: member.getNameNode?.(),
              exported: false,
              isDefault: false,
              isTypeOnly: true,
              isDeclared: true,
              isOptional: Boolean(member.hasQuestionToken?.()),
            });
          }
        }
      } else if (Node.isTypeAliasDeclaration(stmt)) {
        const name = stmt.getName();
        addSymbol(stmt, {
          name,
          kind: 'type_alias',
          logical: name,
          nameNode: stmt.getNameNode?.(),
          ...exported,
          isTypeOnly: true,
          isDeclared: true,
          isAmbient: isAmbient(stmt, relative),
        });
      } else if (Node.isEnumDeclaration(stmt)) {
        const name = stmt.getName();
        addSymbol(stmt, {
          name,
          kind: 'enum',
          logical: name,
          nameNode: stmt.getNameNode?.(),
          ...exported,
          isAmbient: isAmbient(stmt, relative),
          isDeclared: isAmbient(stmt, relative),
        });
        for (const member of stmt.getMembers()) {
          const memberName = member.getName();
          addSymbol(member, {
            name: memberName,
            kind: 'enum_member',
            logical: `${name}.${memberName}`,
            nameNode: member.getNameNode?.(),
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
          nameNode: stmt.getNameNode?.(),
          ...exported,
          isAmbient: isAmbient(stmt, relative),
          isDeclared: isAmbient(stmt, relative),
        });
      } else if (Node.isVariableStatement(stmt)) {
        for (const declarationNode of stmt.getDeclarations()) {
          const name = declarationNode.getName();
          if (name.startsWith('{') || name.startsWith('[')) continue;
          addSymbol(declarationNode, {
            name,
            kind: 'variable',
            logical: name,
            nameNode: declarationNode.getNameNode?.(),
            ...exported,
            isAmbient: isAmbient(declarationNode, relative),
            isDeclared: isAmbient(declarationNode, relative),
          });
        }
      } else if (Node.isModuleDeclaration(stmt)) {
        const name = stmt.getName();
        addSymbol(stmt, {
          name,
          kind: 'namespace',
          logical: name,
          nameNode: stmt.getNameNode?.(),
          ...exported,
          isAmbient: isAmbient(stmt, relative),
          isDeclared: isAmbient(stmt, relative),
        });
      }
    }
  }

  return { symbols, files, declToId, declScopeKey, moduleIdByFile };
}
