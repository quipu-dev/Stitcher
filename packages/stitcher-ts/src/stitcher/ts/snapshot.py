from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from stitcher.analysis.status.models import (
    FileInfo,
    ReferenceInfo,
    StatusSnapshot,
    SymbolInfo,
)
from stitcher.analysis.status.snapshot import _git_metadata, is_test_path


def _load(path: Path) -> Any:
    if not path.is_file():
        raise FileNotFoundError(f"Missing TS snapshot file: {path}")
    return json.loads(path.read_text("utf-8"))


def _path_of(item: Any, field: str, id_field: str) -> str:
    value = item.get(field)
    if value:
        return value
    file_id = item.get(id_field) or ""
    return file_id[5:] if file_id.startswith("file:") else file_id


def _line_range(item: Any) -> tuple[int, int]:
    range_ = item.get("range") or {}
    start = range_.get("start") or [item.get("lineno") or 0, 0]
    end = range_.get("end") or [item.get("end_lineno") or start[0], 0]
    return int(start[0] or 0), int(end[0] or 0)


def snapshot_from_dir(
    out_dir: Path,
    root: Path,
    include_tests: bool = False,
) -> StatusSnapshot:
    """Load a ``stitcher.ts.v1`` projection and normalize it."""
    raw_files = _load(out_dir / "files.json")
    raw_symbols = _load(out_dir / "symbols.json")
    raw_refs = _load(out_dir / "references.json")
    meta_path = out_dir / "meta.json"
    language = "typescript"
    if meta_path.is_file():
        meta = _load(meta_path)
        language = meta.get("language") or "typescript"

    test_paths = {
        item["path"] for item in raw_files if is_test_path(item["path"], "typescript")
    }
    test_reference_count = sum(
        1
        for item in raw_refs
        if _path_of(item, "source_file", "source_file_id") in test_paths
    )

    files: list[FileInfo] = []
    for item in raw_files:
        if not include_tests and item["path"] in test_paths:
            continue
        files.append(
            FileInfo(
                path=item["path"],
                language=language,
                bytes=int(item.get("bytes") or 0),
                lines=int(item.get("lines") or 0),
                is_test=item["path"] in test_paths,
            )
        )

    symbols: list[SymbolInfo] = []
    for item in raw_symbols:
        file_path = _path_of(item, "file", "file_id")
        if not include_tests and file_path in test_paths:
            continue
        name = item.get("name") or ""
        lineno, end_lineno = _line_range(item)
        symbols.append(
            SymbolInfo(
                id=item["id"],
                file=file_path,
                name=name,
                kind=item.get("kind") or "unknown",
                logical_path=item.get("logical_path"),
                canonical_fqn=item.get("canonical_fqn"),
                lineno=lineno,
                end_lineno=end_lineno,
                public=bool(item.get("exported")) and not name.startswith("_"),
                is_type_only=bool(item.get("is_type_only")),
            )
        )

    references: list[ReferenceInfo] = []
    asset_references = 0
    external_references = 0
    for item in raw_refs:
        source_file = _path_of(item, "source_file", "source_file_id")
        if not include_tests and source_file in test_paths:
            continue
        resolution = item.get("resolution")
        lineno, _ = _line_range(item)
        if resolution == "asset":
            asset_references += 1
        elif resolution == "external":
            external_references += 1
        references.append(
            ReferenceInfo(
                source_file=source_file,
                kind=item.get("kind") or "unknown",
                target_id=item.get("target_id"),
                target_file=item.get("target_file"),
                target_fqn=item.get("target_fqn"),
                lineno=lineno,
                edge_kind=(
                    "type"
                    if item.get("is_type_only") or item.get("kind") == "type"
                    else "value"
                ),
                resolution=resolution,
            )
        )

    git_commit, git_dirty = _git_metadata(root)
    return StatusSnapshot(
        root=str(root),
        language=language,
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
        asset_reference_count=asset_references,
        external_reference_count=external_references,
    )
