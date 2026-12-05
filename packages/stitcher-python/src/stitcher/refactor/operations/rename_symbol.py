from typing import List

from .base import AbstractOperation
from stitcher.refactor.types import RefactorContext
from stitcher.refactor.intent import RefactorIntent, RenameIntent


class RenameSymbolOperation(AbstractOperation):
    def __init__(self, old_fqn: str, new_fqn: str):
        self.old_fqn = old_fqn
        self.new_fqn = new_fqn

    def collect_intents(self, ctx: RefactorContext) -> List[RefactorIntent]:
        # The Planner finds all usages and transforms every site.
        return [RenameIntent(old_fqn=self.old_fqn, new_fqn=self.new_fqn)]
