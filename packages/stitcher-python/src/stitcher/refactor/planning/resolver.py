"""Resolve refactoring operations into a frozen :class:`EditPlan`.

This module is the only place that turns a high-level request (rename a symbol,
move a file) into concrete edit sites.  It reuses the existing intent
collectors and :class:`~stitcher.analysis.semantic.SemanticGraph`, so the
resolution rules stay identical to ``stitcher refactor apply``.
"""

from __future__ import annotations

import subprocess
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple
from zoneinfo import ZoneInfo

from stitcher.refactor.intent import MoveFileIntent, RenameIntent, ScaffoldIntent
from stitcher.refactor.migration import MigrationSpec
from stitcher.refactor.operations.move_file import MoveFileOperation
from stitcher.refactor.operations.rename_symbol import RenameSymbolOperation
from stitcher.refactor.types import RefactorContext
from stitcher.spec import (
    PLAN_SCHEMA_VERSION,
    TOOL_VERSION,
    EditPlan,
    PlanError,
    PlanFile,
    PlanMove,
    PlanOperation,
    PlanScaffold,
    PlanSite,
    ReferenceType,
    hash_file,
)



def _git_metadata(root: Path) -> Tuple[Optional[str], Optional[bool]]:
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


def _slice_text(lines: List[str], start: Tuple[int, int], end: Tuple[int, int]) -> str:
    start_line, start_col = start
    end_line, end_col = end
    if start_line < 1 or end_line < start_line:
        return ""
    if start_line == end_line:
        return lines[start_line - 1][start_col:end_col]
    parts = [lines[start_line - 1][start_col:]]
    parts.extend(lines[start_line : end_line - 1])
    parts.append(lines[end_line - 1][:end_col])
    return "\n".join(parts)


class PlanResolver:
    """Turn a list of operations into an :class:`EditPlan`."""

    def __init__(self, ctx: RefactorContext, tool_version: str = TOOL_VERSION):
        self.ctx = ctx
        self.tool_version = tool_version
        self._root = ctx.workspace.root_path
        self._texts: Dict[str, str] = {}
        self._hashes: Dict[str, str] = {}

    def resolve(self, operations: Sequence[PlanOperation]) -> EditPlan:
        if not operations:
            raise PlanError("at least one operation is required")
        for operation in operations:
            operation.validate()

        intents = self._collect_intents(operations)
        rename_map = self._rename_map(intents)
        sites = self._collect_sites(rename_map)
        moves = self._collect_moves(intents)
        scaffolds = self._collect_scaffolds(intents)

        user_renames = [
            operation.old
            for operation in operations
            if operation.op == "rename_symbol" and operation.old
        ]
        resolved = {site.old for site in sites}
        for fqn in user_renames:
            if fqn not in resolved:
                raise PlanError(
                    f"no resolved sites for {fqn!r}; "
                    "run `stitcher index build` and check the FQN"
                )

        touched = {site.file for site in sites}
        touched.update(move.src for move in moves)
        files = [
            PlanFile(path=path, content_hash=self._hash(path))
            for path in sorted(touched)
        ]

        git_commit, git_dirty = _git_metadata(self._root)
        workspace_name = self._root.name or "."
        plan = EditPlan(
            version=PLAN_SCHEMA_VERSION,
            tool_version=self.tool_version,
            generated_at=datetime.now(ZoneInfo("Asia/Shanghai")).isoformat(
                timespec="seconds"
            ),
            workspace=workspace_name,
            git_commit=git_commit,
            git_dirty=git_dirty,
            operations=list(operations),
            renames=dict(sorted(rename_map.items())),
            files=files,
            moves=sorted(moves, key=lambda item: item.src),
            scaffolds=sorted(scaffolds, key=lambda item: item.path),
            sites=sorted(
                sites, key=lambda site: (site.file, site.start, site.end, site.old)
            ),
        )
        plan.validate()
        return plan

    # -- intent collection -------------------------------------------------

    def _collect_intents(self, operations: Sequence[PlanOperation]):
        spec = MigrationSpec()
        for operation in operations:
            if operation.op == "move_file":
                spec.add(
                    MoveFileOperation(
                        Path(operation.src or ""), Path(operation.dst or "")
                    )
                )
            elif operation.op == "rename_symbol":
                spec.add(
                    RenameSymbolOperation(operation.old or "", operation.new or "")
                )
            else:  # pragma: no cover - validate() already rejects this
                raise PlanError(f"unknown operation: {operation.op!r}")

        intents = []
        try:
            for refactor_operation in spec.operations:
                intents.extend(refactor_operation.collect_intents(self.ctx))
        except (ValueError, FileNotFoundError) as exc:
            raise PlanError(str(exc)) from exc
        return intents

    @staticmethod
    def _rename_map(intents) -> Dict[str, str]:
        rename_map: Dict[str, str] = {}
        for intent in intents:
            if isinstance(intent, RenameIntent):
                rename_map[intent.old_fqn] = intent.new_fqn
        return rename_map

    # -- sites -------------------------------------------------------------

    def _collect_sites(self, rename_map: Dict[str, str]) -> List[PlanSite]:
        sites: Dict[Tuple[str, int, int, int, int], PlanSite] = {}
        for old_fqn, new_fqn in rename_map.items():
            definition = self.ctx.graph.index_store.find_symbol_by_fqn(old_fqn)
            definition_key: Optional[Tuple[str, int, int]] = None
            if definition is not None:
                symbol, path = definition
                definition_key = (
                    Path(path).as_posix(),
                    int(symbol.lineno or 0),
                    int(symbol.col_offset or 0),
                )

            short_name = old_fqn.rsplit(".", 1)[-1]
            for usage in self.ctx.graph.find_usages(old_fqn):
                relative = self._relative(usage.file_path)
                start = (int(usage.lineno), int(usage.col_offset))
                end = (int(usage.end_lineno), int(usage.end_col_offset))
                if start == end:
                    # The index stores a degenerate location for the symbol
                    # record itself; the name node is registered separately by
                    # the usage visitor below.
                    continue

                old_text = _slice_text(self._lines(relative), start, end)
                if usage.ref_type is ReferenceType.IMPORT_PATH:
                    kind = "import"
                elif (
                    definition_key is not None
                    and (relative, start[0]) == definition_key[:2]
                    and old_text == short_name
                ):
                    kind = "definition"
                else:
                    kind = "reference"

                site = PlanSite(
                    file=relative,
                    start=start,
                    end=end,
                    kind=kind,
                    old=old_fqn,
                    new=new_fqn,
                    old_text=old_text,
                    content_hash=self._hash(relative),
                )
                key = (relative, start[0], start[1], end[0], end[1])
                existing = sites.get(key)
                if existing is not None and existing.old != old_fqn:
                    # Two renames can describe the same token (for example a
                    # module and one of its members). Keep the most specific.
                    if len(old_fqn) <= len(existing.old):
                        continue
                sites[key] = site
        return list(sites.values())

    # -- filesystem intents ------------------------------------------------

    def _collect_moves(self, intents) -> List[PlanMove]:
        moves: Dict[str, PlanMove] = {}
        for intent in intents:
            if not isinstance(intent, MoveFileIntent):
                continue
            src = self._relative(intent.src_path)
            dst = self._relative(intent.dest_path)
            if dst in moves:
                continue
            if (self._root / dst).exists():
                raise PlanError(f"move destination already exists: {dst}")
            moves[dst] = PlanMove(src=src, dst=dst, content_hash=self._hash(src))
        return list(moves.values())

    def _collect_scaffolds(self, intents) -> List[PlanScaffold]:
        scaffolds: Dict[str, PlanScaffold] = {}
        for intent in intents:
            if not isinstance(intent, ScaffoldIntent):
                continue
            path = self._relative(intent.path)
            if (self._root / path).exists():
                continue
            scaffolds[path] = PlanScaffold(path=path, content=intent.content)
        return list(scaffolds.values())

    # -- helpers -----------------------------------------------------------

    def _relative(self, path: Path) -> str:
        try:
            return path.resolve().relative_to(self._root).as_posix()
        except ValueError as exc:
            raise PlanError(f"path escapes the workspace: {path}") from exc

    def _text(self, relative: str) -> str:
        if relative not in self._texts:
            try:
                self._texts[relative] = (self._root / relative).read_text(
                    encoding="utf-8"
                )
            except OSError as exc:
                raise PlanError(f"cannot read {relative}: {exc}") from exc
        return self._texts[relative]

    def _lines(self, relative: str) -> List[str]:
        return self._text(relative).splitlines()

    def _hash(self, relative: str) -> str:
        if relative not in self._hashes:
            try:
                self._hashes[relative] = hash_file(self._root / relative)
            except OSError as exc:
                raise PlanError(f"cannot hash {relative}: {exc}") from exc
        return self._hashes[relative]


__all__ = ["PlanResolver"]
