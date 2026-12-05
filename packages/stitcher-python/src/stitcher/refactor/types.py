from dataclasses import dataclass

from stitcher.analysis.semantic import SemanticGraph
from stitcher.workspace import Workspace


@dataclass
class RefactorContext:
    workspace: Workspace
    graph: SemanticGraph
