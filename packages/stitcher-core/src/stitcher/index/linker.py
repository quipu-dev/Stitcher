import logging
from pathlib import PurePosixPath
from typing import Dict, List, Optional, Tuple
from .db import DatabaseManager

log = logging.getLogger(__name__)


def _common_path_prefix(left: str, right: str) -> int:
    left_parts = PurePosixPath(left).parts
    right_parts = PurePosixPath(right).parts
    common = 0
    for a, b in zip(left_parts, right_parts):
        if a != b:
            break
        common += 1
    return common


class Linker:
    def __init__(self, db: DatabaseManager):
        self.db = db

    def link(self) -> None:
        """
        Resolves symbolic references and aliases by linking them to their definitions
        using Canonical FQNs (Fully Qualified Names).
        """
        with self.db.get_connection() as conn:
            # 1. Link References
            # Strategy: Match references.target_fqn -> symbols.canonical_fqn
            # We only attempt to link references that remain unresolved (target_id IS NULL).
            log.debug("Linking references...")
            cursor = conn.execute(
                """
                UPDATE "references"
                SET target_id = (
                    SELECT id
                    FROM symbols
                    WHERE symbols.canonical_fqn = "references".target_fqn
                    ORDER BY id
                    LIMIT 1
                )
                WHERE target_id IS NULL
                """
            )
            if cursor.rowcount > 0:
                log.debug(f"Linked {cursor.rowcount} references.")

            # References linked to an indexed symbol are internal by
            # construction. Remaining states are classified at map export time.
            conn.execute(
                """
                UPDATE "references"
                SET resolution = 'internal'
                WHERE target_id IS NOT NULL
                """
            )

            # 2. Link Aliases
            # Strategy: Match symbols.alias_target_fqn -> symbols.canonical_fqn
            # Only for symbols that are aliases (kind='alias') and unresolved.
            log.debug("Linking aliases...")
            cursor = conn.execute(
                """
                UPDATE symbols
                SET alias_target_id = (
                    SELECT id
                    FROM symbols AS s2
                    WHERE s2.canonical_fqn = symbols.alias_target_fqn
                    ORDER BY s2.id
                    LIMIT 1
                )
                WHERE kind = 'alias' 
                  AND alias_target_id IS NULL 
                  AND alias_target_fqn IS NOT NULL
                """
            )
            if cursor.rowcount > 0:
                log.debug(f"Linked {cursor.rowcount} aliases.")

            # 3. Link scope bindings to definitions.
            log.debug("Linking scope bindings...")
            cursor = conn.execute(
                """
                UPDATE scope_bindings
                SET target_id = (
                    SELECT id
                    FROM symbols
                    WHERE symbols.canonical_fqn = scope_bindings.target_fqn
                    ORDER BY symbols.id
                    LIMIT 1
                )
                WHERE target_id IS NULL
                  AND target_fqn IS NOT NULL
                """
            )
            if cursor.rowcount > 0:
                log.debug(f"Linked {cursor.rowcount} scope bindings.")

            self._resolve_ambiguous_targets(conn)
            self._follow_aliases(conn)
            self._resolve_alias_prefixes(conn)
            conn.execute(
                """
                UPDATE "references"
                SET resolution = 'internal'
                WHERE target_id IS NOT NULL
                """
            )

    def _resolve_ambiguous_targets(self, conn) -> None:
        """Prefer a target from the source file's own package tree.

        Multiple distributions may contribute the same top-level package
        (``shared_pkg`` x18).  A global ``ORDER BY id`` silently picks one and
        makes that file look like the project hub.  Use the longest common
        workspace path prefix as a deterministic, contextual tie-break.
        """
        duplicates = conn.execute(
            """
            SELECT canonical_fqn
            FROM symbols
            WHERE canonical_fqn IS NOT NULL
            GROUP BY canonical_fqn
            HAVING COUNT(*) > 1
            """
        ).fetchall()
        for row in duplicates:
            fqn = row["canonical_fqn"]
            candidates = conn.execute(
                """
                SELECT s.id, f.path
                FROM symbols s
                JOIN files f ON f.id = s.file_id
                WHERE s.canonical_fqn = ?
                ORDER BY f.path, s.id
                """,
                (fqn,),
            ).fetchall()
            if not candidates:
                continue
            refs = conn.execute(
                """
                SELECT r.id, f.path
                FROM "references" r
                JOIN files f ON f.id = r.source_file_id
                WHERE r.target_fqn = ?
                """,
                (fqn,),
            ).fetchall()
            for ref in refs:
                best = min(
                    candidates,
                    key=lambda candidate: (
                        -_common_path_prefix(ref["path"], candidate["path"]),
                        len(candidate["path"]),
                        candidate["id"],
                    ),
                )
                conn.execute(
                    'UPDATE "references" SET target_id = ? WHERE id = ?',
                    (best["id"], ref["id"]),
                )

    def _follow_aliases(self, conn) -> None:
        """Point references through re-export aliases to the definition."""
        for _ in range(8):
            cursor = conn.execute(
                """
                UPDATE "references"
                SET target_id = (
                    SELECT s.alias_target_id
                    FROM symbols s
                    WHERE s.id = "references".target_id
                )
                WHERE target_id IN (
                    SELECT id FROM symbols
                    WHERE kind = 'alias' AND alias_target_id IS NOT NULL
                )
                """
            )
            if cursor.rowcount == 0:
                break
        for _ in range(8):
            cursor = conn.execute(
                """
                UPDATE symbols
                SET alias_target_id = (
                    SELECT s2.alias_target_id
                    FROM symbols s2
                    WHERE s2.id = symbols.alias_target_id
                )
                WHERE alias_target_id IN (
                    SELECT id FROM symbols
                    WHERE kind = 'alias' AND alias_target_id IS NOT NULL
                )
                """
            )
            if cursor.rowcount == 0:
                break

    def _resolve_alias_prefixes(self, conn) -> None:
        """Resolve ``ReExported.attr`` through one alias hop.

        A reference like ``pkg.reexported.Port.Input`` names a member of
        a re-exported class.  The alias exists for ``...Port`` but not for the
        member, so exact linking cannot find it.
        """
        rows = conn.execute(
            """
            SELECT id, canonical_fqn, alias_target_fqn, kind
            FROM symbols
            WHERE canonical_fqn IS NOT NULL
            """
        ).fetchall()
        by_fqn: Dict[str, List[Tuple[str, Optional[str], str]]] = {}
        for row in rows:
            by_fqn.setdefault(row["canonical_fqn"], []).append(
                (row["id"], row["alias_target_fqn"], row["kind"])
            )
        unresolved = conn.execute(
            """
            SELECT id, target_fqn
            FROM "references"
            WHERE target_id IS NULL AND target_fqn IS NOT NULL
            """
        ).fetchall()
        updates: List[Tuple[str, int]] = []
        for ref in unresolved:
            target_fqn = ref["target_fqn"]
            parts = target_fqn.split(".")
            for index in range(len(parts) - 1, 0, -1):
                prefix = ".".join(parts[:index])
                entries = by_fqn.get(prefix)
                if not entries:
                    continue
                suffix = ".".join(parts[index:])
                for symbol_id, alias_target, kind in entries:
                    if kind != "alias" or not alias_target:
                        continue
                    candidate_fqn = (
                        f"{alias_target}.{suffix}" if suffix else alias_target
                    )
                    candidates = by_fqn.get(candidate_fqn)
                    if candidates:
                        updates.append((candidates[0][0], ref["id"]))
                        break
                break
        if updates:
            conn.executemany(
                'UPDATE "references" SET target_id = ? WHERE id = ?', updates
            )
            log.debug(f"Resolved {len(updates)} references through aliases.")
