from pathlib import Path
from typing import Dict, List, Tuple, Optional

from stitcher.spec import ModuleDef
from stitcher.spec.registry import LanguageAdapter
from stitcher.spec.index import (
    ParseResult,
    ReferenceRecord,
    ScopeBindingRecord,
    ScopeRecord,
    SymbolRecord,
)

import libcst as cst
from stitcher.spec import URIGeneratorProtocol

from .analysis.scope import (
    ScopeAnalyzer,
    class_scope_id,
    module_scope_id,
)
from .analysis.usage_visitor import UsageRegistry, UsageScanVisitor
from .analysis.utils import path_to_logical_fqn
from .parser.griffe import GriffePythonParser


class PythonAdapter(LanguageAdapter):
    def __init__(
        self,
        root_path: Path,
        search_paths: List[Path],
        uri_generator: URIGeneratorProtocol,
    ):
        self.root_path = root_path
        self.search_paths = search_paths
        self.parser = GriffePythonParser()
        self.uri_generator = uri_generator

    def _get_source_root_for_file(self, file_path: Path) -> Path:
        """Finds the deepest matching source root for a given file."""
        longest_match: Optional[Path] = None
        for root in self.search_paths:
            try:
                if file_path.is_relative_to(root):
                    if longest_match is None or len(root.parts) > len(
                        longest_match.parts
                    ):
                        longest_match = root
            except ValueError:  # For Python < 3.9 compatibility
                if str(file_path).startswith(str(root)):
                    if longest_match is None or len(root.parts) > len(
                        longest_match.parts
                    ):
                        longest_match = root
        return longest_match or self.root_path

    def parse(self, file_path: Path, content: str) -> ParseResult:
        source_root = self._get_source_root_for_file(file_path)
        fqn_rel_path = file_path.relative_to(source_root).as_posix()
        physical_rel_path = file_path.relative_to(self.root_path).as_posix()

        module_def = self.parser.parse(content, file_path=physical_rel_path)
        logical_module_fqn = path_to_logical_fqn(fqn_rel_path)

        references, scopes, bindings, type_only_names = self._extract_references(
            physical_rel_path, module_def, content, file_path, logical_module_fqn
        )
        symbols = self._extract_symbols(
            physical_rel_path,
            module_def,
            logical_module_fqn,
            type_only_names,
        )
        self._add_scope_symbols(
            symbols, scopes, physical_rel_path, logical_module_fqn
        )
        self._refine_symbol_ranges(symbols, references, bindings)
        return ParseResult(
            symbols=symbols,
            references=references,
            scopes=scopes,
            bindings=bindings,
        )

    def _extract_symbols(
        self,
        rel_path: str,
        module: ModuleDef,
        logical_module_fqn: str,
        type_only_names: Optional[set[str]] = None,
    ) -> List[SymbolRecord]:
        symbols: List[SymbolRecord] = []
        type_only_names = type_only_names or set()
        root_scope = module_scope_id(rel_path)

        module_name = logical_module_fqn.split(".")[-1]
        module_suri = self.uri_generator.generate_file_uri(rel_path)
        symbols.append(
            SymbolRecord(
                id=module_suri,
                name=module_name,
                kind="module",
                lineno=0,
                col_offset=0,
                end_lineno=0,
                end_col_offset=0,
                logical_path=None,
                canonical_fqn=logical_module_fqn,
                alias_target_fqn=None,
                alias_target_id=None,
                scope_id=root_scope,
                exported=False,
                is_type_only=False,
            )
        )

        def add(
            name: str,
            kind: str,
            entity: Optional[object] = None,
            parent_fragment: str = "",
            scope_id: str = root_scope,
        ) -> str:
            fragment = f"{parent_fragment}.{name}" if parent_fragment else name
            suri = self.uri_generator.generate_symbol_uri(rel_path, fragment)
            canonical_fqn = f"{logical_module_fqn}.{fragment}"

            loc = getattr(entity, "location", None)
            alias_target_fqn: Optional[str] = None
            final_kind = kind
            target_attr = getattr(entity, "alias_target", None)
            if target_attr:
                final_kind = "alias"
                alias_target_fqn = target_attr

            exported = (
                not parent_fragment
                and not name.startswith("_")
                and final_kind != "module"
            )
            declarations = [
                {
                    "file_id": f"file:{rel_path}",
                    "range": {
                        "start": [overload.lineno, overload.col_offset],
                        "end": [overload.end_lineno, overload.end_col_offset],
                    },
                }
                for overload in getattr(entity, "overload_locations", [])
            ]
            symbols.append(
                SymbolRecord(
                    id=suri,
                    name=name,
                    kind=final_kind,
                    lineno=loc.lineno if loc else 0,
                    col_offset=loc.col_offset if loc else 0,
                    end_lineno=loc.end_lineno if loc else 0,
                    end_col_offset=loc.end_col_offset if loc else 0,
                    logical_path=fragment,
                    canonical_fqn=canonical_fqn,
                    alias_target_fqn=alias_target_fqn,
                    alias_target_id=None,
                    scope_id=scope_id,
                    exported=exported,
                    is_type_only=(not parent_fragment and name in type_only_names),
                    is_property=bool(getattr(entity, "is_property", False)),
                    declarations=declarations or None,
                )
            )
            return fragment

        for func in module.functions:
            add(func.name, "function", func)

        for cls in module.classes:
            cls_frag = add(cls.name, "class", cls)
            cls_scope = class_scope_id(rel_path, cls_frag)
            for method in cls.methods:
                add(
                    method.name,
                    "method",
                    method,
                    parent_fragment=cls_frag,
                    scope_id=cls_scope,
                )
            for attr in cls.attributes:
                add(
                    attr.name,
                    "variable",
                    attr,
                    parent_fragment=cls_frag,
                    scope_id=cls_scope,
                )

        for attr in module.attributes:
            add(attr.name, "variable", attr)

        return symbols

    def _add_scope_symbols(
        self,
        symbols: List[SymbolRecord],
        scopes: List[ScopeRecord],
        rel_path: str,
        logical_module_fqn: str,
    ) -> None:
        """Add nested functions and classes that griffe's top level omits.

        Scopes already cover every lexical definition; reuse their logical
        paths and stable ids instead of walking the CST a second time.
        """
        existing = {
            symbol.canonical_fqn
            for symbol in symbols
            if symbol.canonical_fqn is not None
        }
        for scope in scopes:
            if scope.kind not in {"function", "class"}:
                continue
            if not scope.logical_path or "." not in scope.logical_path:
                continue
            canonical_fqn = f"{logical_module_fqn}.{scope.logical_path}"
            if canonical_fqn in existing:
                continue
            symbols.append(
                SymbolRecord(
                    id=self.uri_generator.generate_symbol_uri(
                        rel_path, scope.logical_path
                    ),
                    name=scope.name or scope.logical_path.rsplit(".", 1)[-1],
                    kind=scope.kind,
                    lineno=scope.lineno,
                    col_offset=scope.col_offset,
                    end_lineno=scope.end_lineno,
                    end_col_offset=scope.end_col_offset,
                    logical_path=scope.logical_path,
                    canonical_fqn=canonical_fqn,
                    alias_target_fqn=None,
                    alias_target_id=None,
                    scope_id=scope.parent_id,
                    exported=False,
                    is_type_only=False,
                )
            )
            existing.add(canonical_fqn)

    @staticmethod
    def _refine_symbol_ranges(
        symbols: List[SymbolRecord],
        references: List[ReferenceRecord],
        bindings: List[ScopeBindingRecord],
    ) -> None:
        """Give symbols the precise name range that griffe does not provide.

        Griffe locations only expose a start line.  The CST scan already
        records the exact name node for every definition and import, so use
        those ranges to make symbol records edit-complete.
        """
        definition_ranges: Dict[str, ReferenceRecord] = {}
        for ref in references:
            if (
                ref.edge_kind != "references"
                or ref.kind != "symbol"
                or not ref.target_fqn
                or ref.local_name is not None
                or ref.module_specifier is not None
            ):
                continue
            current = definition_ranges.get(ref.target_fqn)
            if current is None or (ref.lineno, ref.col_offset) < (
                current.lineno,
                current.col_offset,
            ):
                definition_ranges[ref.target_fqn] = ref

        for symbol in symbols:
            if symbol.kind == "module":
                continue
            ref = (
                definition_ranges.get(symbol.canonical_fqn)
                if symbol.canonical_fqn
                else None
            )
            if ref is not None and ref.end_lineno:
                end_limit = (
                    symbol.end_lineno
                    if symbol.end_lineno and symbol.end_lineno > symbol.lineno
                    else None
                )
                if ref.lineno >= symbol.lineno and (
                    end_limit is None or ref.lineno <= end_limit
                ):
                    symbol.lineno = ref.lineno
                    symbol.col_offset = ref.col_offset
                    symbol.end_lineno = ref.end_lineno
                    symbol.end_col_offset = ref.end_col_offset
                    continue

            for binding in bindings:
                if binding.name != symbol.name:
                    continue
                if binding.scope_id != symbol.scope_id:
                    continue
                if binding.kind == "import":
                    if symbol.kind != "alias":
                        continue
                    # The CST scan resolves relative imports correctly while
                    # griffe's alias target can be rooted at the physical path.
                    if binding.target_fqn:
                        symbol.alias_target_fqn = binding.target_fqn
                elif binding.kind == "assignment":
                    if binding.lineno != symbol.lineno:
                        continue
                else:
                    continue
                symbol.lineno = binding.lineno
                symbol.col_offset = binding.col_offset
                symbol.end_lineno = binding.lineno
                symbol.end_col_offset = binding.col_offset + len(symbol.name)
                if binding.kind == "import":
                    symbol.is_type_only = binding.is_type_only
                break

    def _extract_references(
        self,
        rel_path: str,
        module: ModuleDef,
        content: str,
        file_path: Path,
        logical_module_fqn: str,
    ) -> Tuple[
        List[ReferenceRecord], List[ScopeRecord], List[ScopeBindingRecord], set[str]
    ]:
        refs: List[ReferenceRecord] = []

        analyzer = ScopeAnalyzer()
        local_symbols = analyzer.build_from_ir(module, logical_module_fqn)

        try:
            wrapper = cst.MetadataWrapper(cst.parse_module(content))
            registry = UsageRegistry()
            visitor = UsageScanVisitor(
                file_path=file_path,
                local_symbols=local_symbols,
                registry=registry,
                current_module_fqn=logical_module_fqn,
                is_init_file=rel_path.endswith("__init__.py"),
                rel_path=rel_path,
            )
            wrapper.visit(visitor)

            for target_fqn, locations in registry.get_all_usages().items():
                for loc in locations:
                    refs.append(
                        ReferenceRecord(
                            target_fqn=target_fqn,
                            target_id=None,
                            kind=loc.ref_type.value,
                            edge_kind=loc.edge_kind,
                            scope_id=loc.scope_id,
                            module_specifier=loc.module_specifier,
                            module_specifier_raw=loc.module_specifier_raw,
                            relative_level=loc.relative_level,
                            imported_name=loc.imported_name,
                            local_name=loc.local_name,
                            is_type_only=loc.is_type_only,
                            is_relative=loc.is_relative,
                            lineno=loc.lineno,
                            col_offset=loc.col_offset,
                            end_lineno=loc.end_lineno,
                            end_col_offset=loc.end_col_offset,
                        )
                    )
            # The root scope is created before the module node is positioned;
            # fill its range from the source text so it is usable by consumers.
            source_lines = content.splitlines()
            last_line = source_lines[-1] if source_lines else ""
            for scope in visitor.scopes:
                if scope.kind == "module" and not scope.end_lineno:
                    scope.lineno = 1
                    scope.col_offset = 0
                    scope.end_lineno = max(1, len(source_lines))
                    scope.end_col_offset = len(last_line)
            return (
                refs,
                visitor.scopes,
                visitor.bindings,
                visitor.module_type_only_names(),
            )
        except Exception:
            # Syntax errors are reported by the parser; references degrade to empty.
            return [], [], [], set()
