import json
from typing import Optional, List, Tuple
from .db import DatabaseManager
from .linker import Linker
from stitcher.spec.index import (
    FileRecord,
    SymbolRecord,
    ReferenceRecord,
    ScopeRecord,
    ScopeBindingRecord,
    DependencyEdge,
)


def _symbol_from_row(row) -> SymbolRecord:
    data = dict(row)
    raw = data.pop("declarations_json", None)
    data["declarations"] = json.loads(raw) if raw else None
    return SymbolRecord(**data)


class IndexStore:
    def __init__(self, db_manager: DatabaseManager):
        self.db = db_manager
        self._linker = Linker(db_manager)

    def resolve_missing_links(self) -> None:
        self._linker.link()

    def sync_file(
        self, path: str, content_hash: str, mtime: float, size: int
    ) -> Tuple[int, bool]:
        """
        Registers a file in the index.
        Returns: (file_id, is_changed)
        is_changed is True if the file is new or content_hash changed.
        """
        with self.db.get_connection() as conn:
            cursor = conn.execute(
                "SELECT id, content_hash FROM files WHERE path = ?", (path,)
            )
            row = cursor.fetchone()

            if row:
                file_id = row["id"]
                old_hash = row["content_hash"]
                if old_hash != content_hash:
                    # Content changed: update metadata and mark as dirty
                    conn.execute(
                        """
                        UPDATE files 
                        SET content_hash = ?, last_mtime = ?, last_size = ?, indexing_status = 0
                        WHERE id = ?
                        """,
                        (content_hash, mtime, size, file_id),
                    )
                    return file_id, True
                else:
                    # Content same: just update stat metadata to prevent rescans
                    conn.execute(
                        """
                        UPDATE files 
                        SET last_mtime = ?, last_size = ? 
                        WHERE id = ?
                        """,
                        (mtime, size, file_id),
                    )
                    return file_id, False
            else:
                # New file
                cursor = conn.execute(
                    """
                    INSERT INTO files (path, content_hash, last_mtime, last_size, indexing_status)
                    VALUES (?, ?, ?, ?, 0)
                    """,
                    (path, content_hash, mtime, size),
                )
                # lastrowid should not be None for INSERT, but type hint says Optional[int]
                return cursor.lastrowid or 0, True

    def get_file_by_path(self, path: str) -> Optional[FileRecord]:
        with self.db.get_connection() as conn:
            row = conn.execute("SELECT * FROM files WHERE path = ?", (path,)).fetchone()
            if row:
                return FileRecord(**dict(row))
        return None

    def update_analysis(
        self,
        file_id: int,
        symbols: List[SymbolRecord],
        references: List[ReferenceRecord],
        scopes: Optional[List[ScopeRecord]] = None,
        bindings: Optional[List[ScopeBindingRecord]] = None,
    ) -> None:
        """
        Atomically replaces all scopes, symbols, bindings and references for a
        file, and marks the file as indexed.
        """
        scopes = scopes or []
        bindings = bindings or []

        with self.db.get_connection() as conn:
            # 1. Clear old data for this file (children before parents)
            conn.execute(
                "DELETE FROM 'references' WHERE source_file_id = ?", (file_id,)
            )
            conn.execute(
                """
                DELETE FROM scope_bindings
                WHERE scope_id IN (SELECT id FROM scopes WHERE file_id = ?)
                """,
                (file_id,),
            )
            conn.execute("DELETE FROM symbols WHERE file_id = ?", (file_id,))
            conn.execute("DELETE FROM scopes WHERE file_id = ?", (file_id,))

            # 2. Insert scopes before symbols, because symbols reference scopes.
            if scopes:
                conn.executemany(
                    """
                    INSERT INTO scopes (
                        id, file_id, parent_id, kind, name, logical_path,
                        lineno, col_offset, end_lineno, end_col_offset
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    [
                        (
                            s.id,
                            file_id,
                            s.parent_id,
                            s.kind,
                            s.name,
                            s.logical_path,
                            s.lineno,
                            s.col_offset,
                            s.end_lineno,
                            s.end_col_offset,
                        )
                        for s in scopes
                    ],
                )

            # 3. Insert new symbols
            if symbols:
                conn.executemany(
                    """
                    INSERT INTO symbols (
                        id, file_id, name, logical_path, kind,
                        canonical_fqn, alias_target_fqn, alias_target_id,
                        scope_id, exported, is_type_only, is_property,
                        declarations_json,
                        lineno, col_offset, end_lineno, end_col_offset
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    [
                        (
                            s.id,
                            file_id,
                            s.name,
                            s.logical_path,
                            s.kind,
                            s.canonical_fqn,
                            s.alias_target_fqn,
                            s.alias_target_id,
                            s.scope_id,
                            int(s.exported),
                            int(s.is_type_only),
                            int(s.is_property),
                            json.dumps(s.declarations, sort_keys=True)
                            if s.declarations
                            else None,
                            s.lineno,
                            s.col_offset,
                            s.end_lineno,
                            s.end_col_offset,
                        )
                        for s in symbols
                    ],
                )

            # 4. Insert scope bindings
            if bindings:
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
                            b.scope_id,
                            b.name,
                            b.kind,
                            b.target_fqn,
                            b.target_id,
                            b.module_specifier,
                            b.imported_name,
                            int(b.is_type_only),
                            b.lineno,
                            b.col_offset,
                        )
                        for b in bindings
                    ],
                )

            # 5. Insert new references
            if references:
                conn.executemany(
                    """
                    INSERT INTO 'references' (
                        source_file_id, target_fqn, target_id, kind, edge_kind,
                        scope_id, module_specifier, module_specifier_raw,
                        relative_level, imported_name, local_name,
                        is_type_only, is_relative, resolution,
                        lineno, col_offset, end_lineno, end_col_offset
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    [
                        (
                            file_id,
                            r.target_fqn,
                            r.target_id,
                            r.kind,
                            r.edge_kind,
                            r.scope_id,
                            r.module_specifier,
                            r.module_specifier_raw,
                            int(r.relative_level or 0),
                            r.imported_name,
                            r.local_name,
                            int(r.is_type_only),
                            int(r.is_relative),
                            r.resolution,
                            r.lineno,
                            r.col_offset,
                            r.end_lineno,
                            r.end_col_offset,
                        )
                        for r in references
                    ],
                )

            # 6. Mark as indexed
            conn.execute(
                "UPDATE files SET indexing_status = 1 WHERE id = ?", (file_id,)
            )

    def get_symbols_by_file(self, file_id: int) -> List[SymbolRecord]:
        with self.db.get_connection() as conn:
            rows = conn.execute(
                "SELECT * FROM symbols WHERE file_id = ?", (file_id,)
            ).fetchall()
            return [_symbol_from_row(row) for row in rows]

    def get_symbols_by_file_path(self, file_path: str) -> List[SymbolRecord]:
        with self.db.get_connection() as conn:
            rows = conn.execute(
                """
                SELECT s.*
                FROM symbols s
                JOIN files f ON s.file_id = f.id
                WHERE f.path = ?
                """,
                (file_path,),
            ).fetchall()
            return [_symbol_from_row(row) for row in rows]

    def get_references_by_file(self, file_id: int) -> List[ReferenceRecord]:
        with self.db.get_connection() as conn:
            rows = conn.execute(
                "SELECT * FROM 'references' WHERE source_file_id = ?", (file_id,)
            ).fetchall()
            return [ReferenceRecord(**dict(row)) for row in rows]

    def get_scopes_by_file(self, file_id: int) -> List[ScopeRecord]:
        with self.db.get_connection() as conn:
            rows = conn.execute(
                "SELECT * FROM scopes WHERE file_id = ? ORDER BY id", (file_id,)
            ).fetchall()
            return [ScopeRecord(**dict(row)) for row in rows]

    def get_bindings_by_file(self, file_id: int) -> List[ScopeBindingRecord]:
        with self.db.get_connection() as conn:
            rows = conn.execute(
                """
                SELECT b.*
                FROM scope_bindings b
                JOIN scopes s ON s.id = b.scope_id
                WHERE s.file_id = ?
                ORDER BY b.scope_id, b.lineno, b.col_offset, b.name
                """,
                (file_id,),
            ).fetchall()
            return [ScopeBindingRecord(**dict(row)) for row in rows]

    def get_all_files(self) -> List[FileRecord]:
        with self.db.get_connection() as conn:
            rows = conn.execute(
                "SELECT id, path, content_hash, last_mtime, last_size, indexing_status FROM files"
            ).fetchall()
            return [FileRecord(**dict(row)) for row in rows]

    def get_all_dependency_edges(self) -> List[DependencyEdge]:
        with self.db.get_connection() as conn:
            rows = conn.execute(
                """
                SELECT
                    source_file.path AS source_path,
                    r.target_fqn,
                    r.kind,
                    r.lineno
                FROM "references" r
                JOIN files source_file ON r.source_file_id = source_file.id
                WHERE r.target_fqn IS NOT NULL
                """
            ).fetchall()
            return [DependencyEdge(**dict(row)) for row in rows]

    def delete_file(self, file_id: int) -> None:
        """Remove a file and its associated symbols/references (via cascade)."""
        with self.db.get_connection() as conn:
            conn.execute("DELETE FROM files WHERE id = ?", (file_id,))

    def find_symbol_by_fqn(self, target_fqn: str) -> Optional[Tuple[SymbolRecord, str]]:
        """
        Finds a symbol definition by its canonical FQN.
        Returns a (SymbolRecord, file_path_str) tuple or None.
        """
        with self.db.get_connection() as conn:
            row = conn.execute(
                """
                SELECT s.*, f.path as file_path
                FROM symbols s
                JOIN files f ON s.file_id = f.id
                WHERE s.canonical_fqn = ?
                """,
                (target_fqn,),
            ).fetchone()
            if row:
                return (
                    _symbol_from_row(
                        {k: v for k, v in dict(row).items() if k != "file_path"}
                    ),
                    row["file_path"],
                )
        return None

    def find_references(
        self, target_fqn: str, target_id: Optional[str] = None
    ) -> List[Tuple[ReferenceRecord, str]]:
        """
        Finds all references to a specific FQN.
        Returns a list of (ReferenceRecord, file_path_str) tuples.
        """
        with self.db.get_connection() as conn:
            # Join references with files to get the path
            # We search for matches by FQN (weak/unlinked refs) OR by ID (strong/linked refs)
            query = """
                SELECT r.*, f.path as file_path
                FROM "references" r
                JOIN files f ON r.source_file_id = f.id
                WHERE r.target_fqn = ?
            """
            params = [target_fqn]

            if target_id:
                query += " OR r.target_id = ?"
                params.append(target_id)

            rows = conn.execute(query, tuple(params)).fetchall()
            return [
                (
                    ReferenceRecord(
                        **{k: v for k, v in dict(row).items() if k != "file_path"}
                    ),
                    row["file_path"],
                )
                for row in rows
            ]
