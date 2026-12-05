"""Lexical scope helpers for the Python adapter.

The index stores a scope tree so that a consumer can tell a module-level
``OldHelper`` from a local variable of the same name.  Scope identifiers are
stable strings derived from the workspace-relative file path and the dotted
path of the definition inside the module.
"""

from typing import Dict, Optional

from stitcher.spec import ModuleDef


def module_scope_id(rel_path: str) -> str:
    return f"scope:{rel_path}:module"


def class_scope_id(rel_path: str, logical_path: str) -> str:
    return f"scope:{rel_path}:class:{logical_path}"


def function_scope_id(rel_path: str, logical_path: str) -> str:
    return f"scope:{rel_path}:function:{logical_path}"


def scope_id_for_kind(rel_path: str, kind: str, logical_path: str) -> str:
    if kind == "module":
        return module_scope_id(rel_path)
    return f"scope:{rel_path}:{kind}:{logical_path}"


class ScopeAnalyzer:
    def build_from_ir(
        self, module: ModuleDef, logical_module_fqn: str
    ) -> Dict[str, str]:
        """
        Builds a local symbol map (name -> FQN) from a Stitcher ModuleDef IR.
        This map is used by UsageScanVisitor to resolve names in a file's scope.
        """
        local_symbols: Dict[str, str] = {}

        # 1. Register imported aliases (e.g., 'helper' -> 'pkg.utils.helper')
        for attr in module.attributes:
            if attr.alias_target:
                local_symbols[attr.name] = attr.alias_target

        # 2. Register local definitions
        def register_local(name: str, parent_fqn: str = "") -> str:
            fqn = (
                f"{parent_fqn}.{name}" if parent_fqn else f"{logical_module_fqn}.{name}"
            )
            local_symbols[name] = fqn
            return fqn

        for func in module.functions:
            register_local(func.name)

        for cls in module.classes:
            register_local(cls.name)
            # Register class-level aliases
            for attr in cls.attributes:
                if attr.alias_target:
                    local_symbols[attr.name] = attr.alias_target
            # Methods are handled by visitor's scope analysis (e.g., self.method)

        return local_symbols


def split_logical_path(logical_path: Optional[str]) -> list[str]:
    if not logical_path:
        return []
    return logical_path.split(".")
