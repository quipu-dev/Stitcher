"""Derived relations shared by every map profile.

``file_imports`` and ``impact_files`` are computed from the same rows the map
already exports: they add no language knowledge, only the cross-table
arithmetic the contract defines.  Keeping the implementation here guarantees
that Python and TypeScript produce the same answer for the same graph.
"""

from __future__ import annotations

from collections import deque
from typing import Any, Dict, List, Sequence, Set, Tuple

IMPORT_EDGE_KINDS = ("imports", "reexports")


def _is_file_id(value: Any) -> bool:
    return isinstance(value, str) and value.startswith("file:")


def build_file_imports(
    symbols: Sequence[Dict[str, Any]],
    edges: Sequence[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """Project site-level import/reexport edges onto file pairs.

    An edge whose target is a module symbol is resolved through that symbol's
    ``file_id``.  Edges without a file target (external modules, unresolved
    imports) are dropped: they cannot take part in an intra-workspace impact
    walk.
    """
    symbol_files = {
        symbol["id"]: symbol["file_id"] for symbol in symbols if symbol.get("file_id")
    }
    seen: Set[Tuple[str, str]] = set()
    rows: List[Dict[str, Any]] = []
    for edge in edges:
        if edge.get("kind") not in IMPORT_EDGE_KINDS:
            continue
        source = edge.get("source")
        target = edge.get("target")
        if not _is_file_id(source):
            continue
        target_file = target if _is_file_id(target) else symbol_files.get(target)
        if not target_file or target_file == source:
            continue
        key = (source, target_file)
        if key in seen:
            continue
        seen.add(key)
        rows.append(
            {
                "source_file_id": source,
                "target_file_id": target_file,
                "kind": edge.get("kind"),
            }
        )
    rows.sort(key=lambda row: (row["source_file_id"], row["target_file_id"]))
    return rows


def build_impact_files(
    symbols: Sequence[Dict[str, Any]],
    references: Sequence[Dict[str, Any]],
    file_imports: Sequence[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """Materialize the impact table defined by the map contract.

    ``distance == 1`` marks a file that contains an internal reference to the
    symbol.  Larger distances follow the reverse direction of
    ``file_imports``: if ``A`` imports ``B`` and ``B`` is affected, ``A`` is
    affected at ``distance + 1``.  The walk is a conservative upper bound and
    does not claim symbol-level data-flow precision.
    """
    known_symbols = {
        symbol["id"] for symbol in symbols if symbol.get("kind") != "module"
    }
    direct: Dict[str, Set[str]] = {}
    for reference in references:
        if reference.get("resolution") != "internal":
            continue
        target = reference.get("target_id")
        source = reference.get("source_file_id")
        if target not in known_symbols or not _is_file_id(source):
            continue
        direct.setdefault(target, set()).add(source)

    importers: Dict[str, Set[str]] = {}
    for row in file_imports:
        importers.setdefault(row["target_file_id"], set()).add(row["source_file_id"])

    rows: List[Dict[str, Any]] = []
    for symbol_id in sorted(direct):
        distances: Dict[str, int] = {file_id: 1 for file_id in direct[symbol_id]}
        queue: deque[str] = deque(sorted(distances))
        while queue:
            current = queue.popleft()
            next_distance = distances[current] + 1
            for importer in sorted(importers.get(current, ())):
                if importer in distances:
                    continue
                distances[importer] = next_distance
                queue.append(importer)
        for file_id, distance in sorted(
            distances.items(), key=lambda item: (item[1], item[0])
        ):
            rows.append(
                {
                    "symbol_id": symbol_id,
                    "file_id": file_id,
                    "distance": distance,
                    "via": "reference" if distance == 1 else "import",
                }
            )
    return rows
