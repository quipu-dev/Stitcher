from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Optional, Tuple


class ReferenceType(Enum):
    """Enumeration of different types of symbol references."""

    SYMBOL = "symbol"
    IMPORT_PATH = "import_path"


class EdgeKind(str, Enum):
    """Kinds of edges exposed by the semantic map."""

    REFERENCES = "references"
    IMPORTS = "imports"
    CALLS = "calls"
    INHERITS = "inherits"
    TYPE_REF = "type_ref"


@dataclass
class UsageLocation:
    """Represents a precise location of a symbol usage within a source file."""

    file_path: Path
    lineno: int
    col_offset: int
    end_lineno: int
    end_col_offset: int
    ref_type: ReferenceType
    target_node_fqn: str
    module_specifier: Optional[str] = None
    imported_name: Optional[str] = None
    local_name: Optional[str] = None
    is_type_only: bool = False
    is_relative: bool = False
    module_specifier_raw: Optional[str] = None
    relative_level: int = 0
    edge_kind: Optional[str] = None
    scope_id: Optional[str] = None

    @property
    def range_tuple(self) -> Tuple[int, int]:
        return (self.lineno, self.col_offset)
