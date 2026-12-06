"""Project TypeScript JSONL rows into the ``stitcher.map.v1`` envelope.

Node collects the language facts; this module owns the Python-side transport
(manifest + SQLite) and validates the profile rows before they are written.
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any, Dict, List, Optional

from stitcher.analysis.map import (
    EXPORT_NAMES,
    MapEnvelope,
    MapError,
    MapManifest,
    MapWriter,
    TYPESCRIPT_PROFILE,
    safe_relative_path,
)
from stitcher.analysis.map.derived import (
    build_file_imports,
    build_impact_files,
)
from stitcher.analysis.map.models import (
    TYPESCRIPT_RESOLUTIONS,
    build_contract,
)
from stitcher.analysis.map.workspace_info import detect_workspace_info

TS_CAPABILITIES = [
    "references",
    "scopes",
    "imports",
    "reexports",
    "type_edges",
    "jsx",
    "glob_dependencies",
]

TS_UNSUPPORTED = [
    "dynamic_imports",
    "dynamic_require",
    "export_equals",
    "project_references",
    "jsdoc_type_edges",
    "bundler_aliases",
    "glob_expansion",
    "external_call_identity",
]

TS_SQLITE_SQL = """
CREATE TABLE files (
    id TEXT PRIMARY KEY,
    path TEXT NOT NULL,
    language TEXT NOT NULL,
    module_fqn TEXT,
    package TEXT,
    content_hash TEXT NOT NULL,
    bytes INTEGER NOT NULL,
    lines INTEGER NOT NULL,
    is_test INTEGER NOT NULL,
    is_declaration INTEGER NOT NULL,
    is_generated INTEGER NOT NULL,
    module_kind TEXT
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
    is_default INTEGER NOT NULL,
    is_type_only INTEGER NOT NULL,
    visibility TEXT,
    is_ambient INTEGER NOT NULL,
    is_declared INTEGER NOT NULL,
    is_optional INTEGER NOT NULL,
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
    id_kind TEXT NOT NULL,
    anchor_symbol_id TEXT,
    bindings_json TEXT NOT NULL
);

CREATE TABLE scope_bindings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    scope_id TEXT NOT NULL,
    name TEXT NOT NULL,
    target_id TEXT
);

CREATE TABLE "references" (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source_file_id TEXT NOT NULL,
    target_id TEXT,
    target_fqn TEXT,
    target_file TEXT,
    kind TEXT NOT NULL,
    edge_kind TEXT,
    scope_id TEXT,
    source_symbol_id TEXT,
    module_specifier TEXT,
    module_start_line INTEGER,
    module_start_col INTEGER,
    module_end_line INTEGER,
    module_end_col INTEGER,
    imported_name TEXT,
    local_name TEXT,
    import_kind TEXT,
    is_type_only INTEGER NOT NULL,
    is_relative INTEGER NOT NULL,
    is_reexport INTEGER NOT NULL,
    is_optional_chain INTEGER NOT NULL,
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
    scope_id TEXT,
    module_specifier TEXT,
    module_start_line INTEGER,
    module_start_col INTEGER,
    module_end_line INTEGER,
    module_end_col INTEGER,
    imported_name TEXT,
    local_name TEXT,
    is_type_only INTEGER NOT NULL,
    is_reexport INTEGER NOT NULL,
    import_kind TEXT,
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

CREATE INDEX idx_ts_files_path ON files(path);
CREATE INDEX idx_ts_symbols_file ON symbols(file_id);
CREATE INDEX idx_ts_symbols_fqn ON symbols(canonical_fqn);
CREATE INDEX idx_ts_scopes_file ON scopes(file_id);
CREATE INDEX idx_ts_scopes_anchor ON scopes(anchor_symbol_id);
CREATE INDEX idx_ts_bindings_scope ON scope_bindings(scope_id);
CREATE INDEX idx_ts_refs_target ON "references"(target_id);
CREATE INDEX idx_ts_refs_source ON "references"(source_file_id);
CREATE INDEX idx_ts_edges_source ON edges(source);
CREATE INDEX idx_ts_edges_target ON edges(target);
CREATE INDEX idx_ts_edges_kind ON edges(kind);
CREATE INDEX idx_ts_impact_symbol ON impact_files(symbol_id);
CREATE INDEX idx_ts_imports_target ON file_imports(target_file_id);
"""


def _read_jsonl(path: Path) -> List[Dict[str, Any]]:
    if not path.is_file():
        raise MapError(f"missing TS map export: {path.name}")
    rows: List[Dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            rows.append(json.loads(line))
    return rows


def _validate_rows(rows: Dict[str, List[Dict[str, Any]]]) -> None:
    seen_files = set()
    for row in rows["files"]:
        path = safe_relative_path(str(row.get("path", "")), "file path")
        expected = f"file:{path}"
        if row.get("id") != expected:
            raise MapError(f"file id does not match path: {row.get('id')!r}")
        if not str(row.get("content_hash", "")).startswith("sha256:"):
            raise MapError(f"file content_hash must be sha256: {path}")
        seen_files.add(expected)

    for name in ("symbols", "references", "scopes"):
        for row in rows[name]:
            file_id = row.get("file_id") or row.get("source_file_id")
            if file_id is None:
                continue
            if not isinstance(file_id, str) or not file_id.startswith("file:"):
                raise MapError(f"{name} row has an invalid file_id")
            safe_relative_path(file_id[5:], f"{name} file_id")

    for row in rows["symbols"]:
        if not row.get("id"):
            raise MapError("symbol row is missing id")
        if not row.get("range"):
            raise MapError(f"symbol {row.get('id')} is missing range")
        row.setdefault("name_range", row["range"])
        row.setdefault("declaration_range", row["range"])

    for row in rows["scopes"]:
        if row.get("id_kind") not in {"named", "anonymous"}:
            raise MapError(
                f"scope {row.get('id')} has invalid id_kind: {row.get('id_kind')!r}"
            )

    for row in rows["references"]:
        if not row.get("range"):
            raise MapError("reference row is missing range")
        if row.get("resolution") not in {
            "internal",
            "external",
            "unresolved",
            "asset",
            "internal-not-loaded",
            "pattern",
        }:
            raise MapError(
                f"reference has invalid resolution: {row.get('resolution')!r}"
            )


def _write_sqlite(path: Path, rows: Dict[str, List[Dict[str, Any]]]) -> None:
    if path.exists():
        path.unlink()
    conn = sqlite3.connect(str(path))
    try:
        conn.executescript(TS_SQLITE_SQL)
        conn.executemany(
            "INSERT INTO files VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [
                (
                    row["id"],
                    row["path"],
                    row["language"],
                    row.get("module_fqn"),
                    row.get("package"),
                    row["content_hash"],
                    int(row.get("bytes") or 0),
                    int(row.get("lines") or 0),
                    int(bool(row.get("is_test"))),
                    int(bool(row.get("is_declaration"))),
                    int(bool(row.get("is_generated"))),
                    row.get("module_kind"),
                )
                for row in rows["files"]
            ],
        )
        conn.executemany(
            """
            INSERT INTO symbols VALUES (
                ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,
                ?, ?, ?, ?
            )
            """,
            [
                (
                    row["id"],
                    row["file_id"],
                    row["name"],
                    row["kind"],
                    row.get("canonical_fqn"),
                    row.get("logical_path"),
                    row["range"]["start"][0],
                    row["range"]["start"][1],
                    row["range"]["end"][0],
                    row["range"]["end"][1],
                    row.get("scope_id"),
                    int(bool(row.get("exported"))),
                    int(bool(row.get("is_default"))),
                    int(bool(row.get("is_type_only"))),
                    row.get("visibility"),
                    int(bool(row.get("is_ambient"))),
                    int(bool(row.get("is_declared"))),
                    int(bool(row.get("is_optional"))),
                    json.dumps(row.get("declarations") or [], sort_keys=True),
                    row["declaration_range"]["start"][0],
                    row["declaration_range"]["start"][1],
                    row["declaration_range"]["end"][0],
                    row["declaration_range"]["end"][1],
                )
                for row in rows["symbols"]
            ],
        )
        conn.executemany(
            "INSERT INTO scopes VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [
                (
                    row["id"],
                    row["file_id"],
                    row.get("parent_id"),
                    row["kind"],
                    row.get("name"),
                    row.get("logical_path"),
                    row["range"]["start"][0],
                    row["range"]["start"][1],
                    row["range"]["end"][0],
                    row["range"]["end"][1],
                    row.get("id_kind") or "anonymous",
                    row.get("anchor_symbol_id"),
                    json.dumps(row.get("bindings") or {}, sort_keys=True),
                )
                for row in rows["scopes"]
            ],
        )
        binding_rows = []
        for scope in rows["scopes"]:
            for name, target in (scope.get("bindings") or {}).items():
                binding_rows.append(
                    (scope["id"], name, target if isinstance(target, str) else None)
                )
        conn.executemany(
            "INSERT INTO scope_bindings (scope_id, name, target_id) VALUES (?, ?, ?)",
            binding_rows,
        )
        conn.executemany(
            """
            INSERT INTO "references" VALUES (
                NULL, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?
            )
            """,
            [
                (
                    row["source_file_id"],
                    row.get("target_id"),
                    row.get("target_fqn"),
                    row.get("target_file"),
                    row["kind"],
                    row.get("edge_kind"),
                    row.get("scope_id"),
                    row.get("source_symbol_id"),
                    row.get("module_specifier"),
                    (row.get("module_specifier_range") or {}).get(
                        "start", [None, None]
                    )[0],
                    (row.get("module_specifier_range") or {}).get(
                        "start", [None, None]
                    )[1],
                    (row.get("module_specifier_range") or {}).get("end", [None, None])[
                        0
                    ],
                    (row.get("module_specifier_range") or {}).get("end", [None, None])[
                        1
                    ],
                    row.get("imported_name"),
                    row.get("local_name"),
                    row.get("import_kind"),
                    int(bool(row.get("is_type_only"))),
                    int(bool(row.get("is_relative"))),
                    int(bool(row.get("is_reexport"))),
                    int(bool(row.get("is_optional_chain"))),
                    row["resolution"],
                    row["range"]["start"][0],
                    row["range"]["start"][1],
                    row["range"]["end"][0],
                    row["range"]["end"][1],
                )
                for row in rows["references"]
            ],
        )
        conn.executemany(
            """
            INSERT INTO edges VALUES (
                NULL, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?
            )
            """,
            [
                (
                    row["source"],
                    row["target"],
                    row["kind"],
                    row["resolution"],
                    row.get("scope_id"),
                    row.get("module_specifier"),
                    (row.get("module_specifier_range") or {}).get(
                        "start", [None, None]
                    )[0],
                    (row.get("module_specifier_range") or {}).get(
                        "start", [None, None]
                    )[1],
                    (row.get("module_specifier_range") or {}).get("end", [None, None])[
                        0
                    ],
                    (row.get("module_specifier_range") or {}).get("end", [None, None])[
                        1
                    ],
                    row.get("imported_name"),
                    row.get("local_name"),
                    int(bool(row.get("is_type_only"))),
                    int(bool(row.get("is_reexport"))),
                    row.get("import_kind"),
                    row["range"]["start"][0],
                    row["range"]["start"][1],
                    row["range"]["end"][0],
                    row["range"]["end"][1],
                )
                for row in rows["edges"]
            ],
        )
        conn.executemany(
            "INSERT INTO file_imports (source_file_id, target_file_id, kind) "
            "VALUES (?, ?, ?)",
            [
                (row["source_file_id"], row["target_file_id"], row["kind"])
                for row in rows.get("file_imports", [])
            ],
        )
        conn.executemany(
            "INSERT INTO impact_files (symbol_id, file_id, distance, via) "
            "VALUES (?, ?, ?, ?)",
            [
                (
                    row["symbol_id"],
                    row["file_id"],
                    int(row["distance"]),
                    row["via"],
                )
                for row in rows.get("impact_files", [])
            ],
        )
        conn.commit()
    finally:
        conn.close()


def write_typescript_map(
    *,
    root: Path,
    source_dir: Path,
    out_dir: Path,
    output_format: str = "both",
    generated_at: Optional[str] = None,
) -> MapManifest:
    rows = {
        name: _read_jsonl(source_dir / "exports" / f"{name}.jsonl")
        for name in EXPORT_NAMES
    }
    _validate_rows(rows)

    meta_path = source_dir / "meta.json"
    profile_options: Dict[str, Any] = {}
    language = "typescript"
    if meta_path.is_file():
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        profile_options = meta.get("profile_options") or {}
        language = meta.get("language") or "typescript"

    file_imports = build_file_imports(rows["symbols"], rows["edges"])
    impact_files = build_impact_files(rows["symbols"], rows["references"], file_imports)

    envelope_kwargs: Dict[str, Any] = {
        "profile": TYPESCRIPT_PROFILE,
        "language": language,
        "capabilities": TS_CAPABILITIES,
        "unsupported": TS_UNSUPPORTED,
        "profile_options": profile_options,
        "contract": build_contract(TYPESCRIPT_RESOLUTIONS),
        "workspace_info": detect_workspace_info(root, language),
    }
    if generated_at is not None:
        envelope_kwargs["generated_at"] = generated_at
    envelope = MapEnvelope(**envelope_kwargs)

    writer = MapWriter(root, envelope, _write_sqlite)
    return writer.write(
        out_dir,
        output_format,
        rows,
        extra_exports={
            "file_imports": file_imports,
            "impact_files": impact_files,
        },
    )


__all__ = [
    "TS_CAPABILITIES",
    "TS_SQLITE_SQL",
    "TS_UNSUPPORTED",
    "write_typescript_map",
]
