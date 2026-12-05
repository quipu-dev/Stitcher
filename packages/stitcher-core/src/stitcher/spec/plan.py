"""Frozen representation of a refactoring plan.

An :class:`EditPlan` is the contract between Stitcher (which resolves
references) and a generated, dependency-free script (which performs the
mechanical edits).  The model is deliberately small and JSON-native so that
plans can be reviewed, diffed, and regenerated without importing Stitcher.

Paths are always workspace-relative POSIX paths.  Content hashes use the
``sha256:<hex>`` form and cover the exact bytes of the file at plan time.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

PLAN_SCHEMA_VERSION = 1
TOOL_VERSION = "0.3.0"
HASH_PREFIX = "sha256:"


class PlanError(ValueError):
    """Raised when a plan is malformed, stale, or internally inconsistent."""


def content_hash(data: bytes) -> str:
    """Return the canonical hash string for raw file content."""
    return f"{HASH_PREFIX}{hashlib.sha256(data).hexdigest()}"


def hash_text(text: str) -> str:
    """Return the canonical hash string for text content."""
    return content_hash(text.encode("utf-8"))


def hash_file(path: Path) -> str:
    """Return the canonical hash string for an existing file."""
    return content_hash(path.read_bytes())


def _as_pair(value: Sequence[int], label: str) -> Tuple[int, int]:
    if len(value) != 2:
        raise PlanError(f"{label} must be a [line, column] pair, got {value!r}")
    return (int(value[0]), int(value[1]))


def _relative_path(value: str, label: str) -> str:
    path = Path(value)
    if path.is_absolute():
        raise PlanError(f"{label} must be workspace-relative: {value!r}")
    if ".." in path.parts:
        raise PlanError(f"{label} must not escape the workspace: {value!r}")
    return path.as_posix()


@dataclass(frozen=True)
class PlanOperation:
    """A user-level refactoring request."""

    op: str
    src: Optional[str] = None
    dst: Optional[str] = None
    old: Optional[str] = None
    new: Optional[str] = None

    @classmethod
    def move_file(cls, src: str, dst: str) -> "PlanOperation":
        return cls(op="move_file", src=src, dst=dst)

    @classmethod
    def rename_symbol(cls, old: str, new: str) -> "PlanOperation":
        return cls(op="rename_symbol", old=old, new=new)

    def validate(self) -> None:
        if self.op == "move_file":
            if not self.src or not self.dst:
                raise PlanError("move_file requires src and dst")
            _relative_path(self.src, "src")
            _relative_path(self.dst, "dst")
            if self.src == self.dst:
                raise PlanError(
                    f"move_file source and destination are identical: {self.src}"
                )
        elif self.op == "rename_symbol":
            if not self.old or not self.new:
                raise PlanError("rename_symbol requires old and new")
            if self.old == self.new:
                raise PlanError(f"rename_symbol old and new are identical: {self.old}")
        else:
            raise PlanError(f"unknown operation: {self.op!r}")

    def to_dict(self) -> Dict[str, Any]:
        if self.op == "move_file":
            return {"op": self.op, "src": self.src, "dst": self.dst}
        return {"op": self.op, "old": self.old, "new": self.new}

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "PlanOperation":
        operation = cls(
            op=str(data.get("op", "")),
            src=data.get("src"),
            dst=data.get("dst"),
            old=data.get("old"),
            new=data.get("new"),
        )
        operation.validate()
        return operation


@dataclass(frozen=True)
class PlanSite:
    """One resolved edit location inside a source file.

    ``start`` / ``end`` are libcst positions: 1-based line, 0-based column,
    with ``end`` exclusive.  ``old_text`` is the exact source slice covered by
    the range and lets the generated script prove that it still points at the
    reviewed token.
    """

    file: str
    start: Tuple[int, int]
    end: Tuple[int, int]
    kind: str
    old: str
    new: str
    old_text: str
    content_hash: str

    def to_dict(self) -> Dict[str, Any]:
        return {
            "file": self.file,
            "start": [self.start[0], self.start[1]],
            "end": [self.end[0], self.end[1]],
            "kind": self.kind,
            "old": self.old,
            "new": self.new,
            "old_text": self.old_text,
            "content_hash": self.content_hash,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "PlanSite":
        return cls(
            file=_relative_path(str(data["file"]), "site.file"),
            start=_as_pair(data["start"], "site.start"),
            end=_as_pair(data["end"], "site.end"),
            kind=str(data.get("kind", "reference")),
            old=str(data.get("old", "")),
            new=str(data.get("new", "")),
            old_text=str(data.get("old_text", "")),
            content_hash=str(data["content_hash"]),
        )


@dataclass(frozen=True)
class PlanFile:
    """A file that must still match its reviewed content hash."""

    path: str
    content_hash: str

    def to_dict(self) -> Dict[str, str]:
        return {"path": self.path, "content_hash": self.content_hash}

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "PlanFile":
        return cls(
            path=_relative_path(str(data["path"]), "file.path"),
            content_hash=str(data["content_hash"]),
        )


@dataclass(frozen=True)
class PlanMove:
    """A physical file move, applied after source edits."""

    src: str
    dst: str
    content_hash: str

    def to_dict(self) -> Dict[str, str]:
        return {
            "src": self.src,
            "dst": self.dst,
            "content_hash": self.content_hash,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "PlanMove":
        return cls(
            src=_relative_path(str(data["src"]), "move.src"),
            dst=_relative_path(str(data["dst"]), "move.dst"),
            content_hash=str(data["content_hash"]),
        )


@dataclass(frozen=True)
class PlanScaffold:
    """A file that must be created (for example a package ``__init__``)."""

    path: str
    content: str = ""

    def to_dict(self) -> Dict[str, str]:
        return {"path": self.path, "content": self.content}

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "PlanScaffold":
        return cls(
            path=_relative_path(str(data["path"]), "scaffold.path"),
            content=str(data.get("content", "")),
        )


@dataclass
class EditPlan:
    """The frozen, reviewable result of resolving refactoring operations."""

    version: int = PLAN_SCHEMA_VERSION
    tool_version: str = TOOL_VERSION
    generated_at: str = ""
    workspace: str = "."
    git_commit: Optional[str] = None
    git_dirty: Optional[bool] = None
    operations: List[PlanOperation] = field(default_factory=list)
    renames: Dict[str, str] = field(default_factory=dict)
    files: List[PlanFile] = field(default_factory=list)
    moves: List[PlanMove] = field(default_factory=list)
    scaffolds: List[PlanScaffold] = field(default_factory=list)
    sites: List[PlanSite] = field(default_factory=list)

    def validate(self) -> None:
        if self.version != PLAN_SCHEMA_VERSION:
            raise PlanError(
                f"unsupported plan version {self.version}; "
                f"expected {PLAN_SCHEMA_VERSION}"
            )
        if not self.operations:
            raise PlanError("plan contains no operations")
        for operation in self.operations:
            operation.validate()
        seen: Dict[str, str] = {}
        for old, new in self.renames.items():
            if old in seen and seen[old] != new:
                raise PlanError(f"conflicting renames for {old}")
            seen[old] = new
        destinations = [move.dst for move in self.moves]
        if len(destinations) != len(set(destinations)):
            raise PlanError("duplicate move destinations")

    def to_dict(self) -> Dict[str, Any]:
        return {
            "version": self.version,
            "tool_version": self.tool_version,
            "generated_at": self.generated_at,
            "workspace": self.workspace,
            "git": {
                "commit": self.git_commit,
                "dirty": self.git_dirty,
            },
            "operations": [operation.to_dict() for operation in self.operations],
            "renames": dict(sorted(self.renames.items())),
            "files": [item.to_dict() for item in self.files],
            "moves": [item.to_dict() for item in self.moves],
            "scaffolds": [item.to_dict() for item in self.scaffolds],
            "sites": [item.to_dict() for item in self.sites],
        }

    def to_json(self, indent: int = 2) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False, indent=indent) + "\n"

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "EditPlan":
        if not isinstance(data, dict):
            raise PlanError("plan must be a JSON object")
        plan = cls(
            version=int(data.get("version", 0)),
            tool_version=str(data.get("tool_version", "")),
            generated_at=str(data.get("generated_at", "")),
            workspace=str(data.get("workspace", ".")),
            git_commit=(data.get("git") or {}).get("commit"),
            git_dirty=(data.get("git") or {}).get("dirty"),
            operations=[
                PlanOperation.from_dict(item) for item in data.get("operations", [])
            ],
            renames={
                str(old): str(new) for old, new in (data.get("renames") or {}).items()
            },
            files=[PlanFile.from_dict(item) for item in data.get("files", [])],
            moves=[PlanMove.from_dict(item) for item in data.get("moves", [])],
            scaffolds=[
                PlanScaffold.from_dict(item) for item in data.get("scaffolds", [])
            ],
            sites=[PlanSite.from_dict(item) for item in data.get("sites", [])],
        )
        plan.validate()
        return plan

    @classmethod
    def from_json(cls, text: str) -> "EditPlan":
        try:
            data = json.loads(text)
        except json.JSONDecodeError as exc:
            raise PlanError(f"plan is not valid JSON: {exc}") from exc
        return cls.from_dict(data)

    @classmethod
    def load(cls, path: Path) -> "EditPlan":
        try:
            return cls.from_json(path.read_text(encoding="utf-8"))
        except OSError as exc:
            raise PlanError(f"cannot read plan {path}: {exc}") from exc
