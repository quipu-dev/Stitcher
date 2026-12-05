from pathlib import Path
from unittest.mock import Mock

from stitcher.analysis.semantic import SemanticGraph
from stitcher.lang.python.analysis.models import UsageLocation, ReferenceType
from stitcher.refactor.engine.planner import Planner
from stitcher.refactor.migration import MigrationSpec
from stitcher.refactor.operations.rename_symbol import RenameSymbolOperation
from stitcher.refactor.types import RefactorContext
from stitcher.common.transaction import WriteFileOp


def test_planner_merges_rename_operations_for_same_file(tmp_path):
    file_path = tmp_path / "app.py"
    file_path.write_text(
        "class OldClass: pass\ndef old_func(): pass\n", encoding="utf-8"
    )

    mock_graph = Mock(spec=SemanticGraph)
    mock_graph.root_path = tmp_path
    mock_graph.search_paths = [tmp_path]
    mock_graph.find_usages.side_effect = lambda fqn: {
        "app.OldClass": [
            UsageLocation(
                file_path, 1, 6, 1, 14, ReferenceType.SYMBOL, "app.OldClass"
            )
        ],
        "app.old_func": [
            UsageLocation(
                file_path, 2, 4, 2, 12, ReferenceType.SYMBOL, "app.old_func"
            )
        ],
    }[fqn]

    mock_workspace = Mock()
    mock_workspace.root_path = tmp_path
    mock_workspace.find_owning_package.return_value = tmp_path
    mock_workspace.to_workspace_relative.side_effect = lambda p: str(p)

    ctx = RefactorContext(workspace=mock_workspace, graph=mock_graph)
    spec = (
        MigrationSpec()
        .add(RenameSymbolOperation("app.OldClass", "app.NewClass"))
        .add(RenameSymbolOperation("app.old_func", "app.new_func"))
    )

    file_ops = Planner().plan(spec, ctx)

    assert len(file_ops) == 1
    write_op = file_ops[0]
    assert isinstance(write_op, WriteFileOp)
    assert write_op.path == Path("app.py")
    assert "class NewClass: pass" in write_op.content
    assert "def new_func(): pass" in write_op.content
