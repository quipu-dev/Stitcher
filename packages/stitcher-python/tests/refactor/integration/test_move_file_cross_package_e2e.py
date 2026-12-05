from stitcher.refactor.types import RefactorContext
from stitcher.analysis.semantic import SemanticGraph
from stitcher.common.transaction import (
    TransactionManager,
    MoveFileOp,
    WriteFileOp,
)
from stitcher.refactor.operations.move_file import MoveFileOperation
from stitcher.workspace import Workspace
from stitcher.test_utils import WorkspaceFactory, create_populated_index


def test_move_file_across_packages_updates_imports(tmp_path):
    factory = WorkspaceFactory(tmp_path)
    project_root = (
        factory.with_pyproject("packages/pkg-a")
        .with_source("packages/pkg-a/src/pkga/__init__.py", "")
        .with_source("packages/pkg-a/src/pkga/core.py", "class SharedClass: pass")
        .with_pyproject("packages/pkg-b")
        .with_source("packages/pkg-b/src/pkgb/__init__.py", "")
        .with_source(
            "packages/pkg-b/src/pkgb/app.py",
            "from pkga.core import SharedClass\n\ninstance = SharedClass()",
        )
        .build()
    )

    src_path = project_root / "packages/pkg-a/src/pkga/core.py"
    dest_path = project_root / "packages/pkg-b/src/pkgb/core.py"
    consumer_path = project_root / "packages/pkg-b/src/pkgb/app.py"

    index_store = create_populated_index(project_root)
    workspace = Workspace(root_path=project_root)
    graph = SemanticGraph(workspace=workspace, index_store=index_store)
    graph.load("pkga")
    graph.load("pkgb")

    ctx = RefactorContext(workspace=workspace, graph=graph)
    from stitcher.refactor.migration import MigrationSpec
    from stitcher.refactor.engine.planner import Planner

    op = MoveFileOperation(src_path, dest_path)
    spec = MigrationSpec().add(op)
    file_ops = Planner().plan(spec, ctx)

    tm = TransactionManager(project_root)
    for fop in file_ops:
        if isinstance(fop, MoveFileOp):
            tm.add_move(fop.path, fop.dest)
        elif isinstance(fop, WriteFileOp):
            tm.add_write(fop.path, fop.content)
    tm.commit()

    assert not src_path.exists()
    assert dest_path.exists()
    assert "from pkgb.core import SharedClass" in consumer_path.read_text()
