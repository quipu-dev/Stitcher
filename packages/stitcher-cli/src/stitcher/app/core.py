from pathlib import Path
from typing import Dict, Optional, Tuple

from stitcher.spec import URIGeneratorProtocol
from .runners.index import IndexRunner
from stitcher.index.db import DatabaseManager
from stitcher.index.store import IndexStore
from stitcher.index.indexer import FileIndexer
from stitcher.lang.python import PythonAdapter, PythonURIGenerator
from stitcher.workspace import Workspace
from stitcher.analysis.map import MapExporter, MapManifest


class StitcherApp:
    """Composition root for indexing, status and map export."""

    def __init__(self, root_path: Path):
        self.root_path = root_path
        self.workspace = Workspace(root_path)
        self.uri_generator: URIGeneratorProtocol = PythonURIGenerator()

        index_db_path = root_path / ".stitcher" / "index" / "index.db"
        self.db_manager = DatabaseManager(index_db_path)
        self.db_manager.initialize()
        self.index_store = IndexStore(self.db_manager)
        self.file_indexer = FileIndexer(root_path, self.index_store)
        self.file_indexer.register_adapter(
            ".py",
            PythonAdapter(
                root_path,
                self.workspace.get_search_paths(),
                uri_generator=self.uri_generator,
            ),
        )

        self.index_runner = IndexRunner(self.db_manager, self.file_indexer)

    def ensure_index_fresh(self) -> Dict:
        with self.db_manager.session():
            return self.index_runner.run_build(self.workspace)

    def run_index_build(self) -> bool:
        stats = self.index_runner.run_build(self.workspace)
        return stats.get("success", False)

    def run_map_export(
        self,
        out_dir: Optional[Path] = None,
        output_format: str = "both",
    ) -> Tuple[Path, MapManifest]:
        """Export the semantic index as a versioned stitcher.map.v1 map."""
        self.ensure_index_fresh()
        target = out_dir if out_dir is not None else self.root_path / ".stitcher" / "map"
        target = target.expanduser()
        if not target.is_absolute():
            target = self.root_path / target
        exporter = MapExporter(
            root=self.root_path,
            db=self.db_manager,
            search_paths=self.workspace.get_search_paths(),
            internal_packages=set(self.workspace.import_to_source_dirs.keys()),
        )
        manifest = exporter.export(target, output_format)
        return target, manifest
