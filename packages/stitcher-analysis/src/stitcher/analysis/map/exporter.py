"""Export the semantic index as the versioned ``stitcher.map.v1`` map.

The exporter reads the disposable index and writes a self-contained map:

* ``manifest.json`` describes the schema, capabilities and export files;
* ``index.sqlite`` is a queryable projection with generic tables;
* ``exports/*.jsonl`` are deterministic, line-oriented records.

Paths inside the map are always workspace-relative POSIX paths.  The exporter
never reads or writes the host path into a record.
"""

from __future__ import annotations

import json
import sqlite3
import subprocess
from pathlib import Path
from typing import Any, Dict, Iterable, Iterator, List, Optional, Sequence, Set

from stitcher.index.db import DatabaseManager
from stitcher.spec.plan import TOOL_VERSION

from ..status.snapshot import is_test_path
from .models import (
    MAP_SCHEMA,
    MapError,
    MapManifest,
    make_range,
    now_iso,
    safe_relative_path,
)

ASSET_SUFFIXES = {
    ".json",
    ".yaml",
    ".yml",
    ".css",
    ".scss",
    ".less",
    ".svg",
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".webp",
    ".txt",
    ".md",
    ".html",
    ".wasm",
}

CAPABILITIES = [
    "references",
    "scopes",
    "aliases",
    "imports",
    "reexports",
    "type_edges",
]

UNSUPPORTED = [
    "dynamic_imports",
    "getattr",
    "runtime_generated_code",
]

MAP_TABLES_SQL = """
CREATE TABLE files (
    id TEXT PRIMARY KEY,
    path TEXT NOT NULL,
    language TEXT NOT NULL,
    module_fqn TEXT,
    package TEXT,
    content_hash TEXT NOT NULL,
    bytes INTEGER NOT NULL,
    lines INTEGER NOT NULL,
    is_test INTEGER NOT NULL
);

CREATE TABLE symbols (
    id TEXT PRIMARY KEY,
    file_id TEXT NOT NULL,
    name TEXT NOT NULL,
    kind TEXT NOT NULL,
    canonical_fqn TEXT,
    logical_path TEXT,
    start_line INTEGER NOT NULL,
    start_col INTEGER NOT NULL,
    end_line INTEGER NOT NULL,
    end_col INTEGER NOT NULL,
    scope_id TEXT,
    exported INTEGER NOT NULL,
    is_type_only INTEGER NOT NULL,
    alias_target_id TEXT,
    alias_target_fqn TEXT
);

CREATE TABLE scopes (
    id TEXT PRIMARY KEY,
    file_id TEXT NOT NULL,
    parent_id TEXT,
    kind TEXT NOT NULL,
    name TEXT,
    logical_path TEXT,
    start_line INTEGER NOT NULL,
    start_col INTEGER NOT NULL,
    end_line INTEGER NOT NULL,
    end_col INTEGER NOT NULL,
    bindings_json TEXT NOT NULL
);

CREATE TABLE scope_bindings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    scope_id TEXT NOT NULL,
    name TEXT NOT NULL,
    kind TEXT NOT NULL,
    target_fqn TEXT,
    target_id TEXT,
    module_specifier TEXT,
    imported_name TEXT,
    is_type_only INTEGER NOT NULL,
    lineno INTEGER NOT NULL,
    col_offset INTEGER NOT NULL
);

CREATE TABLE "references" (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source_file_id TEXT NOT NULL,
    target_id TEXT,
    target_fqn TEXT,
    kind TEXT NOT NULL,
    edge_kind TEXT,
    scope_id TEXT,
    module_specifier TEXT,
    imported_name TEXT,
    local_name TEXT,
    is_type_only INTEGER NOT NULL,
    is_relative INTEGER NOT NULL,
    resolution TEXT NOT NULL,
    start_line INTEGER NOT NULL,
    start_col INTEGER NOT NULL,
    end_line INTEGER NOT NULL,
    end_col INTEGER NOT NULL
);

CREATE TABLE edges (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source TEXT NOT NULL,
    target TEXT NOT NULL,
    kind TEXT NOT NULL,
    resolution TEXT NOT NULL,
    module_specifier TEXT,
    imported_name TEXT,
    local_name TEXT,
    is_type_only INTEGER NOT NULL,
    scope_id TEXT,
    start_line INTEGER NOT NULL,
    start_col INTEGER NOT NULL,
    end_line INTEGER NOT NULL,
    end_col INTEGER NOT NULL
);

CREATE INDEX idx_map_files_path ON files(path);
CREATE INDEX idx_map_symbols_file ON symbols(file_id);
CREATE INDEX idx_map_symbols_fqn ON symbols(canonical_fqn);
CREATE INDEX idx_map_scopes_file ON scopes(file_id);
CREATE INDEX idx_map_bindings_scope ON scope_bindings(scope_id);
CREATE INDEX idx_map_refs_target ON "references"(target_id);
CREATE INDEX idx_map_refs_source ON "references"(source_file_id);
CREATE INDEX idx_map_edges_source ON edges(source);
CREATE INDEX idx_map_edges_target ON edges(target);
CREATE INDEX idx_map_edges_kind ON edges(kind);
"""

EXPORT_NAMES = ("files", "symbols", "references", "scopes", "edges")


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


def _is_asset_spec(value: Optional[str]) -> bool:
    if not value:
        return False
    if "?" in value:
        return True
    suffix = Path(value.split("?", 1)[0]).suffix.lower()
    return suffix in ASSET_SUFFIXES


def _jsonl_line(payload: Dict[str, Any]) -> str:
    return json.dumps(
        payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    )


class MapExporter:
    """Project the current index into the ``stitcher.map.v1`` directory layout."""

    def __init__(
        self,
        root: Path,
        db: DatabaseManager,
        search_paths: Sequence[Path],
        internal_packages: Set[str],
        tool_version: str = TOOL_VERSION,
        generated_at: Optional[str] = None,
    ):
        self.root = root.resolve()
        self.db = db
        self.search_paths = [p.resolve() for p in search_paths]
        self.internal_packages = set(internal_packages)
        self.tool_version = tool_version
        self.generated_at = generated_at or now_iso()

    # -- path helpers ------------------------------------------------------

    def _module_fqn(self, rel_path: str) -> str:
        abs_path = self.root / rel_path
        best_root: Optional[Path] = None
        best_rel: Optional[Path] = None
        for candidate in self.search_paths:
            try:
                relative = abs_path.relative_to(candidate)
            except ValueError:
                continue
            if best_root is None or len(candidate.parts) > len(best_root.parts):
                best_root = candidate
                best_rel = relative
        if best_rel is None:
            module_path = rel_path
        else:
            module_path = best_rel.as_posix()
        if module_path.endswith(".py"):
            module_path = module_path[:-3]
        if module_path.endswith("/__init__"):
            module_path = module_path[: -len("/__init__")]
        elif module_path == "__init__":
            module_path = ""
        return module_path.replace("/", ".")

    def _file_id(self, path: str) -> str:
        return f"file:{safe_relative_path(path)}"

    def _line_count(self, rel_path: str) -> int:
        try:
            text = (self.root / rel_path).read_text(
                encoding="utf-8", errors="ignore"
            )
        except OSError:
            return 0
        return len(text.splitlines())

    # -- row builders ------------------------------------------------------

    def _iter_file_rows(self, conn: sqlite3.Connection) -> Iterator[Dict[str, Any]]:
        rows = conn.execute(
            "SELECT id, path, content_hash, last_size FROM files ORDER BY path"
        )
        for row in rows:
            path = row["path"]
            if not path.endswith(".py"):
                continue
            rel = safe_relative_path(path)
            module_fqn = self._module_fqn(rel)
            yield {
                "id": self._file_id(rel),
                "path": rel,
                "language": "python",
                "module_fqn": module_fqn,
                "package": module_fqn.split(".")[0] if module_fqn else "",
                "content_hash": f"sha256:{row['content_hash']}",
                "bytes": int(row["last_size"] or 0),
                "lines": self._line_count(rel),
                "is_test": is_test_path(rel, "python"),
            }

    def _iter_symbol_rows(
        self, conn: sqlite3.Connection, py_paths: Set[str]
    ) -> Iterator[Dict[str, Any]]:
        rows = conn.execute(
            """
            SELECT s.*, f.path AS file_path
            FROM symbols s
            JOIN files f ON f.id = s.file_id
            ORDER BY f.path, s.lineno, s.col_offset, s.id
            """
        )
        for row in rows:
            path = row["file_path"]
            if path not in py_paths:
                continue
            yield {
                "id": row["id"],
                "file_id": self._file_id(path),
                "name": row["name"],
                "kind": row["kind"],
                "canonical_fqn": row["canonical_fqn"],
                "logical_path": row["logical_path"],
                "range": make_range(
                    row["lineno"],
                    row["col_offset"],
                    row["end_lineno"],
                    row["end_col_offset"],
                ),
                "scope_id": row["scope_id"],
                "exported": bool(row["exported"]),
                "is_type_only": bool(row["is_type_only"]),
                "alias_target_id": row["alias_target_id"],
                "alias_target_fqn": row["alias_target_fqn"],
            }

    def _iter_scope_rows(
        self, conn: sqlite3.Connection, py_paths: Set[str]
    ) -> Iterator[Dict[str, Any]]:
        bindings: Dict[str, Dict[str, Any]] = {}
        for row in conn.execute(
            """
            SELECT b.*, s.file_id AS file_id
            FROM scope_bindings b
            JOIN scopes s ON s.id = b.scope_id
            ORDER BY b.scope_id, b.lineno, b.col_offset, b.id
            """
        ):
            bindings.setdefault(row["scope_id"], {})[row["name"]] = row[
                "target_id"
            ]

        rows = conn.execute(
            """
            SELECT s.*, f.path AS file_path
            FROM scopes s
            JOIN files f ON f.id = s.file_id
            ORDER BY f.path,
                     CASE s.kind
                         WHEN 'module' THEN 0
                         WHEN 'class' THEN 1
                         ELSE 2
                     END,
                     s.logical_path,
                     s.id
            """
        )
        for row in rows:
            path = row["file_path"]
            if path not in py_paths:
                continue
            scope_id = row["id"]
            yield {
                "id": scope_id,
                "file_id": self._file_id(path),
                "parent_id": row["parent_id"],
                "kind": row["kind"],
                "name": row["name"],
                "logical_path": row["logical_path"],
                "range": make_range(
                    row["lineno"],
                    row["col_offset"],
                    row["end_lineno"],
                    row["end_col_offset"],
                ),
                "bindings": bindings.get(scope_id, {}),
            }

    def _iter_binding_rows(
        self, conn: sqlite3.Connection, py_paths: Set[str]
    ) -> Iterator[Dict[str, Any]]:
        rows = conn.execute(
            """
            SELECT b.*, f.path AS file_path
            FROM scope_bindings b
            JOIN scopes s ON s.id = b.scope_id
            JOIN files f ON f.id = s.file_id
            ORDER BY f.path, b.scope_id, b.lineno, b.col_offset, b.id
            """
        )
        for row in rows:
            if row["file_path"] not in py_paths:
                continue
            yield {
                "scope_id": row["scope_id"],
                "name": row["name"],
                "kind": row["kind"],
                "target_fqn": row["target_fqn"],
                "target_id": row["target_id"],
                "module_specifier": row["module_specifier"],
                "imported_name": row["imported_name"],
                "is_type_only": bool(row["is_type_only"]),
                "lineno": int(row["lineno"] or 0),
                "col_offset": int(row["col_offset"] or 0),
            }

    def _resolution(
        self,
        target_id: Optional[str],
        target_fqn: Optional[str],
        module_specifier: Optional[str],
        is_relative: bool,
    ) -> str:
        if target_id:
            return "internal"
        if _is_asset_spec(module_specifier) or _is_asset_spec(target_fqn):
            return "asset"
        if is_relative:
            return "unresolved"
        if module_specifier:
            root = module_specifier.split(".", 1)[0]
            if root in self.internal_packages:
                return "internal-not-loaded"
            return "external"
        if target_fqn:
            root = target_fqn.split(".", 1)[0]
            if root in self.internal_packages:
                return "internal-not-loaded"
        return "unresolved"

    def _edge_target(
        self,
        target_id: Optional[str],
        target_fqn: Optional[str],
        module_specifier: Optional[str],
        resolution: str,
    ) -> str:
        if target_id:
            return target_id
        if resolution == "asset":
            return f"asset:{module_specifier or target_fqn}"
        if module_specifier:
            return f"module:{module_specifier}"
        if target_fqn:
            return f"symbol:{target_fqn}"
        return "symbol:?"

    def _iter_reference_rows(
        self, conn: sqlite3.Connection, py_paths: Set[str]
    ) -> Iterator[Dict[str, Any]]:
        rows = conn.execute(
            """
            SELECT r.*, f.path AS source_path
            FROM "references" r
            JOIN files f ON f.id = r.source_file_id
            ORDER BY f.path, r.lineno, r.col_offset, r.end_lineno,
                     r.end_col_offset, r.kind, r.edge_kind, r.target_fqn,
                     r.target_id, r.module_specifier, r.imported_name,
                     r.local_name, r.is_type_only, r.is_relative, r.scope_id
            """
        )
        for row in rows:
            path = row["source_path"]
            if path not in py_paths:
                continue
            resolution = self._resolution(
                row["target_id"],
                row["target_fqn"],
                row["module_specifier"],
                bool(row["is_relative"]),
            )
            yield {
                "source_file_id": self._file_id(path),
                "target_id": row["target_id"],
                "target_fqn": row["target_fqn"],
                "kind": row["kind"],
                "edge_kind": row["edge_kind"],
                "range": make_range(
                    row["lineno"],
                    row["col_offset"],
                    row["end_lineno"],
                    row["end_col_offset"],
                ),
                "module_specifier": row["module_specifier"],
                "imported_name": row["imported_name"],
                "local_name": row["local_name"],
                "resolution": resolution,
                "is_type_only": bool(row["is_type_only"]),
                "is_relative": bool(row["is_relative"]),
                "scope_id": row["scope_id"],
            }

    def _build_edges(
        self,
        symbols: List[Dict[str, Any]],
        references: Iterable[Dict[str, Any]],
    ) -> List[Dict[str, Any]]:
        edges: List[Dict[str, Any]] = []
        seen: Set[tuple] = set()

        def add(
            source: str,
            target: str,
            kind: str,
            resolution: str,
            rng: Dict[str, List[int]],
            module_specifier: Optional[str] = None,
            imported_name: Optional[str] = None,
            local_name: Optional[str] = None,
            is_type_only: bool = False,
            scope_id: Optional[str] = None,
        ) -> None:
            key = (
                source,
                target,
                kind,
                rng["start"][0],
                rng["start"][1],
                rng["end"][0],
                rng["end"][1],
                module_specifier,
                imported_name,
            )
            if key in seen:
                return
            seen.add(key)
            edges.append(
                {
                    "source": source,
                    "target": target,
                    "kind": kind,
                    "range": rng,
                    "resolution": resolution,
                    "module_specifier": module_specifier,
                    "imported_name": imported_name,
                    "local_name": local_name,
                    "is_type_only": is_type_only,
                    "scope_id": scope_id,
                }
            )

        symbol_ids = {symbol["id"] for symbol in symbols}
        for symbol in symbols:
            if symbol["kind"] == "module":
                continue
            rng = symbol["range"]
            add(symbol["file_id"], symbol["id"], "contains", "internal", rng)
            if symbol["exported"]:
                add(symbol["file_id"], symbol["id"], "exports", "internal", rng)
            if symbol["kind"] == "alias":
                target = symbol["alias_target_id"] or (
                    f"symbol:{symbol['alias_target_fqn']}"
                    if symbol["alias_target_fqn"]
                    else "symbol:?"
                )
                alias_target = symbol["alias_target_fqn"]
                if alias_target and "." in alias_target:
                    alias_module = alias_target.rsplit(".", 1)[0]
                else:
                    alias_module = alias_target
                resolution = (
                    "internal"
                    if symbol["alias_target_id"] in symbol_ids
                    else self._resolution(
                        symbol["alias_target_id"],
                        alias_target,
                        alias_module,
                        False,
                    )
                )
                add(symbol["id"], target, "aliases", resolution, rng)

        for ref in references:
            kind = ref["edge_kind"] or (
                "imports" if ref["kind"] == "import_path" else "references"
            )
            target = self._edge_target(
                ref["target_id"],
                ref["target_fqn"],
                ref["module_specifier"],
                ref["resolution"],
            )
            add(
                ref["source_file_id"],
                target,
                kind,
                ref["resolution"],
                ref["range"],
                module_specifier=ref["module_specifier"],
                imported_name=ref["imported_name"],
                local_name=ref["local_name"],
                is_type_only=ref["is_type_only"],
                scope_id=ref["scope_id"],
            )

        edges.sort(
            key=lambda edge: (
                edge["source"],
                edge["kind"],
                edge["target"],
                edge["range"]["start"],
                edge["range"]["end"],
            )
        )
        return edges

    # -- writers -----------------------------------------------------------

    @staticmethod
    def _write_jsonl(path: Path, rows: Iterable[Dict[str, Any]]) -> int:
        count = 0
        with path.open("w", encoding="utf-8", newline="\n") as handle:
            for row in rows:
                handle.write(_jsonl_line(row))
                handle.write("\n")
                count += 1
        return count

    def _write_sqlite(
        self,
        path: Path,
        files: List[Dict[str, Any]],
        symbols: List[Dict[str, Any]],
        scopes: List[Dict[str, Any]],
        bindings: List[Dict[str, Any]],
        references: List[Dict[str, Any]],
        edges: List[Dict[str, Any]],
    ) -> None:
        if path.exists():
            path.unlink()
        conn = sqlite3.connect(str(path))
        try:
            conn.executescript(MAP_TABLES_SQL)
            conn.executemany(
                "INSERT INTO files VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                [
                    (
                        row["id"],
                        row["path"],
                        row["language"],
                        row["module_fqn"],
                        row["package"],
                        row["content_hash"],
                        row["bytes"],
                        row["lines"],
                        int(row["is_test"]),
                    )
                    for row in files
                ],
            )
            conn.executemany(
                """
                INSERT INTO symbols VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        row["id"],
                        row["file_id"],
                        row["name"],
                        row["kind"],
                        row["canonical_fqn"],
                        row["logical_path"],
                        row["range"]["start"][0],
                        row["range"]["start"][1],
                        row["range"]["end"][0],
                        row["range"]["end"][1],
                        row["scope_id"],
                        int(row["exported"]),
                        int(row["is_type_only"]),
                        row["alias_target_id"],
                        row["alias_target_fqn"],
                    )
                    for row in symbols
                ],
            )
            conn.executemany(
                """
                INSERT INTO scopes VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        row["id"],
                        row["file_id"],
                        row["parent_id"],
                        row["kind"],
                        row["name"],
                        row["logical_path"],
                        row["range"]["start"][0],
                        row["range"]["start"][1],
                        row["range"]["end"][0],
                        row["range"]["end"][1],
                        json.dumps(row["bindings"], sort_keys=True),
                    )
                    for row in scopes
                ],
            )
            conn.executemany(
                """
                INSERT INTO scope_bindings (
                    scope_id, name, kind, target_fqn, target_id,
                    module_specifier, imported_name, is_type_only,
                    lineno, col_offset
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        row["scope_id"],
                        row["name"],
                        row["kind"],
                        row["target_fqn"],
                        row["target_id"],
                        row["module_specifier"],
                        row["imported_name"],
                        int(row["is_type_only"]),
                        row["lineno"],
                        row["col_offset"],
                    )
                    for row in bindings
                ],
            )
            conn.executemany(
                """
                INSERT INTO "references" (
                    source_file_id, target_id, target_fqn, kind, edge_kind,
                    scope_id, module_specifier, imported_name, local_name,
                    is_type_only, is_relative, resolution,
                    start_line, start_col, end_line, end_col
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        row["source_file_id"],
                        row["target_id"],
                        row["target_fqn"],
                        row["kind"],
                        row["edge_kind"],
                        row["scope_id"],
                        row["module_specifier"],
                        row["imported_name"],
                        row["local_name"],
                        int(row["is_type_only"]),
                        int(row["is_relative"]),
                        row["resolution"],
                        row["range"]["start"][0],
                        row["range"]["start"][1],
                        row["range"]["end"][0],
                        row["range"]["end"][1],
                    )
                    for row in references
                ],
            )
            conn.executemany(
                """
                INSERT INTO edges (
                    source, target, kind, resolution, module_specifier,
                    imported_name, local_name, is_type_only, scope_id,
                    start_line, start_col, end_line, end_col
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        row["source"],
                        row["target"],
                        row["kind"],
                        row["resolution"],
                        row["module_specifier"],
                        row["imported_name"],
                        row["local_name"],
                        int(row["is_type_only"]),
                        row["scope_id"],
                        row["range"]["start"][0],
                        row["range"]["start"][1],
                        row["range"]["end"][0],
                        row["range"]["end"][1],
                    )
                    for row in edges
                ],
            )
            conn.commit()
        finally:
            conn.close()

    # -- public API --------------------------------------------------------

    def export(self, out_dir: Path, output_format: str = "both") -> MapManifest:
        if output_format not in {"both", "sqlite", "jsonl"}:
            raise MapError("output format must be both, sqlite or jsonl")

        out_dir = out_dir.resolve()
        if out_dir == self.root:
            raise MapError("refusing to export the map over the workspace root")
        if out_dir.exists() and not out_dir.is_dir():
            raise MapError(f"output path is not a directory: {out_dir}")
        out_dir.mkdir(parents=True, exist_ok=True)

        exports_dir = out_dir / "exports"
        if output_format in {"both", "jsonl"}:
            exports_dir.mkdir(parents=True, exist_ok=True)
        for name in EXPORT_NAMES:
            (exports_dir / f"{name}.jsonl").unlink(missing_ok=True)

        sqlite_path = out_dir / "index.sqlite"
        if output_format == "jsonl" and sqlite_path.exists():
            sqlite_path.unlink()

        with self.db.get_connection() as conn:
            files = list(self._iter_file_rows(conn))
            py_paths = {row["path"] for row in files}
            # Files discovered from peripheral paths may not appear in the
            # workspace import roots; their top-level names are still internal.
            for row in files:
                if row["module_fqn"]:
                    self.internal_packages.add(row["module_fqn"].split(".")[0])
            symbols = list(self._iter_symbol_rows(conn, py_paths))
            scopes = list(self._iter_scope_rows(conn, py_paths))
            bindings = list(self._iter_binding_rows(conn, py_paths))
            references = list(self._iter_reference_rows(conn, py_paths))
            edges = self._build_edges(symbols, references)

        exports: Dict[str, str] = {}
        if output_format in {"both", "jsonl"}:
            records = {
                "files": files,
                "symbols": symbols,
                "references": references,
                "scopes": scopes,
                "edges": edges,
            }
            for name in EXPORT_NAMES:
                relative = f"exports/{name}.jsonl"
                self._write_jsonl(exports_dir / f"{name}.jsonl", records[name])
                exports[name] = safe_relative_path(relative, "export path")

        index_path: Optional[str] = None
        if output_format in {"both", "sqlite"}:
            self._write_sqlite(
                sqlite_path,
                files,
                symbols,
                scopes,
                bindings,
                references,
                edges,
            )
            index_path = "index.sqlite"

        commit, dirty = _git_metadata(self.root)
        manifest = MapManifest(
            language="python",
            workspace=".",
            git_commit=commit,
            git_dirty=dirty,
            generated_at=self.generated_at,
            tool_version=self.tool_version,
            capabilities=CAPABILITIES,
            unsupported=UNSUPPORTED,
            counts={
                "files": len(files),
                "symbols": len(symbols),
                "references": len(references),
                "scopes": len(scopes),
                "edges": len(edges),
            },
            exports=exports,
            index=index_path,
        )
        (out_dir / "manifest.json").write_text(
            manifest.dumps(), encoding="utf-8", newline="\n"
        )
        return manifest


__all__ = [
    "CAPABILITIES",
    "EXPORT_NAMES",
    "MAP_SCHEMA",
    "UNSUPPORTED",
    "MapError",
    "MapExporter",
]
