from typing import Protocol

from .models import ModuleDef


class LanguageParserProtocol(Protocol):
    """Defines the contract for parsing source code into Stitcher's IR (ModuleDef)."""

    def parse(self, source_code: str, file_path: str = "") -> ModuleDef:
        """Parse the given source code string into a ModuleDef."""
        ...


class URIGeneratorProtocol(Protocol):
    """Protocol for generating Stitcher Uniform Resource Identifiers (SURIs)."""

    @property
    def scheme(self) -> str: ...

    def generate_file_uri(self, workspace_rel_path: str) -> str: ...

    def generate_symbol_uri(self, workspace_rel_path: str, fragment: str) -> str: ...
