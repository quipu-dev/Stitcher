from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Tuple


class ReferenceType(Enum):
    """Enumeration of different types of symbol references (direct name usage or import path)."""
    SYMBOL = "symbol"
    IMPORT_PATH = "import_path"
    SIDECAR_ID = "json_suri"  # Reference in Signature (.json) via SURI
    SIDECAR_DOC_ID = "yaml_suri"  # Reference in Doc (.yaml) via SURI (computed)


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

    @property
    def range_tuple(self) -> Tuple[int, int]:
        """Returns a tuple of (line, column) for the start of the usage."""
        return (self.lineno, self.col_offset)
