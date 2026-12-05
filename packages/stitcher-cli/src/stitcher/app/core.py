from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple, Any

from stitcher.spec import (
    EditPlan,
    PlanError,
    PlanOperation,
    URIGeneratorProtocol,
)
from stitcher.workspace import load_config_from_path, StitcherConfig
from .runners.index import IndexRunner
from .runners.refactor import RefactorRunner
from stitcher.index.db import DatabaseManager
from stitcher.index.store import IndexStore
from stitcher.index.indexer import FileIndexer
from stitcher.lang.python import PythonAdapter
from stitcher.workspace import Workspace
from stitcher.lang.python import PythonURIGenerator
from stitcher.analysis.map import MapExporter, MapManifest
from stitcher.refactor.types import RefactorContext
from stitcher.refactor.engine import SemanticGraph
from stitcher.refactor.planning import PlanResolver
from stitcher.refactor.emission import ScaffoldEmitter


class StitcherApp:
    """Composition root for indexing, status, and refactoring."""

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
        self.refactor_runner = RefactorRunner(
            root_path, self.index_store, self.file_indexer, self.uri_generator
        )

    def _load_configs(self) -> Tuple[List[StitcherConfig], Optional[str]]:
        return load_config_from_path(self.root_path)

    def ensure_index_fresh(self) -> Dict[str, Any]:
        with self.db_manager.session():
            return self.index_runner.run_build(self.workspace)

    def _build_refactor_context(self, config: StitcherConfig) -> RefactorContext:
        workspace = Workspace(self.root_path, config)
        self.file_indexer.register_adapter(
            ".py",
            PythonAdapter(
                self.root_path,
                workspace.get_search_paths(),
                uri_generator=self.uri_generator,
            ),
        )
        self.file_indexer.index_files(workspace.discover_files())

        graph = SemanticGraph(workspace, self.index_store)
        graph.load_from_workspace()
        return RefactorContext(workspace=workspace, graph=graph)

    def run_refactor_apply(
        self,
        migration_script: Path,
        dry_run: bool = False,
        confirm_callback: Optional[Callable[[int], bool]] = None,
    ) -> bool:
        self.ensure_index_fresh()
        configs, _ = self._load_configs()
        config = configs[0] if configs else StitcherConfig()

        with self.db_manager.session():
            return self.refactor_runner.run_apply(
                migration_script, config, dry_run, confirm_callback
            )

    def run_plan(self, operations: List[PlanOperation]) -> EditPlan:
        """Resolve operations into a frozen EditPlan without writing files."""
        self.ensure_index_fresh()
        configs, _ = self._load_configs()
        if not configs:
            raise PlanError("no Stitcher configuration found")
        with self.db_manager.session():
            context = self._build_refactor_context(configs[0])
            return PlanResolver(context).resolve(operations)

    def run_scaffold(
        self,
        plan_path: Path,
        out_dir: Optional[Path] = None,
        name: Optional[str] = None,
    ) -> Path:
        """Emit an independent script directory for an existing plan."""
        plan = EditPlan.load(plan_path)
        emitter = ScaffoldEmitter(plan)
        if out_dir is None:
            target = emitter.default_directory(self.root_path, name=name)
        else:
            target = out_dir.expanduser()
            if not target.is_absolute():
                target = self.root_path / target
        emitter.emit(target, workspace_root=self.root_path)
        return target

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
