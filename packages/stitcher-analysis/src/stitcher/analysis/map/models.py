"""Models and validation helpers for the ``stitcher.map.v1`` contract.

The schema is a stable envelope.  Payload fields belong to a language
``profile`` and are not maintained as a cross-language union.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional
from zoneinfo import ZoneInfo

MAP_SCHEMA = "stitcher.map.v1"
MAP_FORMAT_VERSION = 1

PYTHON_PROFILE = "stitcher.map.python.v2"
TYPESCRIPT_PROFILE = "stitcher.map.typescript.v2"

EXPORT_NAMES = ("files", "symbols", "references", "scopes", "edges")

#: Paths in a map are always workspace-relative POSIX paths.
_DRIVE_RE = re.compile(r"^[A-Za-z]:[\\/]")


class MapError(ValueError):
    """Raised when a map cannot be produced or an input path is unsafe."""


def safe_relative_path(value: str, label: str = "path") -> str:
    """Validate and normalize a workspace-relative POSIX path.

    Absolute paths, Windows drive paths, URI-style paths and ``..`` segments
    are rejected: a map must never leak the host layout.
    """
    if not value:
        raise MapError(f"{label} must not be empty")
    if _DRIVE_RE.match(value) or value.startswith(("/", "\\", "file://")):
        raise MapError(f"{label} must be workspace-relative: {value!r}")
    if "\\" in value:
        raise MapError(f"{label} must use POSIX separators: {value!r}")
    path = Path(value)
    if path.is_absolute():
        raise MapError(f"{label} must be workspace-relative: {value!r}")
    if ".." in path.parts:
        raise MapError(f"{label} must not escape the workspace: {value!r}")
    normalized = path.as_posix()
    if normalized in {"", "."}:
        raise MapError(f"{label} must name a file: {value!r}")
    return normalized


def make_range(
    start_line: int, start_col: int, end_line: int, end_col: int
) -> Dict[str, List[int]]:
    """Build the canonical range object: 1-based lines, 0-based columns."""
    return {
        "start": [int(start_line), int(start_col)],
        "end": [int(end_line), int(end_col)],
    }


def now_iso() -> str:
    return datetime.now(ZoneInfo("Asia/Shanghai")).isoformat(timespec="seconds")


@dataclass
class MapManifest:
    profile: str
    language: str
    workspace: str
    git_commit: Optional[str]
    git_dirty: Optional[bool]
    generated_at: str
    tool_version: str
    capabilities: List[str]
    unsupported: List[str]
    counts: Dict[str, int]
    exports: Dict[str, str]
    exports_meta: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    index: Optional[str] = "index.sqlite"
    profile_options: Dict[str, Any] = field(default_factory=dict)
    schema: str = MAP_SCHEMA

    def to_dict(self) -> Dict[str, Any]:
        return {
            "schema": self.schema,
            "profile": self.profile,
            "language": self.language,
            "workspace": self.workspace,
            "git": {"commit": self.git_commit, "dirty": self.git_dirty},
            "generated_at": self.generated_at,
            "tool_version": self.tool_version,
            "capabilities": list(self.capabilities),
            "unsupported": list(self.unsupported),
            "counts": dict(self.counts),
            "index": self.index,
            "exports": dict(self.exports),
            "exports_meta": dict(self.exports_meta),
            "profile_options": dict(self.profile_options),
        }

    def dumps(self) -> str:
        return json.dumps(
            self.to_dict(), ensure_ascii=False, indent=2, sort_keys=True
        ) + "\n"
