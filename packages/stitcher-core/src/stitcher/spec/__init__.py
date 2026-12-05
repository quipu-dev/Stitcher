# This must be the very first line to allow this package to coexist with other
# namespace packages in editable installs.
__path__ = __import__("pkgutil").extend_path(__path__, __name__)

from .docstring import DocstringIR, DocstringSection, DocstringItem, SectionKind
from .models import (
    Argument,
    ArgumentKind,
    Attribute,
    ClassDef,
    FunctionDef,
    ModuleDef,
    SourceLocation,
    ResolutionAction,
    FunctionExecutionPlan,
)
from .refactor import RefactorUsage, RefactoringStrategyProtocol
from .fingerprint import Fingerprint, InvalidFingerprintKeyError
from .protocols import (
    LanguageParserProtocol,
    LanguageTransformerProtocol,
    FingerprintStrategyProtocol,
    StubGeneratorProtocol,
    DocstringParserProtocol,
    DocstringRendererProtocol,
    DocstringSerializerProtocol,
    DifferProtocol,
    DocstringMergerProtocol,
    LockManagerProtocol,
    URIGeneratorProtocol,
)
from .storage import IndexStoreProtocol
from .usage import ReferenceType, UsageLocation
from .managers import DocumentManagerProtocol

__all__ = [
    "DocstringIR",
    "DocstringSection",
    "DocstringItem",
    "SectionKind",
    "LanguageParserProtocol",
    "LanguageTransformerProtocol",
    "FingerprintStrategyProtocol",
    "StubGeneratorProtocol",
    "DocstringParserProtocol",
    "DocstringRendererProtocol",
    "DocstringSerializerProtocol",
    "URIGeneratorProtocol",
    "LockManagerProtocol",
    "DocumentManagerProtocol",
    "DifferProtocol",
    "DocstringMergerProtocol",
    "IndexStoreProtocol",
    "ReferenceType",
    "UsageLocation",
    "Fingerprint",
    "InvalidFingerprintKeyError",
    "Argument",
    "ArgumentKind",
    "Attribute",
    "ClassDef",
    "FunctionDef",
    "ModuleDef",
    "SourceLocation",
    # Reconciliation Models
    "ResolutionAction",
    "FunctionExecutionPlan",
    # Refactor
    "RefactorUsage",
    "RefactoringStrategyProtocol",
]
