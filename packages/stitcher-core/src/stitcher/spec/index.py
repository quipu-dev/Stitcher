from dataclasses import dataclass, field
from typing import List, Optional


@dataclass
class FileRecord:
    id: int
    path: str
    content_hash: str
    last_mtime: float
    last_size: int
    indexing_status: int


@dataclass
class SymbolRecord:
    id: str
    name: str
    kind: str
    lineno: int
    col_offset: int
    end_lineno: int
    end_col_offset: int
    file_id: Optional[int] = None
    logical_path: Optional[str] = None
    canonical_fqn: Optional[str] = None
    alias_target_fqn: Optional[str] = None
    alias_target_id: Optional[str] = None
    scope_id: Optional[str] = None
    exported: bool = False
    is_type_only: bool = False
    is_property: bool = False
    declarations: Optional[List[dict]] = None


@dataclass
class ReferenceRecord:
    kind: str
    lineno: int
    col_offset: int
    end_lineno: int
    end_col_offset: int
    target_fqn: Optional[str] = None
    target_id: Optional[str] = None
    source_file_id: Optional[int] = None
    id: Optional[int] = None
    scope_id: Optional[str] = None
    edge_kind: Optional[str] = None
    module_specifier: Optional[str] = None
    imported_name: Optional[str] = None
    local_name: Optional[str] = None
    is_type_only: bool = False
    is_relative: bool = False
    resolution: Optional[str] = None
    module_specifier_raw: Optional[str] = None
    relative_level: int = 0


@dataclass
class ScopeRecord:
    """A lexical scope discovered while parsing a file."""

    id: str
    file_id: int
    kind: str
    parent_id: Optional[str] = None
    name: Optional[str] = None
    logical_path: Optional[str] = None
    lineno: int = 0
    col_offset: int = 0
    end_lineno: int = 0
    end_col_offset: int = 0


@dataclass
class ScopeBindingRecord:
    """A name bound in a scope, used to distinguish shadowed locals."""

    scope_id: str
    name: str
    kind: str
    target_fqn: Optional[str] = None
    target_id: Optional[str] = None
    module_specifier: Optional[str] = None
    imported_name: Optional[str] = None
    is_type_only: bool = False
    lineno: int = 0
    col_offset: int = 0
    id: Optional[int] = None


@dataclass
class ParseResult:
    symbols: List[SymbolRecord] = field(default_factory=list)
    references: List[ReferenceRecord] = field(default_factory=list)
    scopes: List[ScopeRecord] = field(default_factory=list)
    bindings: List[ScopeBindingRecord] = field(default_factory=list)


@dataclass
class DependencyEdge:
    source_path: str
    target_fqn: str
    kind: str
    lineno: int
