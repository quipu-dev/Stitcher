from __future__ import annotations

from pathlib import Path
from typing import Any

from stitcher.index.db import DatabaseManager
from stitcher.index.store import IndexStore
from stitcher.workspace.utils import find_workspace_root

from .metrics import analyze
from .models import StatusReport, StatusSnapshot
from .snapshot import snapshot_from_index


class StatusReader:
    """Read-only access to an existing Stitcher index.

    The index itself is built by the CLI (`stitcher index build`) or by the
    application layer. This class never writes to the database.
    """

    def __init__(self, root: Path, store: Any):
        self.root = root
        self.store = store

    @classmethod
    def open(cls, root: Path | None = None) -> "StatusReader":
        root_path = find_workspace_root(root or Path.cwd()).resolve()
        db_path = root_path / ".stitcher" / "index" / "index.db"
        if not db_path.is_file():
            raise FileNotFoundError(
                f"索引不存在：{db_path}。请先运行 `stitcher index build`。"
            )
        return cls(root_path, IndexStore(DatabaseManager(db_path)))

    def snapshot(self, include_tests: bool = False) -> StatusSnapshot:
        return snapshot_from_index(self.store, self.root, include_tests)

    def report(self, include_tests: bool = False) -> StatusReport:
        return analyze(self.snapshot(include_tests))
