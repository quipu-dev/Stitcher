from unittest.mock import MagicMock

from stitcher.refactor.types import RefactorContext
from stitcher.refactor.operations.rename_symbol import RenameSymbolOperation
from stitcher.analysis.semantic import SemanticGraph

from stitcher.refactor.intent import RenameIntent


def test_collect_intents_returns_single_rename():
    mock_graph = MagicMock(spec=SemanticGraph)
    mock_ctx = MagicMock(spec=RefactorContext)
    mock_ctx.graph = mock_graph

    op = RenameSymbolOperation(
        old_fqn="non.existent.symbol", new_fqn="new.existent.symbol"
    )

    intents = op.collect_intents(mock_ctx)

    assert len(intents) == 1
    assert isinstance(intents[0], RenameIntent)
    assert intents[0].old_fqn == "non.existent.symbol"
    assert intents[0].new_fqn == "new.existent.symbol"
