from typing import Protocol, Dict, Union, Optional, List, Any
from pathlib import Path
from .models import ModuleDef, FunctionDef, ClassDef
from .fingerprint import Fingerprint
from .docstring import DocstringIR


class LanguageParserProtocol(Protocol):
    """Defines the contract for parsing source code into Stitcher's IR (ModuleDef)."""
    def parse(self, source_code: str, file_path: str = "") -> ModuleDef:
        """
        Parse the given source code string into a ModuleDef intermediate representation.

        Args:
            source_code: The raw source code of the file.
            file_path: Optional relative path for error reporting and metadata.
        """
        ...


class LanguageTransformerProtocol(Protocol):
    """Defines the contract for performing lossless code transformations (Strip/Inject)."""
    def strip(self, source_code: str, whitelist: Optional[List[str]] = None) -> str:
        """Remove all docstrings from the source code while preserving layout/comments."""
        ...

    def inject(self, source_code: str, docs: Dict[str, str]) -> str:
        """
        Inject docstrings into the source code based on a mapping of FQNs to doc content.

        Args:
            source_code: The original source code.
            docs: A dictionary mapping Fully Qualified Names (e.g. "MyClass.method")
                  to the desired docstring content.
        """
        ...


class FingerprintStrategyProtocol(Protocol):
    """
    Defines the strategy for computing composite fingerprints for code entities.

    This protocol encourages a 'Composition over Inheritance' approach.
    Implementations should act as coordinators that delegate to multiple
    specific hashers (e.g., StructureHasher, ASTHasher) and merge their results.
    """
    def compute(self, entity: Union[FunctionDef, ClassDef]) -> Fingerprint:
        """
        Compute a composite Fingerprint containing various stability hashes and
        representations for the given entity.

        The returned Fingerprint object acts as a container for all calculated
        metrics (e.g., 'current_code_structure_hash', 'current_code_ast_hash').
        """
        ...


class DifferProtocol(Protocol):
    def generate_text_diff(
        self, a: str, b: str, label_a: str = "old", label_b: str = "new"
    ) -> str: ...


class DocstringMergerProtocol(Protocol):
    def merge(
        self, base: Optional[DocstringIR], incoming: DocstringIR
    ) -> DocstringIR: ...


class StubGeneratorProtocol(Protocol):
    """Defines the contract for generating type stub files from Stitcher's IR."""
    def generate(self, module: ModuleDef) -> str:
        """Generate the content of a type stub file (e.g. .pyi) from the ModuleDef IR."""
        ...


class DocstringParserProtocol(Protocol):
    def parse(self, docstring_text: str) -> DocstringIR: ...


class DocstringRendererProtocol(Protocol):
    def render(
        self,
        docstring_ir: DocstringIR,
        context: Optional[Union[FunctionDef, ClassDef, ModuleDef]] = None,
    ) -> str: ...


class DocstringSerializerProtocol(Protocol):
    """
    负责 DocstringIR 的序列化与反序列化。
    区分“数据传输(DTO)”与“人类视图(View)”两种场景。
    """
    # --- 数据传输层 (Data Transfer Layer) ---
    # 用于：Database Storage, Hashing, Inter-process Communication
    # 约束：必须返回 JSON-safe 的原生类型 (dict, list, str, int, bool)。严禁自定义对象。
    def to_transfer_data(self, ir: DocstringIR) -> Dict[str, Any]: ...

    def from_transfer_data(self, data: Dict[str, Any]) -> DocstringIR: ...

    # --- 视图层 (View Layer) ---
    # 用于：YAML File Generation, CLI Output
    # 约束：可以返回 ruamel.yaml 的富文本对象 (CommentedMap, LiteralScalarString) 以控制格式。
    def to_view_data(self, ir: DocstringIR) -> Any: ...

    def from_view_data(self, data: Any) -> DocstringIR: ...


class URIGeneratorProtocol(Protocol):
    """
    Protocol for generating Stitcher Uniform Resource Identifiers (SURIs).
    SURIs must be anchored to the workspace root to ensure global uniqueness.
    """
    @property
    def scheme(self) -> str: ...

    def generate_file_uri(self, workspace_rel_path: str) -> str: ...

    def generate_symbol_uri(self, workspace_rel_path: str, fragment: str) -> str: ...


class LockManagerProtocol(Protocol):
    """
    Protocol for managing the stitcher.lock file, which serves as the distributed
    persistence layer for fingerprints.
    """
    def load(self, package_root: Path) -> Dict[str, Fingerprint]: ...

    def save(self, package_root: Path, data: Dict[str, Fingerprint]) -> None: ...

    def serialize(self, data: Dict[str, Fingerprint]) -> str: ...
