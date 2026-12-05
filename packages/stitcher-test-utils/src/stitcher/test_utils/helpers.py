from pathlib import Path

from stitcher.workspace import Workspace
from stitcher.index.db import DatabaseManager
from stitcher.index.store import IndexStore
from stitcher.index.indexer import FileIndexer
from stitcher.lang.python.adapter import PythonAdapter
from stitcher.lang.python.uri import PythonURIGenerator


def create_populated_index(root_path: Path) -> IndexStore:
    """Creates a temporary IndexStore and performs a full scan."""
    db_path = root_path / ".stitcher" / "index" / "index.db"

    db_manager = DatabaseManager(db_path)
    db_manager.initialize()
    store = IndexStore(db_manager)

    workspace = Workspace(root_path)
    search_paths = workspace.get_search_paths()
    files_to_index = workspace.discover_files()

    indexer = FileIndexer(root_path, store)
    uri_generator = PythonURIGenerator()
    indexer.register_adapter(
        ".py", PythonAdapter(root_path, search_paths, uri_generator=uri_generator)
    )
    indexer.index_files(files_to_index)

    return store
