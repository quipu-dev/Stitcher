from dataclasses import dataclass, field
from enum import Enum
from typing import List, Optional


@dataclass
class SourceLocation:
    lineno: int
    col_offset: int
    end_lineno: int
    end_col_offset: int


class ArgumentKind(str, Enum):
    """Corresponds to inspect._ParameterKind."""

    POSITIONAL_ONLY = "POSITIONAL_ONLY"
    POSITIONAL_OR_KEYWORD = "POSITIONAL_OR_KEYWORD"
    VAR_POSITIONAL = "VAR_POSITIONAL"  # *args
    KEYWORD_ONLY = "KEYWORD_ONLY"
    VAR_KEYWORD = "VAR_KEYWORD"  # **kwargs


@dataclass
class Argument:
    """Represents a function or method argument."""

    name: str
    kind: ArgumentKind
    annotation: Optional[str] = None
    default: Optional[str] = None  # The string representation of the default value


@dataclass
class Attribute:
    """Represents a module-level or class-level variable."""

    name: str
    annotation: Optional[str] = None
    value: Optional[str] = None
    location: Optional[SourceLocation] = None
    alias_target: Optional[str] = None  # The logical FQN this alias points to


@dataclass
class FunctionDef:
    """Represents a function or method definition."""

    name: str
    args: List[Argument] = field(default_factory=list)
    return_annotation: Optional[str] = None
    decorators: List[str] = field(default_factory=list)
    is_async: bool = False
    is_static: bool = False  # @staticmethod
    is_class: bool = False  # @classmethod
    is_property: bool = False  # @property
    overload_locations: List[SourceLocation] = field(default_factory=list)
    location: Optional[SourceLocation] = None


@dataclass
class ClassDef:
    """Represents a class definition."""

    name: str
    bases: List[str] = field(default_factory=list)
    decorators: List[str] = field(default_factory=list)
    attributes: List[Attribute] = field(default_factory=list)
    methods: List[FunctionDef] = field(default_factory=list)
    location: Optional[SourceLocation] = None


@dataclass
class ModuleDef:
    """Represents a parsed Python module (a single .py file)."""

    file_path: str  # Relative path from project root
    attributes: List[Attribute] = field(default_factory=list)
    functions: List[FunctionDef] = field(default_factory=list)
    classes: List[ClassDef] = field(default_factory=list)
    imports: List[str] = field(default_factory=list)
    dunder_all: Optional[str] = None
