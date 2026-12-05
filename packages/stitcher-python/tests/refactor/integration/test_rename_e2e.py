from stitcher.analysis.semantic import SemanticGraph
from stitcher.refactor.types import RefactorContext
from stitcher.common.transaction import TransactionManager, WriteFileOp
from stitcher.refactor.operations.rename_symbol import RenameSymbolOperation
from stitcher.workspace import Workspace
from stitcher.test_utils import WorkspaceFactory, create_populated_index


def test_rename_symbol_end_to_end(tmp_path):
    factory = WorkspaceFactory(tmp_path)
    project_root = (
        factory.with_pyproject(".")
        .with_source(
            "mypkg/core.py",
            "class OldHelper: pass\ndef old_func(): pass",
        )
        .with_source(
            "mypkg/app.py",
            "from .core import OldHelper, old_func\nh = OldHelper()\nold_func()",
        )
        .with_source("mypkg/__init__.py", "")
        .build()
    )

    core_path = project_root / "mypkg/core.py"
    app_path = project_root / "mypkg/app.py"

    index_store = create_populated_index(project_root)
    workspace = Workspace(root_path=project_root)
    graph = SemanticGraph(workspace=workspace, index_store=index_store)
    graph.load("mypkg")

    ctx = RefactorContext(workspace=workspace, graph=graph)
    from stitcher.refactor.migration import MigrationSpec
    from stitcher.refactor.engine.planner import Planner

    op = RenameSymbolOperation("mypkg.core.OldHelper", "mypkg.core.NewHelper")
    spec = MigrationSpec().add(op)
    file_ops = Planner().plan(spec, ctx)

    tm = TransactionManager(project_root)
    for op in file_ops:
        if isinstance(op, WriteFileOp):
            tm.add_write(op.path, op.content)
    tm.commit()

    assert "class NewHelper:" in core_path.read_text(encoding="utf-8")
    assert "from .core import NewHelper, old_func" in app_path.read_text(
        encoding="utf-8"
    )
