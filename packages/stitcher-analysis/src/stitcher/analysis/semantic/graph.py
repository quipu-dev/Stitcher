from pathlib import Path
from typing import List, Dict, Optional
import logging
import griffe

from stitcher.workspace import Workspace
from stitcher.spec import IndexStoreProtocol
from stitcher.lang.python.analysis.models import UsageLocation, ReferenceType
from .models import SymbolNode

log = logging.getLogger(__name__)


class SemanticGraph:
    """
    A project-wide graph representing the relationships between Python symbols.
    Leverages Griffe for structure and UsageScanVisitor for cross-references.
    """
    def __init__(self, workspace: Workspace, index_store: IndexStoreProtocol):
        self.workspace = workspace
        self.root_path = workspace.root_path
        self.index_store = index_store
        self.search_paths = self.workspace.get_search_paths()
        self._griffe_loader = griffe.GriffeLoader(search_paths=self.search_paths)
        self._modules: Dict[str, griffe.Module] = {}

    def load(self, package_name: str, submodules: bool = True) -> None:
        module = self._griffe_loader.load(package_name, submodules=submodules)
        # Ensure we are dealing with a Module, not an Alias
        if isinstance(module, griffe.Module):
            self._modules[package_name] = module
            self._griffe_loader.resolve_aliases()

    def load_from_workspace(self) -> None:
        """Discovers and loads all packages and peripheral files defined in the workspace."""
        # 1. Load all main packages
        for pkg_name in self.workspace.import_to_source_dirs.keys():
            try:
                module = self._griffe_loader.load(pkg_name, submodules=True)
                if isinstance(module, griffe.Module):
                    self._modules[pkg_name] = module
            except Exception as e:
                log.error(f"Failed to load package '{pkg_name}': {e}")
                # We continue loading other packages even if one fails
                continue

        # 2. Load all peripheral files/directories
        for p_dir in self.workspace.peripheral_source_dirs:
            if p_dir.is_dir():
                for py_file in p_dir.rglob("*.py"):
                    try:
                        self._griffe_loader.load(py_file)
                    except Exception as e:
                        log.warning(f"Failed to load peripheral file {py_file}: {e}")
            elif p_dir.is_file() and p_dir.suffix == ".py":
                try:
                    self._griffe_loader.load(p_dir)
                except Exception as e:
                    log.warning(f"Failed to load peripheral file {p_dir}: {e}")

        # 3. Resolve all aliases now that everything is loaded
        self._griffe_loader.resolve_aliases()

    def find_usages(self, target_fqn: str) -> List[UsageLocation]:
        """
        Query the Index DB for ALL occurrences of an FQN, including its
        definition and all references. Maps DB records to UsageLocation objects.
        """
        usages = []

        # 0. Resolve Symbol ID (SURI) from FQN if possible
        target_id = None
        symbol_res = self.index_store.find_symbol_by_fqn(target_fqn)
        if symbol_res:
            symbol_record, _ = symbol_res
            target_id = symbol_record.id

        # 1. Find all references (usages) by FQN or ID
        db_refs = self.index_store.find_references(target_fqn, target_id=target_id)
        for ref, file_path_str in db_refs:
            abs_path = self.root_path / file_path_str
            try:
                ref_type = ReferenceType(ref.kind)
            except ValueError:
                # If kind is unknown to ReferenceType, fallback based on context or keep generic
                # For now, fallback to SYMBOL if not recognized, but ideally we should match kinds.
                # Sidecar kinds (json_suri, yaml_fqn) are added to ReferenceType enum.
                ref_type = ReferenceType.SYMBOL

            usages.append(
                UsageLocation(
                    file_path=abs_path,
                    lineno=ref.lineno,
                    col_offset=ref.col_offset,
                    end_lineno=ref.end_lineno,
                    end_col_offset=ref.end_col_offset,
                    ref_type=ref_type,
                    target_node_fqn=ref.target_fqn
                    or target_fqn,  # Fallback if target_fqn is NULL (SURI refs)
                )
            )

        # 2. Find the definition itself and treat it as a usage site
        definition_result = self.index_store.find_symbol_by_fqn(target_fqn)
        if definition_result:
            symbol, file_path_str = definition_result
            abs_path = self.root_path / file_path_str
            usages.append(
                UsageLocation(
                    file_path=abs_path,
                    lineno=symbol.lineno,
                    col_offset=symbol.col_offset,
                    end_lineno=symbol.end_lineno,
                    end_col_offset=symbol.end_col_offset,
                    ref_type=ReferenceType.SYMBOL,  # A definition is a symbol site
                    target_node_fqn=symbol.canonical_fqn or target_fqn,
                )
            )

        return usages

    def get_module(self, package_name: str) -> Optional[griffe.Module]:
        if package_name in self._modules:
            return self._modules[package_name]

        # Try to navigate down the tree
        parts = package_name.split(".")
        current = self._modules.get(parts[0])
        if not current:
            return None

        for part in parts[1:]:
            if part in current.members:
                current = current.members[part]
            else:
                return None

        return current if isinstance(current, griffe.Module) else None

    def find_symbol(self, fqn: str) -> Optional[SymbolNode]:
        for pkg_name in self._modules.keys():
            for member in self.iter_members(pkg_name):
                if member.fqn == fqn:
                    return member
        return None

    def iter_members(self, package_name: str) -> List[SymbolNode]:
        module = self.get_module(package_name)
        if not module:
            return []
        nodes = []

        def _collect(obj: griffe.Object):
            filepath = obj.filepath
            path: Path
            if isinstance(filepath, list):
                # For namespace packages, take the first path or an empty one.
                path = filepath[0] if filepath else Path("")
            else:
                path = filepath or Path("")

            kind = "unknown"
            if obj.is_module:
                kind = "module"
            elif obj.is_class:
                kind = "class"
            elif obj.is_function:
                kind = "function"
            elif obj.is_attribute:
                kind = "attribute"
            nodes.append(SymbolNode(fqn=obj.path, kind=kind, path=path))
            if hasattr(obj, "members"):
                for member in obj.members.values():
                    # Use isinstance for safe type checking
                    if not isinstance(member, griffe.Alias):
                        _collect(member)

        _collect(module)
        return nodes
