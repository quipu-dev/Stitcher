from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

from .models import FileInfo, ReferenceInfo, StatusSnapshot, SymbolInfo


CODE_SUFFIXES = {
    "python": (".py",),
    "typescript": (".ts", ".tsx", ".mts", ".cts", ".js", ".jsx"),
}


def is_test_path(path: str, language: str) -> bool:
    normalized = path.replace("\\", "/")
    parts = normalized.split("/")
    name = parts[-1]

    if language == "python":
        return (
            "tests" in parts
            or "test" in parts
            or name.startswith("test_")
            or name.endswith("_test.py")
            or name == "conftest.py"
        )

    return (
        "__tests__" in parts
        or ".test." in normalized
        or ".spec." in normalized
        or name.endswith((".test.ts", ".test.tsx", ".spec.ts", ".spec.tsx"))
    )


def _git_metadata(root: Path) -> tuple[str | None, bool | None]:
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


def _line_count(path: Path) -> int:
    try:
        return len(path.read_text(encoding="utf-8", errors="ignore").splitlines())
    except OSError:
        return 0


def _is_code_file(path: str, language: str) -> bool:
    return path.endswith(CODE_SUFFIXES[language])


def _python_public(name: str, kind: str) -> bool:
    return not name.startswith("_") and kind not in {"module", "alias"}


def snapshot_from_index(
    store: Any,
    root: Path,
    include_tests: bool = False,
) -> StatusSnapshot:
    """Project the Python index into a read-only status snapshot."""
    with store.db.get_connection() as conn:
        file_rows = conn.execute(
            "SELECT id, path, last_size FROM files ORDER BY path"
        ).fetchall()
        symbol_rows = conn.execute(
            """
            SELECT s.id, s.name, s.kind, s.logical_path, s.canonical_fqn,
                   s.lineno, s.end_lineno, f.path AS file_path
            FROM symbols s
            JOIN files f ON f.id = s.file_id
            ORDER BY f.path, s.lineno, s.name
            """
        ).fetchall()
        reference_rows = conn.execute(
            """
            SELECT r.kind, r.target_id, r.target_fqn, r.lineno,
                   sf.path AS source_file,
                   tf.path AS target_file,
                   tf.id AS target_file_id
            FROM "references" r
            JOIN files sf ON sf.id = r.source_file_id
            LEFT JOIN symbols ts ON ts.id = r.target_id
            LEFT JOIN files tf ON tf.id = ts.file_id
            ORDER BY sf.path, r.lineno
            """
        ).fetchall()

    all_code_files = [
        row for row in file_rows if _is_code_file(row["path"], "python")
    ]
    all_code_symbols = [
        row for row in symbol_rows if _is_code_file(row["file_path"], "python")
    ]
    all_code_refs = [
        row for row in reference_rows if _is_code_file(row["source_file"], "python")
    ]

    test_paths = {
        row["path"]
        for row in all_code_files
        if is_test_path(row["path"], "python")
    }
    test_reference_count = sum(
        1 for row in all_code_refs if row["source_file"] in test_paths
    )

    files: list[FileInfo] = []
    for row in all_code_files:
        path = row["path"]
        is_test = path in test_paths
        if not include_tests and is_test:
            continue
        files.append(
            FileInfo(
                path=path,
                language="python",
                bytes=int(row["last_size"] or 0),
                lines=_line_count(root / path),
                is_test=is_test,
            )
        )

    symbols: list[SymbolInfo] = []
    for row in all_code_symbols:
        path = row["file_path"]
        is_test = path in test_paths
        if not include_tests and is_test:
            continue
        name = row["name"] or ""
        kind = row["kind"] or "unknown"
        symbols.append(
            SymbolInfo(
                id=row["id"],
                file=path,
                name=name,
                kind=kind,
                logical_path=row["logical_path"],
                canonical_fqn=row["canonical_fqn"],
                lineno=int(row["lineno"] or 0),
                end_lineno=int(row["end_lineno"] or 0),
                public=_python_public(name, kind),
            )
        )

    references: list[ReferenceInfo] = []
    for row in all_code_refs:
        path = row["source_file"]
        is_test = path in test_paths
        if not include_tests and is_test:
            continue
        kind = row["kind"] or "unknown"
        references.append(
            ReferenceInfo(
                source_file=path,
                kind=kind,
                target_id=row["target_id"],
                target_file=row["target_file"],
                target_fqn=row["target_fqn"],
                lineno=int(row["lineno"] or 0),
                edge_kind="type" if kind in {"annotation", "type"} else "value",
            )
        )

    git_commit, git_dirty = _git_metadata(root)
    return StatusSnapshot(
        root=str(root),
        language="python",
        files=files,
        symbols=symbols,
        references=references,
        type_split=any(r.edge_kind == "type" for r in references),
        git_commit=git_commit,
        git_dirty=git_dirty,
        all_file_count=len(all_code_files),
        all_reference_count=len(all_code_refs),
        test_file_count=len(test_paths),
        test_reference_count=test_reference_count,
    )


def snapshot_from_ts_dir(
    out_dir: Path,
    root: Path,
    include_tests: bool = False,
) -> StatusSnapshot:
    """Load a T0-style TypeScript projection and normalize it."""
    files_path = out_dir / "files.json"
    symbols_path = out_dir / "symbols.json"
    references_path = out_dir / "references.json"
    for path in (files_path, symbols_path, references_path):
        if not path.exists():
            raise FileNotFoundError(f"Missing TS snapshot file: {path}")

    raw_files: list[dict[str, Any]] = json.loads(files_path.read_text("utf-8"))
    raw_symbols: list[dict[str, Any]] = json.loads(symbols_path.read_text("utf-8"))
    raw_refs: list[dict[str, Any]] = json.loads(references_path.read_text("utf-8"))

    test_paths = {
        f["path"] for f in raw_files if is_test_path(f["path"], "typescript")
    }
    test_reference_count = sum(
        1 for r in raw_refs if r.get("source_file") in test_paths
    )

    files: list[FileInfo] = []
    for f in raw_files:
        if not include_tests and f["path"] in test_paths:
            continue
        files.append(
            FileInfo(
                path=f["path"],
                language="typescript",
                bytes=int(f.get("bytes") or 0),
                lines=int(f.get("lines") or 0),
                is_test=f["path"] in test_paths,
            )
        )

    symbols: list[SymbolInfo] = []
    for s in raw_symbols:
        if not include_tests and s.get("file") in test_paths:
            continue
        symbols.append(
            SymbolInfo(
                id=s["id"],
                file=s["file"],
                name=s.get("name") or "",
                kind=s.get("kind") or "unknown",
                logical_path=s.get("logical_path"),
                canonical_fqn=s.get("canonical_fqn"),
                lineno=int(s.get("lineno") or 0),
                end_lineno=int(s.get("end_lineno") or 0),
                public=bool(s.get("exported")) and not (s.get("name") or "").startswith("_"),
                is_type_only=bool(s.get("is_type_only")),
            )
        )

    references: list[ReferenceInfo] = []
    for r in raw_refs:
        if not include_tests and r.get("source_file") in test_paths:
            continue
        references.append(
            ReferenceInfo(
                source_file=r["source_file"],
                kind=r.get("kind") or "unknown",
                target_id=r.get("target_id"),
                target_file=r.get("target_file"),
                target_fqn=r.get("target_fqn"),
                lineno=int(r.get("lineno") or 0),
                edge_kind=(
                    "type"
                    if r.get("is_type_only") or r.get("kind") == "type"
                    else "value"
                ),
            )
        )

    git_commit, git_dirty = _git_metadata(root)
    return StatusSnapshot(
        root=str(root),
        language="typescript",
        files=files,
        symbols=symbols,
        references=references,
        type_split=True,
        git_commit=git_commit,
        git_dirty=git_dirty,
        all_file_count=len(raw_files),
        all_reference_count=len(raw_refs),
        test_file_count=len(test_paths),
        test_reference_count=test_reference_count,
    )
