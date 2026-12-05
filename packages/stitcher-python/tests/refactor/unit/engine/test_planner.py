from unittest.mock import Mock, PropertyMock

from stitcher.refactor.engine.planner import Planner
from stitcher.refactor.migration import MigrationSpec
from stitcher.refactor.types import RefactorContext
from stitcher.refactor.operations.base import AbstractOperation
from stitcher.refactor.intent import RefactorIntent


def test_planner_collects_intents_from_operations():
    mock_ctx = Mock(spec=RefactorContext)
    mock_ctx.graph = Mock()
    mock_ctx.graph.find_usages.return_value = []
    mock_ctx.graph.root_path = Mock()

    mock_spec = Mock(spec=MigrationSpec)

    intent1 = Mock(spec=RefactorIntent)
    mock_op1 = Mock(spec=AbstractOperation)
    mock_op1.collect_intents.return_value = [intent1]

    intent2 = Mock(spec=RefactorIntent)
    mock_op2 = Mock(spec=AbstractOperation)
    mock_op2.collect_intents.return_value = [intent2]

    type(mock_spec).operations = PropertyMock(return_value=[mock_op1, mock_op2])

    planner = Planner()
    planner.plan(mock_spec, mock_ctx)

    mock_op1.collect_intents.assert_called_once_with(mock_ctx)
    mock_op2.collect_intents.assert_called_once_with(mock_ctx)
