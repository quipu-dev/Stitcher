from pathlib import Path
from unittest.mock import Mock

from stitcher.analysis.semantic import SemanticGraph
from stitcher.common.transaction import WriteFileOp
from stitcher.lang.python.analysis.models import UsageLocation, ReferenceType
from stitcher.refactor.engine.planner import Planner
from stitcher.refactor.migration import MigrationSpec
from stitcher.refactor.operations.rename_symbol import RenameSymbolOperation
from stitcher.refactor.types import RefactorContext


def test_rename_symbol_analyze_orchestration(tmp_path):
    file_a_path = tmp_path / "mypkg" / "a.py"
    file_b_path = tmp_path / "mypkg" / "b.py"
    file_a_path.parent.mkdir()
    file_a_path.write_text(
        "from mypkg.core import OldHelper\n\nobj = OldHelper()\n", encoding="utf-8"
    )
    file_b_path.write_text(
        "def func():\n    from mypkg.core import OldHelper\n    return OldHelper\n",
        encoding="utf-8",
    )

    old_fqn = "mypkg.core.OldHelper"
    new_fqn = "mypkg.core.NewHelper"
    locations = [
        UsageLocation(
            file_a_path, 1, 23, 1, 32, ReferenceType.IMPORT_PATH, old_fqn
        ),
        UsageLocation(file_a_path, 3, 6, 3, 15, ReferenceType.SYMBOL, old_fqn),
        UsageLocation(
            file_b_path, 2, 27, 2, 36, ReferenceType.IMPORT_PATH, old_fqn
        ),
        UsageLocation(file_b_path, 3, 11, 3, 20, ReferenceType.SYMBOL, old_fqn),
    ]

    mock_graph = Mock(spec=SemanticGraph)
    mock_graph.root_path = tmp_path
    mock_graph.search_paths = [tmp_path]
    mock_graph.find_usages.return_value = locations

    mock_workspace = Mock()
    mock_workspace.root_path = tmp_path

    ctx = RefactorContext(workspace=mock_workspace, graph=mock_graph)
    spec = MigrationSpec().add(RenameSymbolOperation(old_fqn, new_fqn))

    file_ops = Planner().plan(spec, ctx)

    mock_graph.find_usages.assert_any_call(old_fqn)
    write_ops = [op for op in file_ops if isinstance(op, WriteFileOp)]
    assert len(write_ops) == 2

    by_path = {op.path: op.content for op in write_ops}
    assert by_path[Path("mypkg/a.py")] == (
        "from mypkg.core import NewHelper\n\nobj = NewHelper()\n"
    )
    assert by_path[Path("mypkg/b.py")] == (
        "def func():\n    from mypkg.core import NewHelper\n    return NewHelper\n"
    )
