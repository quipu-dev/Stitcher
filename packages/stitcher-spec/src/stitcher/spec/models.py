from dataclasses import dataclass, field
from enum import Enum
from typing import List, Optional, Set

from .docstring import DocstringIR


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
    value: Optional[str] = (
        None  # The string representation of the value (for constants)
    )
    docstring: Optional[str] = None
    location: Optional[SourceLocation] = None
    alias_target: Optional[str] = None  # The logical FQN this alias points to


@dataclass
class FunctionDef:
    """Represents a function or method definition."""
    name: str
    args: List[Argument] = field(default_factory=list)
    return_annotation: Optional[str] = None
    decorators: List[str] = field(default_factory=list)
    docstring: Optional[str] = None
    docstring_ir: Optional[DocstringIR] = None
    is_async: bool = False
    is_static: bool = False  # @staticmethod
    is_class: bool = False  # @classmethod
    location: Optional[SourceLocation] = None


@dataclass
class ClassDef:
    """Represents a class definition."""
    name: str
    bases: List[str] = field(default_factory=list)
    decorators: List[str] = field(default_factory=list)
    docstring: Optional[str] = None
    docstring_ir: Optional[DocstringIR] = None
    attributes: List[Attribute] = field(default_factory=list)
    methods: List[FunctionDef] = field(default_factory=list)
    location: Optional[SourceLocation] = None
    # Nested classes can be supported later if needed, but usually .pyi flattens or keeps them nested.
    # For MVP, let's keep it simple.


@dataclass
class ModuleDef:
    """Represents a parsed Python module (a single .py file)."""
    file_path: str  # Relative path from project root
    docstring: Optional[str] = None
    docstring_ir: Optional[DocstringIR] = None
    attributes: List[Attribute] = field(default_factory=list)
    functions: List[FunctionDef] = field(default_factory=list)
    classes: List[ClassDef] = field(default_factory=list)
    # Imports are tricky. For .pyi generation, we often need to preserve them
    # or recreate them based on used types.
    # For MVP, we might treat imports as raw lines or simple structures.
    imports: List[str] = field(default_factory=list)
    # The raw string representation of the __all__ assignment value (e.g. '["a", "b"]')
    dunder_all: Optional[str] = None

    def is_documentable(self) -> bool:
        """Checks if the module contains any content that would warrant a doc file."""
        # A module is documentable if it has a docstring, or any public
        # attributes, functions, or classes.
        has_public_attributes = any(
            not attr.name.startswith("_") and attr.alias_target is None
            for attr in self.attributes
        )
        has_public_functions = any(
            not func.name.startswith("_") for func in self.functions
        )
        has_public_classes = any(not cls.name.startswith("_") for cls in self.classes)

        return bool(
            self.docstring
            or has_public_attributes
            or has_public_functions
            or has_public_classes
        )

    def get_all_fqns(self) -> List[str]:
        """返回模块中所有可文档化实体的 FQN 列表。"""
        fqns = []
        if self.docstring:
            # Consistent with how we might handle module doc in the future
            # fqns.append("__doc__")
            pass

        for attr in self.attributes:
            if attr.alias_target is None:
                fqns.append(attr.name)
        for func in self.functions:
            fqns.append(func.name)

        for cls in self.classes:
            fqns.append(cls.name)
            for attr in cls.attributes:
                # Class attributes that are aliases/imports should also be excluded
                # if we want to be consistent, though they are rarer.
                if attr.alias_target is None:
                    fqns.append(f"{cls.name}.{attr.name}")
            for method in cls.methods:
                fqns.append(f"{cls.name}.{method.name}")
        return sorted(fqns)

    def get_public_documentable_fqns(self) -> Set[str]:
        """Returns a set of all public FQNs that should have documentation."""
        keys: Set[str] = set()

        # Module docstring itself
        if self.is_documentable():
            keys.add("__doc__")

        # Public Functions
        for func in self.functions:
            if not func.name.startswith("_"):
                keys.add(func.name)

        # Public Classes and their contents
        for cls in self.classes:
            if not cls.name.startswith("_"):
                keys.add(cls.name)
                # Public attributes in the class
                for attr in cls.attributes:
                    # An attribute that is an alias (import) is not defined here.
                    if not attr.name.startswith("_") and attr.alias_target is None:
                        keys.add(f"{cls.name}.{attr.name}")
                # Public methods
                for method in cls.methods:
                    if not method.name.startswith("_"):
                        keys.add(f"{cls.name}.{method.name}")

        # Module-level public attributes
        for attr in self.attributes:
            # An attribute that is an alias (import) is not defined here.
            if not attr.name.startswith("_") and attr.alias_target is None:
                keys.add(attr.name)

        return keys

    def get_undocumented_public_keys(self) -> List[str]:
        """Returns a list of public keys (FQNs) that do not have a docstring."""
        keys = []

        # Functions
        for func in self.functions:
            if not func.name.startswith("_") and not func.docstring:
                keys.append(func.name)

        # Classes and their contents
        for cls in self.classes:
            if not cls.name.startswith("_"):
                # Class itself
                if not cls.docstring:
                    keys.append(cls.name)
                # Public attributes in the class
                for attr in cls.attributes:
                    if (
                        not attr.name.startswith("_")
                        and not attr.docstring
                        and attr.alias_target is None
                    ):
                        keys.append(f"{cls.name}.{attr.name}")
                # Public methods
                for method in cls.methods:
                    if not method.name.startswith("_") and not method.docstring:
                        keys.append(f"{cls.name}.{method.name}")

        # Module-level public attributes
        for attr in self.attributes:
            if (
                not attr.name.startswith("_")
                and not attr.docstring
                and attr.alias_target is None
            ):
                keys.append(attr.name)

        return sorted(keys)


# --- Interactive Reconciliation Models ---


class ResolutionAction(str, Enum):
    """Enumeration of actions a user can take to resolve a conflict."""
    RELINK = "RELINK"
    RECONCILE = "RECONCILE"
    HYDRATE_OVERWRITE = "HYDRATE_OVERWRITE"  # Equivalent to --force (Code wins)
    HYDRATE_KEEP_EXISTING = (
        "HYDRATE_KEEP_EXISTING"  # Equivalent to --reconcile (YAML wins)
    )
    PURGE_DOC = "PURGE_DOC"
    SKIP = "SKIP"
    ABORT = "ABORT"


@dataclass
class FunctionExecutionPlan:
    """定义对单个 FQN 的最终执行操作。"""
    fqn: str
    strip_source_docstring: bool = False
    update_code_fingerprint: bool = False
    update_doc_fingerprint: bool = False
    hydrate_yaml: bool = False  # 标记是否需要将源码文档写入YAML
