import libcst as cst
from libcst.metadata import PositionProvider, CodeRange
from libcst.helpers import (
    get_absolute_module_from_package_for_import,
    get_full_name_for_node,
)
from typing import Dict, Optional, List, cast, DefaultDict
from collections import defaultdict
from pathlib import Path
import libcst.helpers as helpers

from .models import UsageLocation, ReferenceType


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


class UsageScanVisitor(cst.CSTVisitor):
    """A sophisticated LibCST visitor that maps code identifiers and import paths back to their FQNs."""
    METADATA_DEPENDENCIES = (PositionProvider,)

    def __init__(
        self,
        file_path: Path,
        local_symbols: Dict[str, str],
        registry: UsageRegistry,
        current_module_fqn: Optional[str] = None,
        is_init_file: bool = False,
    ):
        self.file_path = file_path
        self.local_symbols = local_symbols
        # active_symbols starts with local definitions but grows as we encounter imports
        self.active_symbols = local_symbols.copy()
        self.registry = registry
        self.current_module_fqn = current_module_fqn
        self.is_init_file = is_init_file

        self.current_package = None
        if current_module_fqn:
            if is_init_file:
                self.current_package = current_module_fqn
            elif "." in current_module_fqn:
                self.current_package = current_module_fqn.rsplit(".", 1)[0]
            else:
                self.current_package = ""

    def _register_node(
        self,
        node: cst.CSTNode,
        fqn: str,
        ref_type: ReferenceType,
        expand_prefixes: bool = True,
    ):
        """Internal helper to capture metadata and register a usage location."""
        pos = cast(CodeRange, self.get_metadata(PositionProvider, node))
        loc = UsageLocation(
            file_path=self.file_path,
            lineno=pos.start.line,
            col_offset=pos.start.column,
            end_lineno=pos.end.line,
            end_col_offset=pos.end.column,
            ref_type=ref_type,
            target_node_fqn=fqn,
        )
        self.registry.register(fqn, loc)
        # Also register against prefixes for namespace refactoring
        if ref_type == ReferenceType.IMPORT_PATH and expand_prefixes:
            parts = fqn.split(".")
            for i in range(1, len(parts)):
                prefix_fqn = ".".join(parts[:i])
                self.registry.register(prefix_fqn, loc)

    def visit_Name(self, node: cst.Name):
        target_fqn = self.active_symbols.get(node.value)
        if target_fqn:
            self._register_node(node, target_fqn, ReferenceType.SYMBOL)

    def visit_ClassDef(self, node: cst.ClassDef) -> Optional[bool]:
        if self.current_module_fqn:
            class_fqn = f"{self.current_module_fqn}.{node.name.value}"
            self._register_node(node.name, class_fqn, ReferenceType.SYMBOL)
        return True

    def visit_FunctionDef(self, node: cst.FunctionDef) -> Optional[bool]:
        if self.current_module_fqn:
            func_fqn = f"{self.current_module_fqn}.{node.name.value}"
            self._register_node(node.name, func_fqn, ReferenceType.SYMBOL)
        return True

    def visit_Import(self, node: cst.Import) -> Optional[bool]:
        for alias in node.names:
            absolute_module = get_full_name_for_node(alias.name)
            if absolute_module:
                self._register_node(
                    alias.name, absolute_module, ReferenceType.IMPORT_PATH
                )

                # Update active_symbols
                # Case 1: import a.b.c as d -> local 'd' maps to 'a.b.c'
                if alias.asname:
                    if isinstance(alias.asname.name, cst.Name):
                        local_name = alias.asname.name.value
                        self.active_symbols[local_name] = absolute_module
                # Case 2: import a.b.c -> local 'a' maps to 'a'
                else:
                    top_level = absolute_module.split(".")[0]
                    self.active_symbols[top_level] = top_level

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
            # Check if this is a relative import (node.relative is a sequence of Dots)
            is_relative = len(node.relative) > 0

            if node.module:
                self._register_node(
                    node.module,
                    absolute_module,
                    ReferenceType.IMPORT_PATH,
                    expand_prefixes=not is_relative,
                )

            # Handle "from x import *"
            if isinstance(node.names, cst.ImportStar):
                return True

            for alias in node.names:
                if isinstance(alias, cst.ImportAlias):
                    name_node = alias.name
                    imported_name = get_full_name_for_node(name_node)
                    if imported_name:
                        full_fqn = f"{absolute_module}.{imported_name}"
                        self._register_node(name_node, full_fqn, ReferenceType.SYMBOL)

                        # Update active_symbols
                        # from x import y as z -> local 'z' maps to 'x.y'
                        local_name = imported_name
                        if alias.asname and isinstance(alias.asname.name, cst.Name):
                            local_name = alias.asname.name.value

                        self.active_symbols[local_name] = full_fqn

        # Prevent visiting children to avoid double-counting in visit_Name
        return False

    def visit_Attribute(self, node: cst.Attribute) -> Optional[bool]:
        full_name = helpers.get_full_name_for_node(node)
        if not full_name:
            return True

        parts = full_name.split(".")
        if not parts:
            return True

        root_name = parts[0]
        root_fqn = self.active_symbols.get(root_name)

        if root_fqn:
            suffix = ".".join(parts[1:])
            absolute_fqn = f"{root_fqn}.{suffix}" if suffix else root_fqn
            self._register_node(node, absolute_fqn, ReferenceType.SYMBOL)

        return True
