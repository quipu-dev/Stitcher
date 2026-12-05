from typing import Protocol, List, Optional, Tuple

from .index import (
    FileRecord,
    SymbolRecord,
    ReferenceRecord,
    ScopeRecord,
    ScopeBindingRecord,
    DependencyEdge,
)


class IndexStoreProtocol(Protocol):
    """
    Defines the contract for querying the semantic index.
    Application-layer services depend on this protocol, not a concrete
    database implementation.
    """

    # --- Read Operations ---
    def get_symbols_by_file_path(self, file_path: str) -> List[SymbolRecord]:
        """Retrieve all symbols defined in a specific file."""
        ...

    def find_symbol_by_fqn(
        self, target_fqn: str
    ) -> Optional[Tuple[SymbolRecord, str]]:
        """
        Find a single symbol by its fully qualified name and return the symbol
        and its containing file path.
        """
        ...

    def find_references(
        self, target_fqn: str, target_id: Optional[str] = None
    ) -> List[Tuple[ReferenceRecord, str]]:
        """
        Find all references pointing to a given fully qualified name and return
        each reference and its containing file path.
        """
        ...

    def get_all_files(self) -> List[FileRecord]: ...

    def get_all_dependency_edges(self) -> List[DependencyEdge]: ...

    # --- Write/Sync Operations ---
    def sync_file(
        self, path: str, content_hash: str, mtime: float, size: int
    ) -> Tuple[int, bool]: ...

    def update_analysis(
        self,
        file_id: int,
        symbols: List[SymbolRecord],
        references: List[ReferenceRecord],
        scopes: Optional[List[ScopeRecord]] = None,
        bindings: Optional[List[ScopeBindingRecord]] = None,
    ) -> None: ...

    def delete_file(self, file_id: int) -> None: ...

    def resolve_missing_links(self) -> None: ...

