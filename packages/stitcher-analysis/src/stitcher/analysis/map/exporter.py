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

try:
    import tomllib
except ImportError:  # Python 3.10
    import tomli as tomllib
from pathlib import Path
from typing import Any, Dict, Iterable, Iterator, List, Optional, Sequence, Set

from stitcher.index.db import DatabaseManager
from stitcher.spec.version import TOOL_VERSION

from ..status.snapshot import is_test_path
from .derived import build_file_imports, build_impact_files
from .models import (
    PYTHON_PROFILE,
    PYTHON_RESOLUTIONS,
    MapManifest,
    build_contract,
    make_range,
    now_iso,
    safe_relative_path,
)
from .workspace_info import detect_workspace_info
from .writer import MapEnvelope, MapWriter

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
    "nested_symbols",
    "unique_edges",
]

UNSUPPORTED = [
    "dynamic_imports",
    "getattr",
    "runtime_generated_code",
    "local_type_inference",
    "builtin_calls",
]

MAP_TABLES_SQL = """
CREATE TABLE files (
    id TEXT PRIMARY KEY,
    path TEXT NOT NULL,
    language TEXT NOT NULL,
    module_fqn TEXT,
    package TEXT,
    distribution TEXT,
    top_level_module TEXT,
    source_root TEXT,
    source_kind TEXT,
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
    is_property INTEGER NOT NULL,
    alias_target_id TEXT,
    alias_target_fqn TEXT,
    declarations_json TEXT,
    declaration_start_line INTEGER NOT NULL,
    declaration_start_col INTEGER NOT NULL,
    declaration_end_line INTEGER NOT NULL,
    declaration_end_col INTEGER NOT NULL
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
    module_specifier_raw TEXT,
    relative_level INTEGER NOT NULL,
    imported_name TEXT,
    local_name TEXT,
    is_type_only INTEGER NOT NULL,
    is_relative INTEGER NOT NULL,
    resolution TEXT NOT NULL,
    resolution_reason TEXT,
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

CREATE TABLE edges_unique (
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

CREATE TABLE file_imports (
    source_file_id TEXT NOT NULL,
    target_file_id TEXT NOT NULL,
    kind TEXT NOT NULL,
    PRIMARY KEY (source_file_id, target_file_id)
);

CREATE TABLE impact_files (
    symbol_id TEXT NOT NULL,
    file_id TEXT NOT NULL,
    distance INTEGER NOT NULL,
    via TEXT NOT NULL,
    PRIMARY KEY (symbol_id, file_id)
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
CREATE INDEX idx_map_impact_symbol ON impact_files(symbol_id);
CREATE INDEX idx_map_imports_target ON file_imports(target_file_id);
"""


def _range_contains(outer: Dict[str, List[int]], inner: Dict[str, List[int]]) -> bool:
    return tuple(outer["start"]) <= tuple(inner["start"]) and tuple(
        inner["end"]
    ) <= tuple(outer["end"])


def _declaration_index(
    scopes: Iterable[Dict[str, Any]],
) -> tuple[Dict[tuple, Dict[str, List[int]]], Dict[str, Dict[str, List[int]]]]:
    by_key: Dict[tuple, Dict[str, List[int]]] = {}
    modules: Dict[str, Dict[str, List[int]]] = {}
    for scope in scopes:
        rng = scope["range"]
        if scope["kind"] == "module":
            modules[scope["file_id"]] = rng
        elif scope.get("logical_path"):
            by_key.setdefault((scope["file_id"], scope["logical_path"]), rng)
    return by_key, modules


def _is_asset_spec(value: Optional[str]) -> bool:
    if not value:
        return False
    if "?" in value:
        return True
    suffix = Path(value.split("?", 1)[0]).suffix.lower()
    return suffix in ASSET_SUFFIXES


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
        self._distribution_cache: Dict[Path, Optional[str]] = {}
        self._source_roots = sorted(
            self.search_paths, key=lambda item: len(item.parts), reverse=True
        )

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

    def _distribution_of(self, rel_path: str) -> Optional[str]:
        """Return the nearest pyproject `[project].name` above a file."""
        start = (self.root / rel_path).parent.resolve()
        current = start
        visited: List[Path] = []
        while True:
            if current in self._distribution_cache:
                name = self._distribution_cache[current]
                for directory in visited:
                    self._distribution_cache[directory] = name
                return name
            visited.append(current)
            pyproject = current / "pyproject.toml"
            if pyproject.is_file():
                try:
                    with pyproject.open("rb") as handle:
                        data = tomllib.load(handle)
                    project = data.get("project") or {}
                    name = project.get("name")
                    if isinstance(name, str) and name:
                        for directory in visited:
                            self._distribution_cache[directory] = name
                        return name
                except (OSError, tomllib.TOMLDecodeError):
                    pass
            if current == self.root or current.parent == current:
                for directory in visited:
                    self._distribution_cache[directory] = None
                return None
            current = current.parent

    def _source_root_of(self, rel_path: str) -> Optional[str]:
        absolute = (self.root / rel_path).resolve()
        for candidate in self._source_roots:
            try:
                absolute.relative_to(candidate)
            except ValueError:
                continue
            relative = candidate.relative_to(self.root).as_posix()
            return relative or "."
        return None

    def _source_kind(self, rel_path: str) -> str:
        root = self._source_root_of(rel_path) or ""
        parts = root.split("/")
        if "tests" in parts or "test" in parts:
            return "tests"
        if "src" in parts:
            return "src"
        return "workspace"

    def _line_count(self, rel_path: str) -> int:
        try:
            text = (self.root / rel_path).read_text(encoding="utf-8", errors="ignore")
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
            top_level_module = module_fqn.split(".")[0] if module_fqn else ""
            distribution = self._distribution_of(rel)
            yield {
                "id": self._file_id(rel),
                "path": rel,
                "language": "python",
                "module_fqn": module_fqn,
                "package": distribution or top_level_module,
                "distribution": distribution,
                "top_level_module": top_level_module,
                "source_root": self._source_root_of(rel),
                "source_kind": self._source_kind(rel),
                "content_hash": f"sha256:{row['content_hash']}",
                "bytes": int(row["last_size"] or 0),
                "lines": self._line_count(rel),
                "is_test": is_test_path(rel, "python"),
            }

    def _iter_symbol_rows(
        self,
        conn: sqlite3.Connection,
        py_paths: Set[str],
        declarations: Dict[tuple, Dict[str, List[int]]],
        module_declarations: Dict[str, Dict[str, List[int]]],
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
            file_id = self._file_id(path)
            name_range = make_range(
                row["lineno"],
                row["col_offset"],
                row["end_lineno"],
                row["end_col_offset"],
            )
            if row["kind"] == "module":
                declaration = module_declarations.get(file_id, name_range)
            else:
                declaration = declarations.get(
                    (file_id, row["logical_path"]), name_range
                )
                if not _range_contains(declaration, name_range):
                    declaration = name_range
            yield {
                "id": row["id"],
                "file_id": file_id,
                "name": row["name"],
                "kind": row["kind"],
                "canonical_fqn": row["canonical_fqn"],
                "logical_path": row["logical_path"],
                "range": name_range,
                "name_range": name_range,
                "declaration_range": declaration,
                "scope_id": row["scope_id"],
                "exported": bool(row["exported"]),
                "is_type_only": bool(row["is_type_only"]),
                "is_property": bool(row["is_property"]),
                "alias_target_id": row["alias_target_id"],
                "alias_target_fqn": row["alias_target_fqn"],
                "declarations": json.loads(row["declarations_json"])
                if row["declarations_json"]
                else None,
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
            bindings.setdefault(row["scope_id"], {})[row["name"]] = row["target_id"]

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
            lineno = row["lineno"]
            end_lineno = row["end_lineno"]
            end_col = row["end_col_offset"]
            if row["kind"] == "module" and not end_lineno:
                try:
                    text = (self.root / path).read_text(
                        encoding="utf-8", errors="ignore"
                    )
                except OSError:
                    text = ""
                content_lines = text.splitlines()
                lineno = 1
                end_lineno = max(1, len(content_lines))
                end_col = len(content_lines[-1]) if content_lines else 0
            yield {
                "id": scope_id,
                "file_id": self._file_id(path),
                "parent_id": row["parent_id"],
                "kind": row["kind"],
                "name": row["name"],
                "logical_path": row["logical_path"],
                "range": make_range(
                    lineno,
                    row["col_offset"],
                    end_lineno,
                    end_col,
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

    def _resolution_reason(
        self,
        resolution: str,
        kind: str,
        target_id: Optional[str],
        target_fqn: Optional[str],
        module_specifier: Optional[str],
        symbol_fqns: Set[str],
        module_fqns: Set[str],
        alias_fqns: Set[str],
    ) -> Optional[str]:
        if target_id or resolution not in {"internal-not-loaded", "unresolved"}:
            return None
        if resolution == "unresolved":
            return "unresolved-symbol"
        if target_fqn and kind == "import_path" and target_fqn == module_specifier:
            return "module-not-indexed"
        if target_fqn:
            parts = target_fqn.split(".")
            for index in range(len(parts), 0, -1):
                prefix = ".".join(parts[:index])
                if prefix in alias_fqns:
                    return "reexport-unresolved"
                if prefix in symbol_fqns:
                    return "member-not-indexed"
                if prefix in module_fqns:
                    return "member-not-indexed"
        if module_specifier and module_specifier in module_fqns:
            return "member-not-indexed"
        return "module-not-indexed"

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
        self,
        conn: sqlite3.Connection,
        py_paths: Set[str],
        symbol_fqns: Set[str],
        module_fqns: Set[str],
        alias_fqns: Set[str],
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
            reason = self._resolution_reason(
                resolution,
                row["kind"],
                row["target_id"],
                row["target_fqn"],
                row["module_specifier"],
                symbol_fqns,
                module_fqns,
                alias_fqns,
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
                "module_specifier_raw": row["module_specifier_raw"],
                "relative_level": int(row["relative_level"] or 0),
                "imported_name": row["imported_name"],
                "local_name": row["local_name"],
                "resolution": resolution,
                "resolution_reason": reason,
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

    # -- SQLite projection --------------------------------------------------

    def _write_sqlite(
        self,
        path: Path,
        files: List[Dict[str, Any]],
        symbols: List[Dict[str, Any]],
        scopes: List[Dict[str, Any]],
        bindings: List[Dict[str, Any]],
        references: List[Dict[str, Any]],
        edges: List[Dict[str, Any]],
        file_imports: List[Dict[str, Any]],
        impact_files: List[Dict[str, Any]],
    ) -> None:
        if path.exists():
            path.unlink()
        conn = sqlite3.connect(str(path))
        try:
            conn.executescript(MAP_TABLES_SQL)
            conn.executemany(
                "INSERT INTO files VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                [
                    (
                        row["id"],
                        row["path"],
                        row["language"],
                        row["module_fqn"],
                        row["package"],
                        row.get("distribution"),
                        row.get("top_level_module"),
                        row.get("source_root"),
                        row.get("source_kind"),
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
                INSERT INTO symbols VALUES (
                    ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,
                    ?, ?, ?, ?
                )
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
                        int(row.get("is_property", False)),
                        row["alias_target_id"],
                        row["alias_target_fqn"],
                        json.dumps(row["declarations"], sort_keys=True)
                        if row.get("declarations")
                        else None,
                        row["declaration_range"]["start"][0],
                        row["declaration_range"]["start"][1],
                        row["declaration_range"]["end"][0],
                        row["declaration_range"]["end"][1],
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
                    scope_id, module_specifier, module_specifier_raw,
                    relative_level, imported_name, local_name,
                    is_type_only, is_relative, resolution, resolution_reason,
                    start_line, start_col, end_line, end_col
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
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
                        row.get("module_specifier_raw"),
                        int(row.get("relative_level") or 0),
                        row["imported_name"],
                        row["local_name"],
                        int(row["is_type_only"]),
                        int(row["is_relative"]),
                        row["resolution"],
                        row.get("resolution_reason"),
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
            unique_rows = []
            seen: Set[tuple] = set()
            for row in edges:
                key = (row["source"], row["target"], row["kind"])
                if key in seen:
                    continue
                seen.add(key)
                unique_rows.append(row)
            conn.executemany(
                """
                INSERT INTO edges_unique (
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
                    for row in unique_rows
                ],
            )
            conn.executemany(
                """
                INSERT INTO file_imports (
                    source_file_id, target_file_id, kind
                ) VALUES (?, ?, ?)
                """,
                [
                    (
                        row["source_file_id"],
                        row["target_file_id"],
                        row["kind"],
                    )
                    for row in file_imports
                ],
            )
            conn.executemany(
                """
                INSERT INTO impact_files (
                    symbol_id, file_id, distance, via
                ) VALUES (?, ?, ?, ?)
                """,
                [
                    (
                        row["symbol_id"],
                        row["file_id"],
                        int(row["distance"]),
                        row["via"],
                    )
                    for row in impact_files
                ],
            )
            conn.commit()
        finally:
            conn.close()

    # -- public API --------------------------------------------------------

    def export(self, out_dir: Path, output_format: str = "both") -> MapManifest:
        with self.db.get_connection() as conn:
            files = list(self._iter_file_rows(conn))
            py_paths = {row["path"] for row in files}
            # Files discovered from peripheral paths may not appear in the
            # workspace import roots; their top-level names are still internal.
            for row in files:
                if row["module_fqn"]:
                    self.internal_packages.add(row["module_fqn"].split(".")[0])
            scopes = list(self._iter_scope_rows(conn, py_paths))
            declarations, module_declarations = _declaration_index(scopes)
            symbols = list(
                self._iter_symbol_rows(
                    conn, py_paths, declarations, module_declarations
                )
            )
            bindings = list(self._iter_binding_rows(conn, py_paths))
            symbol_fqns = {
                row["canonical_fqn"]
                for row in symbols
                if row["canonical_fqn"] is not None
            }
            alias_fqns = {
                row["canonical_fqn"]
                for row in symbols
                if row["kind"] == "alias" and row["canonical_fqn"] is not None
            }
            module_fqns = {row["module_fqn"] for row in files if row["module_fqn"]}
            references = list(
                self._iter_reference_rows(
                    conn, py_paths, symbol_fqns, module_fqns, alias_fqns
                )
            )
            edges = self._build_edges(symbols, references)

        edges_unique: List[Dict[str, Any]] = []
        seen_topology: Set[tuple] = set()
        for edge in edges:
            key = (edge["source"], edge["target"], edge["kind"])
            if key in seen_topology:
                continue
            seen_topology.add(key)
            edges_unique.append(edge)

        file_imports = build_file_imports(symbols, edges_unique)
        impact_files = build_impact_files(symbols, references, file_imports)

        records = {
            "files": files,
            "symbols": symbols,
            "references": references,
            "scopes": scopes,
            "edges": edges,
        }
        extra_exports = {
            "edges_unique": edges_unique,
            "scope_bindings": bindings,
            "file_imports": file_imports,
            "impact_files": impact_files,
        }

        def sqlite_writer(path: Path, rows: Dict[str, List[Dict[str, Any]]]) -> None:
            self._write_sqlite(
                path,
                rows["files"],
                rows["symbols"],
                rows["scopes"],
                bindings,
                rows["references"],
                rows["edges"],
                rows["file_imports"],
                rows["impact_files"],
            )

        envelope = MapEnvelope(
            profile=PYTHON_PROFILE,
            language="python",
            capabilities=CAPABILITIES,
            unsupported=UNSUPPORTED,
            tool_version=self.tool_version,
            generated_at=self.generated_at,
            contract=build_contract(PYTHON_RESOLUTIONS),
            workspace_info=detect_workspace_info(self.root, "python"),
        )
        return MapWriter(self.root, envelope, sqlite_writer).write(
            out_dir,
            output_format,
            records,
            extra_exports=extra_exports,
        )


__all__ = [
    "CAPABILITIES",
    "MapExporter",
    "UNSUPPORTED",
]
