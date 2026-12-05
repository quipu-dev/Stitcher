from typing import Dict, Protocol, Any
from pathlib import Path


class DocumentAdapter(Protocol):
    """Protocol defining the contract for document persistence adapters."""
    def load(self, path: Path) -> Dict[str, Any]:
        """Loads documentation from a given path."""
        ...

    def save(self, path: Path, data: Dict[str, Any]) -> None:
        """Saves documentation data to a given path."""
        ...

    def dump(self, data: Dict[str, Any]) -> str: ...
