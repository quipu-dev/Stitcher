"""Profile-parameterized map writer shared by language providers.

The writer owns the stable envelope and the on-disk transports (JSONL,
manifest, optional SQLite).  It does not know language payload semantics:
callers hand it rows that already match their profile.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence

from stitcher.spec.version import TOOL_VERSION

from .models import (
    EXPORT_NAMES,
    MAP_SCHEMA,
    MapError,
    MapManifest,
    now_iso,
    safe_relative_path,
)

#: A SQLite projector receives the already-validated rows and writes the file.
SqliteProjector = Callable[[Path, Dict[str, List[Dict[str, Any]]]], None]


def _git_metadata(root: Path) -> tuple[Optional[str], Optional[bool]]:
    try:
        commit = subprocess.run(
            ["git", "-C", str(root), "rev-parse", "--short", "HEAD"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
        status = subprocess.run(
            ["git", "-C", str(root), "status", "--porcelain"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout
        return (commit or None, bool(status.strip()))
    except (OSError, subprocess.CalledProcessError):
        return (None, None)


def _jsonl_line(payload: Dict[str, Any]) -> str:
    return json.dumps(
        payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    )


@dataclass
class MapEnvelope:
    """Stable, language-independent metadata for one map export."""

    profile: str
    language: str
    capabilities: List[str]
    unsupported: List[str]
    tool_version: str = TOOL_VERSION
    generated_at: str = field(default_factory=now_iso)
    profile_options: Dict[str, Any] = field(default_factory=dict)
    schema: str = MAP_SCHEMA
    contract: Dict[str, Any] = field(default_factory=dict)
    workspace_info: Dict[str, Any] = field(default_factory=dict)


class MapWriter:
    def __init__(
        self,
        root: Path,
        envelope: MapEnvelope,
        sqlite_writer: Optional[SqliteProjector] = None,
    ):
        self.root = root.resolve()
        self.envelope = envelope
        self.sqlite_writer = sqlite_writer

    @staticmethod
    def _write_jsonl(path: Path, rows: Iterable[Dict[str, Any]]) -> int:
        count = 0
        with path.open("w", encoding="utf-8", newline="\n") as handle:
            for row in rows:
                handle.write(_jsonl_line(row))
                handle.write("\n")
                count += 1
        return count

    def _ensure_state_gitignore(self, out_dir: Path) -> None:
        """Self-ignore generated maps inside the workspace state directory.

        Default output (``.stitcher/map``) mirrors the disposable index, which
        already carries its own ``.gitignore``. Custom ``--out`` targets stay
        untouched because the ignore rules there belong to the user.
        """
        state_root = self.root / ".stitcher"
        if not out_dir.is_relative_to(state_root):
            return
        gitignore_path = out_dir / ".gitignore"
        if not gitignore_path.exists():
            gitignore_path.write_text("*\n", encoding="utf-8")

    def write(
        self,
        out_dir: Path,
        output_format: str,
        rows: Dict[str, Sequence[Dict[str, Any]]],
        extra_exports: Optional[Dict[str, Sequence[Dict[str, Any]]]] = None,
    ) -> MapManifest:
        if output_format not in {"both", "sqlite", "jsonl"}:
            raise MapError("output format must be both, sqlite or jsonl")

        records: Dict[str, List[Dict[str, Any]]] = {
            name: list(rows.get(name, [])) for name in EXPORT_NAMES
        }
        extras: Dict[str, List[Dict[str, Any]]] = {
            name: list(items) for name, items in (extra_exports or {}).items()
        }
        counts = {name: len(records[name]) for name in EXPORT_NAMES}
        counts.update({name: len(items) for name, items in extras.items()})

        out_dir = out_dir.resolve()
        if out_dir == self.root:
            raise MapError("refusing to export the map over the workspace root")
        if out_dir.exists() and not out_dir.is_dir():
            raise MapError(f"output path is not a directory: {out_dir}")
        out_dir.mkdir(parents=True, exist_ok=True)
        self._ensure_state_gitignore(out_dir)

        exports_dir = out_dir / "exports"
        if output_format in {"both", "jsonl"}:
            exports_dir.mkdir(parents=True, exist_ok=True)
        for name in [*EXPORT_NAMES, *extras]:
            (exports_dir / f"{name}.jsonl").unlink(missing_ok=True)

        sqlite_path = out_dir / "index.sqlite"
        if output_format == "jsonl" and sqlite_path.exists():
            sqlite_path.unlink()

        exports: Dict[str, str] = {}
        exports_meta: Dict[str, Dict[str, Any]] = {}
        if output_format in {"both", "jsonl"}:
            for name, items in {**records, **extras}.items():
                relative = f"exports/{name}.jsonl"
                self._write_jsonl(exports_dir / f"{name}.jsonl", items)
                exports[name] = safe_relative_path(relative, "export path")
                payload = (exports_dir / f"{name}.jsonl").read_bytes()
                exports_meta[name] = {
                    "path": exports[name],
                    "rows": len(items),
                    "bytes": len(payload),
                    "sha256": hashlib.sha256(payload).hexdigest(),
                }

        index_path: Optional[str] = None
        if output_format in {"both", "sqlite"}:
            if self.sqlite_writer is None:
                raise MapError(
                    f"profile {self.envelope.profile!r} has no SQLite projector"
                )
            self.sqlite_writer(sqlite_path, {**records, **extras})
            index_path = "index.sqlite"

        commit, dirty = _git_metadata(self.root)
        manifest = MapManifest(
            profile=self.envelope.profile,
            language=self.envelope.language,
            workspace=".",
            git_commit=commit,
            git_dirty=dirty,
            generated_at=self.envelope.generated_at,
            tool_version=self.envelope.tool_version,
            capabilities=list(self.envelope.capabilities),
            unsupported=list(self.envelope.unsupported),
            counts=counts,
            exports=exports,
            exports_meta=exports_meta,
            index=index_path,
            profile_options=dict(self.envelope.profile_options),
            schema=self.envelope.schema,
            contract=dict(self.envelope.contract),
            workspace_info=dict(self.envelope.workspace_info),
        )
        (out_dir / "manifest.json").write_text(
            manifest.dumps(), encoding="utf-8", newline="\n"
        )
        return manifest


__all__ = [
    "MapEnvelope",
    "MapWriter",
    "SqliteProjector",
]
