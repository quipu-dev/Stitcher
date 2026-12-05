/**
 * Collect TypeScript lexical scopes and name bindings.
 *
 * Scope IDs are stable, workspace-relative strings. Bindings map a name to a
 * symbol SURI when one exists, otherwise to null (locals, parameters,
 * external imports). The presence of a key is what lets an AI tell a
 * module-level symbol from a same-named local.
 */

const FUNCTION_LIKE = new Set([
  'FunctionDeclaration',
  'FunctionExpression',
  'ArrowFunction',
  'MethodDeclaration',
  'ConstructorDeclaration',
  'GetAccessorDeclaration',
  'SetAccessorDeclaration',
]);

function isFunctionLike(Node, node) {
  return (
    Node.isFunctionDeclaration?.(node) ||
    Node.isFunctionExpression?.(node) ||
    Node.isArrowFunction?.(node) ||
    Node.isMethodDeclaration?.(node) ||
    Node.isConstructorDeclaration?.(node) ||
    Node.isGetAccessorDeclaration?.(node) ||
    Node.isSetAccessorDeclaration?.(node) ||
    FUNCTION_LIKE.has(node.getKindName())
  );
}

export function collectScopes({
  sourceFiles,
  Node,
  SyntaxKind,
  VariableDeclarationKind,
  declToId,
  moduleIdByFile,
  relOf,
  fileIdOf,
  moduleKindOf,
}) {
  const scopes = [];
  const scopeByNode = new WeakMap();
  const scopeById = new Map();
  const moduleScopeByFile = new Map();
  const scopeForDecl = new Map();
  const usedIds = new Set();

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

  const uniqueId = (base) => {
    if (!usedIds.has(base)) {
      usedIds.add(base);
      return base;
    }
    let index = 2;
    while (usedIds.has(`${base}#${index}`)) index += 1;
    const id = `${base}#${index}`;
    usedIds.add(id);
    return id;
  };

  for (const sf of sourceFiles) {
    const relative = relOf(sf.getFilePath());
    const fileId = fileIdOf(relative);
    const moduleId = uniqueId(`scope:${relative}:module`);
    const moduleAnchor = moduleIdByFile?.get(sf.getFilePath()) || null;
    const moduleScope = {
      id: moduleId,
      file_id: fileId,
      parent_id: null,
      kind: 'module',
      name: null,
      logical_path: '',
      range: rangeOf(sf),
      id_kind: 'named',
      anchor_symbol_id: moduleAnchor,
      bindings: {},
    };
    if (moduleKindOf && moduleKindOf(sf.getFilePath()) === 'commonjs') {
      for (const name of ['require', 'module', 'exports', '__filename', '__dirname']) {
        moduleScope.bindings[name] = null;
      }
    }
    scopes.push(moduleScope);
    scopeById.set(moduleId, moduleScope);
    scopeByNode.set(sf, moduleId);
    moduleScopeByFile.set(sf.getFilePath(), moduleId);
    scopeForDecl.set(declKey(sf), moduleId);

    const stack = [
      { id: moduleId, kind: 'module', logicalPath: '', anchor: moduleAnchor },
    ];
    const current = () => stack[stack.length - 1];

    const push = (kind, name, node, logicalName) => {
      const parent = current();
      const logicalPath = parent.logicalPath
        ? `${parent.logicalPath}.${logicalName}`
        : logicalName;
      const id = uniqueId(`scope:${relative}:${kind}:${logicalPath}`);
      const declaredId = declToId.get(declKey(node)) || null;
      const syntheticName =
        !name || name === '<arrow>' || name === '<anonymous>';
      const anonymousKind =
        kind === 'block' || kind === 'for' || kind === 'catch';
      const idKind =
        !anonymousKind && !syntheticName && declaredId ? 'named' : 'anonymous';
      const anchor = declaredId || parent.anchor || null;
      const scope = {
        id,
        file_id: fileId,
        parent_id: parent.id,
        kind,
        name,
        logical_path: logicalPath,
        range: rangeOf(node),
        id_kind: idKind,
        anchor_symbol_id: anchor,
        bindings: {},
      };
      scopes.push(scope);
      scopeById.set(id, scope);
      scopeByNode.set(node, id);
      stack.push({ id, kind, logicalPath, anchor });
      return scope;
    };

    const pop = () => {
      if (stack.length > 1) stack.pop();
    };

    const bind = (name, targetId = null) => {
      if (!name) return;
      currentScope().bindings[name] = targetId || null;
    };

    const currentScope = () => scopeById.get(current().id);

    const bindIn = (scopeId, name, targetId = null) => {
      if (!name) return;
      const scope = scopeById.get(scopeId);
      if (scope) scope.bindings[name] = targetId || null;
    };

    const nearestFunctionScope = () => {
      for (let index = stack.length - 1; index >= 0; index -= 1) {
        if (stack[index].kind === 'function' || stack[index].kind === 'module') {
          return stack[index].id;
        }
      }
      return moduleId;
    };

    const markDecl = (node) => {
      scopeForDecl.set(declKey(node), current().id);
    };

    const bindingNames = (nameNode) => {
      if (!nameNode) return [];
      if (Node.isIdentifier(nameNode)) return [nameNode.getText()];
      if (Node.isObjectBindingPattern(nameNode)) {
        const names = [];
        for (const element of nameNode.getElements()) {
          names.push(...bindingNames(element.getNameNode()));
        }
        return names;
      }
      if (Node.isArrayBindingPattern(nameNode)) {
        const names = [];
        for (const element of nameNode.getElements()) {
          if (element.getNameNode) {
            names.push(...bindingNames(element.getNameNode()));
          }
        }
        return names;
      }
      return [nameNode.getText()];
    };

    const bindDeclarationInstance = (node, nameNode, targetId) => {
      for (const name of bindingNames(nameNode)) {
        bind(name, targetId);
      }
      markDecl(node);
    };

    const visit = (node) => {
      let pushed = false;

      if (Node.isModuleDeclaration(node)) {
        const name = node.getName();
        bind(name, declToId.get(declKey(node)));
        push('namespace', name, node, name);
        pushed = true;
      } else if (Node.isClassDeclaration(node) || Node.isClassExpression(node)) {
        const name = node.getName?.() || '<anonymous>';
        if (Node.isClassDeclaration(node)) {
          bind(name, declToId.get(declKey(node)));
          markDecl(node);
        }
        push('class', name, node, name);
        pushed = true;
      } else if (isFunctionLike(Node, node)) {
        const name =
          node.getName?.() ||
          (node.getKindName() === 'ArrowFunction' ? '<arrow>' : '<anonymous>');
        if (Node.isFunctionDeclaration(node)) {
          bind(name, declToId.get(declKey(node)));
          markDecl(node);
        }
        if (
          Node.isMethodDeclaration(node) ||
          Node.isConstructorDeclaration(node) ||
          Node.isGetAccessorDeclaration(node) ||
          Node.isSetAccessorDeclaration(node)
        ) {
          const parentScopeId = current().id;
          if (name) {
            bindIn(parentScopeId, name, declToId.get(declKey(node)));
          }
          scopeForDecl.set(declKey(node), parentScopeId);
        }
        push('function', name, node, name);
        pushed = true;
      } else if (Node.isCatchClause(node)) {
        push('catch', 'catch', node, '<catch>');
        pushed = true;
        const variable = node.getVariableDeclaration?.();
        if (variable) {
          for (const name of bindingNames(variable.getNameNode())) {
            bind(name, null);
          }
        }
      } else if (
        Node.isForStatement(node) ||
        Node.isForInStatement(node) ||
        Node.isForOfStatement(node)
      ) {
        push('for', 'for', node, '<for>');
        pushed = true;
      } else if (Node.isBlock(node)) {
        const parent = node.getParent();
        if (!parent || !isFunctionLike(Node, parent)) {
          push('block', 'block', node, '<block>');
          pushed = true;
        }
      }

      if (Node.isImportDeclaration(node)) {
        const defaultImport = node.getDefaultImport?.();
        if (defaultImport) bindIn(moduleId, defaultImport.getText());
        const namespace = node.getNamespaceImport?.();
        if (namespace) bindIn(moduleId, namespace.getText());
        for (const named of node.getNamedImports?.() || []) {
          bindIn(
            moduleId,
            (named.getAliasNode?.() || named.getNameNode()).getText(),
          );
        }
      } else if (Node.isImportEqualsDeclaration(node)) {
        bindIn(moduleId, node.getName());
      } else if (Node.isVariableDeclaration(node)) {
        const declarationList = node.getParentIfKind?.(
          SyntaxKind.VariableDeclarationList,
        );
        const declarationKind = declarationList?.getDeclarationKind?.();
        const isVar = declarationKind === VariableDeclarationKind.Var;
        const targetScope = isVar ? nearestFunctionScope() : current().id;
        const targetId = declToId.get(declKey(node));
        for (const name of bindingNames(node.getNameNode())) {
          bindIn(targetScope, name, targetId);
        }
        markDecl(node);
      } else if (Node.isParameterDeclaration(node)) {
        for (const name of bindingNames(node.getNameNode())) {
          bind(name, null);
        }
      } else if (Node.isPropertyDeclaration(node)) {
        const memberName = node.getName?.();
        if (memberName) {
          bindIn(current().id, memberName, declToId.get(declKey(node)));
        }
        markDecl(node);
      } else if (Node.isInterfaceDeclaration(node)) {
        bind(node.getName(), declToId.get(declKey(node)));
        markDecl(node);
      } else if (Node.isTypeAliasDeclaration(node)) {
        bind(node.getName(), declToId.get(declKey(node)));
        markDecl(node);
      } else if (Node.isEnumDeclaration(node)) {
        bind(node.getName(), declToId.get(declKey(node)));
        markDecl(node);
      } else if (
        Node.isPropertySignature(node) ||
        Node.isMethodSignature(node) ||
        Node.isEnumMember(node)
      ) {
        markDecl(node);
      }

      for (const child of node.getChildren()) visit(child);
      if (pushed) pop();
    };

    visit(sf);
  }

  const scopeIdOf = (node) => {
    let current = node;
    while (current) {
      const id = scopeByNode.get(current);
      if (id) return id;
      current = current.getParent();
    }
    const sf = node.getSourceFile();
    return moduleScopeByFile.get(sf.getFilePath()) || null;
  };

  return { scopes, scopeIdOf, scopeForDecl, moduleScopeByFile };
}
