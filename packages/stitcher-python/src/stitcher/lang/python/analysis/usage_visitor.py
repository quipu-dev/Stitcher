import libcst as cst
from libcst.metadata import PositionProvider, CodeRange
from libcst.helpers import (
    get_absolute_module_from_package_for_import,
    get_full_name_for_node,
)
from typing import Dict, Optional, List, Set, cast, DefaultDict
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path
import libcst.helpers as helpers

from stitcher.spec.index import ScopeBindingRecord, ScopeRecord
from stitcher.spec.usage import ReferenceType, UsageLocation
from .scope import module_scope_id, scope_id_for_kind


class UsageRegistry:
    """A global-in-context index of symbol usages discovered during scanning."""

    def __init__(self):
        # Key: Target FQN (The "Real" Name, e.g., "pkg.mod.Class")
        # Value: List of locations where this symbol is used/referenced
        self._index: DefaultDict[str, List[UsageLocation]] = defaultdict(list)

    def register(self, target_fqn: str, location: UsageLocation):
        self._index[target_fqn].append(location)

    def get_usages(self, target_fqn: str) -> List[UsageLocation]:
        return self._index.get(target_fqn, [])

    def get_all_usages(self) -> Dict[str, List[UsageLocation]]:
        return self._index


@dataclass
class _Binding:
    """A name bound in a lexical scope."""

    target_fqn: Optional[str] = None
    module_specifier: Optional[str] = None
    imported_name: Optional[str] = None
    local_name: Optional[str] = None
    is_type_only: bool = False
    is_relative: bool = False
    module_specifier_raw: Optional[str] = None
    relative_level: int = 0
    kind: str = "assignment"


@dataclass
class _Scope:
    id: str
    kind: str
    parent_id: Optional[str]
    name: Optional[str]
    logical_path: str
    fqn: Optional[str]
    bindings: Dict[str, _Binding] = field(default_factory=dict)


def _is_type_checking_test(node: cst.BaseExpression) -> bool:
    name = helpers.get_full_name_for_node(node)
    return name in {"TYPE_CHECKING", "typing.TYPE_CHECKING"}


class UsageScanVisitor(cst.CSTVisitor):
    """Maps identifiers and import paths back to their FQNs with scope metadata."""

    METADATA_DEPENDENCIES = (PositionProvider,)

    def __init__(
        self,
        file_path: Path,
        local_symbols: Dict[str, str],
        registry: UsageRegistry,
        current_module_fqn: Optional[str] = None,
        is_init_file: bool = False,
        rel_path: Optional[str] = None,
    ):
        self.file_path = file_path
        self.local_symbols = local_symbols
        # active_symbols starts with local definitions but grows as we encounter imports
        self.active_symbols = local_symbols.copy()
        self.registry = registry
        self.current_module_fqn = current_module_fqn
        self.is_init_file = is_init_file
        self.rel_path = rel_path or file_path.as_posix()

        self.current_package = None
        if current_module_fqn:
            if is_init_file:
                self.current_package = current_module_fqn
            elif "." in current_module_fqn:
                self.current_package = current_module_fqn.rsplit(".", 1)[0]
            else:
                self.current_package = ""

        self.scopes: List[ScopeRecord] = []
        self.bindings: List[ScopeBindingRecord] = []
        self._used_scope_ids: Set[str] = set()
        self._skip_registration: Set[int] = set()
        self._annotation_depth = 0
        self._type_checking_depth = 0

        root_id = module_scope_id(self.rel_path)
        self._used_scope_ids.add(root_id)
        self.scopes.append(
            ScopeRecord(
                id=root_id,
                file_id=0,
                kind="module",
                parent_id=None,
                name=None,
                logical_path="",
            )
        )
        self._scope_stack: List[_Scope] = [
            _Scope(
                id=root_id,
                kind="module",
                parent_id=None,
                name=None,
                logical_path="",
                fqn=current_module_fqn,
            )
        ]

    # -- scope helpers -----------------------------------------------------

    @property
    def _scope(self) -> _Scope:
        return self._scope_stack[-1]

    def module_type_only_names(self) -> Set[str]:
        root = self._scope_stack[0]
        return {name for name, bound in root.bindings.items() if bound.is_type_only}

    def _unique_scope_id(self, base: str) -> str:
        if base not in self._used_scope_ids:
            self._used_scope_ids.add(base)
            return base
        counter = 2
        while f"{base}#{counter}" in self._used_scope_ids:
            counter += 1
        unique = f"{base}#{counter}"
        self._used_scope_ids.add(unique)
        return unique

    def _pos(self, node: cst.CSTNode) -> tuple[int, int, int, int]:
        try:
            pos = cast(CodeRange, self.get_metadata(PositionProvider, node))
        except KeyError:
            return (0, 0, 0, 0)
        return (pos.start.line, pos.start.column, pos.end.line, pos.end.column)

    def _push_scope(
        self, kind: str, name: str, node: cst.CSTNode
    ) -> _Scope:
        parent = self._scope
        logical_path = (
            f"{parent.logical_path}.{name}" if parent.logical_path else name
        )
        base = scope_id_for_kind(self.rel_path, kind, logical_path)
        scope_id = self._unique_scope_id(base)
        fqn = (
            f"{self.current_module_fqn}.{logical_path}"
            if self.current_module_fqn
            else logical_path
        )
        lineno, col, end_lineno, end_col = self._pos(node)
        self.scopes.append(
            ScopeRecord(
                id=scope_id,
                file_id=0,
                parent_id=parent.id,
                kind=kind,
                name=name,
                logical_path=logical_path,
                lineno=lineno,
                col_offset=col,
                end_lineno=end_lineno,
                end_col_offset=end_col,
            )
        )
        scope = _Scope(
            id=scope_id,
            kind=kind,
            parent_id=parent.id,
            name=name,
            logical_path=logical_path,
            fqn=fqn,
        )
        self._scope_stack.append(scope)
        return scope

    def _lookup(self, name: str) -> Optional[_Binding]:
        for scope in reversed(self._scope_stack):
            bound = scope.bindings.get(name)
            if bound is not None:
                return bound
        fqn = self.local_symbols.get(name)
        if fqn:
            return _Binding(target_fqn=fqn, local_name=name, kind="definition")
        return None

    def _resolve_full_name(self, full_name: Optional[str]) -> Optional[_Binding]:
        if not full_name:
            return None
        parts = full_name.split(".")
        root = self._lookup(parts[0])
        if root is None or not root.target_fqn:
            return None
        target = root.target_fqn
        if len(parts) > 1:
            target = f"{target}.{'.'.join(parts[1:])}"
        return _Binding(
            target_fqn=target,
            module_specifier=root.module_specifier,
            imported_name=root.imported_name,
            local_name=root.local_name or parts[0],
            is_type_only=root.is_type_only,
            is_relative=root.is_relative,
            module_specifier_raw=root.module_specifier_raw,
            relative_level=root.relative_level,
            kind=root.kind,
        )

    def _bind(
        self,
        scope: _Scope,
        name: str,
        kind: str,
        node: cst.CSTNode,
        target_fqn: Optional[str] = None,
        module_specifier: Optional[str] = None,
        imported_name: Optional[str] = None,
        is_type_only: bool = False,
        is_relative: bool = False,
        module_specifier_raw: Optional[str] = None,
        relative_level: int = 0,
    ) -> None:
        binding = _Binding(
            target_fqn=target_fqn,
            module_specifier=module_specifier,
            imported_name=imported_name,
            local_name=name,
            is_type_only=is_type_only,
            is_relative=is_relative,
            module_specifier_raw=module_specifier_raw,
            relative_level=relative_level,
            kind=kind,
        )
        existing = scope.bindings.get(name)
        if not (existing is not None and not existing.is_type_only and is_type_only):
            # A runtime binding survives a later TYPE_CHECKING-only rebinding.
            scope.bindings[name] = binding
        lineno, col, _, _ = self._pos(node)
        self.bindings.append(
            ScopeBindingRecord(
                scope_id=scope.id,
                name=name,
                kind=kind,
                target_fqn=target_fqn,
                module_specifier=module_specifier,
                imported_name=imported_name,
                is_type_only=is_type_only,
                lineno=lineno,
                col_offset=col,
            )
        )
    # -- reference registration -------------------------------------------

    def _register_node(
        self,
        node: cst.CSTNode,
        fqn: str,
        ref_type: ReferenceType,
        binding: Optional[_Binding] = None,
        edge_kind: str = "references",
    ):
        """Internal helper to capture metadata and register a usage location."""
        lineno, col, end_lineno, end_col = self._pos(node)
        is_type_only = (
            self._annotation_depth > 0
            or self._type_checking_depth > 0
            or bool(binding and binding.is_type_only)
        )
        loc = UsageLocation(
            file_path=self.file_path,
            lineno=lineno,
            col_offset=col,
            end_lineno=end_lineno,
            end_col_offset=end_col,
            ref_type=ref_type,
            target_node_fqn=fqn,
            module_specifier=binding.module_specifier if binding else None,
            imported_name=binding.imported_name if binding else None,
            local_name=binding.local_name if binding else None,
            is_type_only=is_type_only,
            is_relative=bool(binding and binding.is_relative),
            module_specifier_raw=(
                binding.module_specifier_raw if binding else None
            ),
            relative_level=binding.relative_level if binding else 0,
            edge_kind=edge_kind,
            scope_id=self._scope.id,
        )
        self.registry.register(fqn, loc)

    # -- scope visitors ----------------------------------------------------

    def visit_ClassDef(self, node: cst.ClassDef) -> Optional[bool]:
        name = node.name.value
        parent_path = self._scope.logical_path
        class_fqn: Optional[str] = None
        if self.current_module_fqn:
            class_fqn = (
                f"{self.current_module_fqn}.{parent_path}.{name}"
                if parent_path
                else f"{self.current_module_fqn}.{name}"
            )
            self._skip_registration.add(id(node.name))
            self._register_node(
                node.name,
                class_fqn,
                ReferenceType.SYMBOL,
                edge_kind="references",
            )
        self._bind(
            self._scope,
            name,
            "definition",
            node.name,
            target_fqn=class_fqn,
        )
        for base in node.bases:
            base_expr = base.value if isinstance(base, cst.Arg) else base
            full_name = helpers.get_full_name_for_node(base_expr)
            root = self._resolve_full_name(full_name)
            if root and root.target_fqn:
                self._skip_registration.add(id(base_expr))
                self._register_node(
                    base_expr,
                    root.target_fqn,
                    ReferenceType.SYMBOL,
                    binding=root,
                    edge_kind="inherits",
                )
        self._push_scope("class", name, node)
        return True

    def leave_ClassDef(self, original_node: cst.ClassDef) -> None:
        if len(self._scope_stack) > 1:
            self._scope_stack.pop()

    def visit_FunctionDef(self, node: cst.FunctionDef) -> Optional[bool]:
        name = node.name.value
        if self.current_module_fqn:
            parent_path = self._scope.logical_path
            func_fqn = (
                f"{self.current_module_fqn}.{parent_path}.{name}"
                if parent_path
                else f"{self.current_module_fqn}.{name}"
            )
            self._skip_registration.add(id(node.name))
            self._register_node(
                node.name,
                func_fqn,
                ReferenceType.SYMBOL,
                edge_kind="references",
            )
        else:
            func_fqn = name
        self._bind(
            self._scope,
            name,
            "definition",
            node.name,
            target_fqn=func_fqn if self.current_module_fqn else None,
        )
        enclosing_kind = self._scope.kind
        enclosing_fqn = self._scope.fqn
        scope = self._push_scope("function", name, node)
        # Bind parameters (including self/cls) in the new scope.
        params = [
            *node.params.params,
            *node.params.kwonly_params,
        ]
        if node.params.star_arg is not cst.MaybeSentinel.DEFAULT:
            params.append(node.params.star_arg)
        if node.params.star_kwarg is not None:
            params.append(node.params.star_kwarg)
        for param in params:
            param_name = getattr(param, "name", None)
            if isinstance(param_name, cst.Name):
                self._skip_registration.add(id(param_name))
                target = None
                if param_name.value == "self" and enclosing_kind == "class":
                    target = enclosing_fqn
                elif param_name.value == "cls" and enclosing_kind == "class":
                    target = enclosing_fqn
                self._bind(
                    scope,
                    param_name.value,
                    "parameter",
                    param_name,
                    target_fqn=target,
                )
        return True

    def leave_FunctionDef(self, original_node: cst.FunctionDef) -> None:
        if len(self._scope_stack) > 1:
            self._scope_stack.pop()

    def visit_If(self, node: cst.If) -> Optional[bool]:
        if _is_type_checking_test(node.test):
            self._type_checking_depth += 1
        return True

    def leave_If(self, original_node: cst.If) -> None:
        if _is_type_checking_test(original_node.test):
            self._type_checking_depth = max(0, self._type_checking_depth - 1)

    def visit_Annotation(self, node: cst.Annotation) -> Optional[bool]:
        self._annotation_depth += 1
        return True

    def leave_Annotation(self, original_node: cst.Annotation) -> None:
        self._annotation_depth = max(0, self._annotation_depth - 1)

    # -- bindings ----------------------------------------------------------

    def _bind_assignment(self, node: cst.CSTNode) -> None:
        if isinstance(node, cst.Name):
            self._bind(self._scope, node.value, "assignment", node)

    def visit_Assign(self, node: cst.Assign) -> Optional[bool]:
        for target in node.targets:
            self._bind_assignment(target.target)
        return True

    def visit_AnnAssign(self, node: cst.AnnAssign) -> Optional[bool]:
        self._bind_assignment(node.target)
        return True

    def visit_AugAssign(self, node: cst.AugAssign) -> Optional[bool]:
        self._bind_assignment(node.target)
        return True

    def visit_For(self, node: cst.For) -> Optional[bool]:
        self._bind_assignment(node.target)
        return True

    def visit_NamedExpr(self, node: cst.NamedExpr) -> Optional[bool]:
        self._bind_assignment(node.target)
        return True

    def visit_With(self, node: cst.With) -> Optional[bool]:
        for item in node.items:
            target = item.asname
            if target is not None and isinstance(target.name, cst.Name):
                self._bind(self._scope, target.name.value, "assignment", target.name)
        return True

    # -- references --------------------------------------------------------

    def visit_Name(self, node: cst.Name):
        if id(node) in self._skip_registration:
            return
        binding = self._lookup(node.value)
        if binding and binding.target_fqn:
            edge_kind = "type_ref" if self._annotation_depth else "references"
            self._register_node(
                node,
                binding.target_fqn,
                ReferenceType.SYMBOL,
                binding=binding,
                edge_kind=edge_kind,
            )

    def visit_Import(self, node: cst.Import) -> Optional[bool]:
        for alias in node.names:
            absolute_module = get_full_name_for_node(alias.name)
            if not absolute_module:
                continue
            top_level = absolute_module.split(".")[0]
            if alias.asname and isinstance(alias.asname.name, cst.Name):
                local_name = alias.asname.name.value
                target_fqn = absolute_module
                name_node: cst.CSTNode = alias.asname.name
            else:
                # ``import a.b.c`` binds only ``a`` in the local namespace.
                local_name = top_level
                target_fqn = top_level
                name_node = alias.name

            self._register_node(
                alias.name,
                absolute_module,
                ReferenceType.IMPORT_PATH,
                binding=_Binding(
                    target_fqn=absolute_module,
                    module_specifier=absolute_module,
                    module_specifier_raw=absolute_module,
                    relative_level=0,
                    imported_name=None,
                    local_name=local_name,
                    kind="import",
                ),
                edge_kind="imports",
            )
            self._bind(
                self._scope,
                local_name,
                "import",
                name_node,
                target_fqn=target_fqn,
                module_specifier=absolute_module,
                imported_name=None,
                is_type_only=self._type_checking_depth > 0,
                module_specifier_raw=absolute_module,
                relative_level=0,
            )
            self.active_symbols[local_name] = target_fqn

        # Prevent visiting children to avoid double-counting in visit_Name
        return False

    def visit_ImportFrom(self, node: cst.ImportFrom) -> Optional[bool]:
        absolute_module = None
        try:
            package_ctx = self.current_package if self.current_package else None
            absolute_module = get_absolute_module_from_package_for_import(
                package_ctx, node
            )
        except Exception:
            pass

        if absolute_module:
            relative_level = len(node.relative)
            is_relative = relative_level > 0
            module_text = get_full_name_for_node(node.module) if node.module else ""
            module_specifier_raw = ("." * relative_level) + (module_text or "")
            if node.module:
                self._register_node(
                    node.module,
                    absolute_module,
                    ReferenceType.IMPORT_PATH,
                    binding=_Binding(
                        target_fqn=absolute_module,
                        module_specifier=absolute_module,
                        module_specifier_raw=module_specifier_raw,
                        relative_level=relative_level,
                        imported_name=None,
                        local_name=None,
                        is_relative=is_relative,
                        kind="import",
                    ),
                    edge_kind="imports",
                )

            # Handle "from x import *"
            if isinstance(node.names, cst.ImportStar):
                return True

            for alias in node.names:
                if not isinstance(alias, cst.ImportAlias):
                    continue
                name_node = alias.name
                imported_name = get_full_name_for_node(name_node)
                if not imported_name:
                    continue
                full_fqn = (
                    f"{absolute_module}.{imported_name}"
                    if absolute_module
                    else imported_name
                )
                local_name = imported_name
                if alias.asname and isinstance(alias.asname.name, cst.Name):
                    local_name = alias.asname.name.value
                    bind_node: cst.CSTNode = alias.asname.name
                else:
                    bind_node = name_node

                binding = _Binding(
                    target_fqn=full_fqn,
                    module_specifier=absolute_module,
                    module_specifier_raw=module_specifier_raw,
                    relative_level=relative_level,
                    imported_name=imported_name,
                    local_name=local_name,
                    is_type_only=self._type_checking_depth > 0,
                    is_relative=is_relative,
                    kind="import",
                )
                self._register_node(
                    name_node,
                    full_fqn,
                    ReferenceType.SYMBOL,
                    binding=binding,
                    edge_kind="imports",
                )
                self._bind(
                    self._scope,
                    local_name,
                    "import",
                    bind_node,
                    target_fqn=full_fqn,
                    module_specifier=absolute_module,
                    imported_name=imported_name,
                    is_type_only=self._type_checking_depth > 0,
                    is_relative=is_relative,
                    module_specifier_raw=module_specifier_raw,
                    relative_level=relative_level,
                )
                self.active_symbols[local_name] = full_fqn

        # Prevent visiting children to avoid double-counting in visit_Name
        return False

    def visit_Attribute(self, node: cst.Attribute) -> Optional[bool]:
        if id(node) in self._skip_registration:
            return True
        full_name = helpers.get_full_name_for_node(node)
        binding = self._resolve_full_name(full_name)
        if binding and binding.target_fqn:
            edge_kind = "type_ref" if self._annotation_depth else "references"
            self._register_node(
                node,
                binding.target_fqn,
                ReferenceType.SYMBOL,
                binding=binding,
                edge_kind=edge_kind,
            )
        return True

    def visit_Call(self, node: cst.Call) -> Optional[bool]:
        func = node.func
        full_name = helpers.get_full_name_for_node(func)
        binding = self._resolve_full_name(full_name)
        if binding and binding.target_fqn:
            self._skip_registration.add(id(func))
            self._register_node(
                func,
                binding.target_fqn,
                ReferenceType.SYMBOL,
                binding=binding,
                edge_kind="calls",
            )
        return True
