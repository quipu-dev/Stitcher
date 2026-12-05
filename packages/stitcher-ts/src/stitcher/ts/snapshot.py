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


def snapshot_from_dir(
    out_dir: Path,
    root: Path,
    include_tests: bool = False,
) -> StatusSnapshot:
    """Load a ``stitcher.ts.v1`` projection and normalize it."""
    raw_files = _load(out_dir / "files.json")
    raw_symbols = _load(out_dir / "symbols.json")
    raw_refs = _load(out_dir / "references.json")

    test_paths = {
        item["path"] for item in raw_files if is_test_path(item["path"], "typescript")
    }
    test_reference_count = sum(
        1 for item in raw_refs if item.get("source_file") in test_paths
    )

    files: list[FileInfo] = []
    for item in raw_files:
        if not include_tests and item["path"] in test_paths:
            continue
        files.append(
            FileInfo(
                path=item["path"],
                language="typescript",
                bytes=int(item.get("bytes") or 0),
                lines=int(item.get("lines") or 0),
                is_test=item["path"] in test_paths,
            )
        )

    symbols: list[SymbolInfo] = []
    for item in raw_symbols:
        if not include_tests and item.get("file") in test_paths:
            continue
        name = item.get("name") or ""
        symbols.append(
            SymbolInfo(
                id=item["id"],
                file=item["file"],
                name=name,
                kind=item.get("kind") or "unknown",
                logical_path=item.get("logical_path"),
                canonical_fqn=item.get("canonical_fqn"),
                lineno=int(item.get("lineno") or 0),
                end_lineno=int(item.get("end_lineno") or 0),
                public=bool(item.get("exported")) and not name.startswith("_"),
                is_type_only=bool(item.get("is_type_only")),
            )
        )

    references: list[ReferenceInfo] = []
    asset_references = 0
    external_references = 0
    for item in raw_refs:
        if not include_tests and item.get("source_file") in test_paths:
            continue
        resolution = item.get("resolution")
        if resolution == "asset":
            asset_references += 1
        elif resolution == "external":
            external_references += 1
        references.append(
            ReferenceInfo(
                source_file=item["source_file"],
                kind=item.get("kind") or "unknown",
                target_id=item.get("target_id"),
                target_file=item.get("target_file"),
                target_fqn=item.get("target_fqn"),
                lineno=int(item.get("lineno") or 0),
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
        asset_reference_count=asset_references,
        external_reference_count=external_references,
    )
