from typing import Protocol
from pathlib import Path
from stitcher.spec.index import ParseResult


class LanguageAdapter(Protocol):
    """Protocol for language-specific parsers."""

    def parse(self, file_path: Path, content: str) -> ParseResult:
        """
        Parse file content into symbols, references, scopes and bindings.

        Args:
            file_path: Absolute path to the file (for error reporting).
            content: The text content of the file.

        Returns:
            A :class:`ParseResult` carrying every fact the map needs.
        """
        ...
