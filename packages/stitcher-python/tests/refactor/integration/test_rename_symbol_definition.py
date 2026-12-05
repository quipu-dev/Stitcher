from stitcher.analysis.semantic import SemanticGraph
from stitcher.refactor.types import RefactorContext
from stitcher.common.transaction import TransactionManager, WriteFileOp
from stitcher.refactor.operations.rename_symbol import RenameSymbolOperation
from stitcher.workspace import Workspace
from stitcher.test_utils import WorkspaceFactory, create_populated_index


def _apply_rename(project_root, old_fqn: str, new_fqn: str):
    index_store = create_populated_index(project_root)
    workspace = Workspace(root_path=project_root)
    graph = SemanticGraph(workspace=workspace, index_store=index_store)
    graph.load("mypkg")
    ctx = RefactorContext(workspace=workspace, graph=graph)

    from stitcher.refactor.migration import MigrationSpec
    from stitcher.refactor.engine.planner import Planner

    op = RenameSymbolOperation(old_fqn, new_fqn)
    file_ops = Planner().plan(MigrationSpec().add(op), ctx)

    tm = TransactionManager(project_root)
    for fop in file_ops:
        if isinstance(fop, WriteFileOp):
            tm.add_write(fop.path, fop.content)
    tm.commit()


def test_rename_operation_renames_definition_and_import_usage(tmp_path):
    factory = WorkspaceFactory(tmp_path)
    project_root = (
        factory.with_pyproject(".")
        .with_source("mypkg/__init__.py", "")
        .with_source("mypkg/core.py", "class OldName: pass")
        .with_source(
            "mypkg/app.py", "from mypkg.core import OldName\n\ninstance = OldName()"
        )
        .build()
    )

    _apply_rename(project_root, "mypkg.core.OldName", "mypkg.core.NewName")

    assert "class NewName: pass" in (project_root / "mypkg/core.py").read_text()
    app = (project_root / "mypkg/app.py").read_text()
    assert "from mypkg.core import NewName" in app
    assert "instance = NewName()" in app


def test_rename_operation_renames_relative_import_definition(tmp_path):
    factory = WorkspaceFactory(tmp_path)
    project_root = (
        factory.with_pyproject(".")
        .with_source("common/__init__.py", "from .messaging.bus import MessageBus")
        .with_source("common/messaging/bus.py", "class MessageBus: pass")
        .build()
    )

    index_store = create_populated_index(project_root)
    workspace = Workspace(root_path=project_root)
    graph = SemanticGraph(workspace=workspace, index_store=index_store)
    graph.load("common")
    ctx = RefactorContext(workspace=workspace, graph=graph)

    from stitcher.refactor.migration import MigrationSpec
    from stitcher.refactor.engine.planner import Planner

    op = RenameSymbolOperation(
        "common.messaging.bus.MessageBus", "common.messaging.bus.FeedbackBus"
    )
    file_ops = Planner().plan(MigrationSpec().add(op), ctx)

    tm = TransactionManager(project_root)
    for fop in file_ops:
        if isinstance(fop, WriteFileOp):
            tm.add_write(fop.path, fop.content)
    tm.commit()

    assert "class FeedbackBus: pass" in (
        project_root / "common/messaging/bus.py"
    ).read_text()
    assert "from .messaging.bus import FeedbackBus" in (
        project_root / "common/__init__.py"
    ).read_text()
