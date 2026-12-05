from abc import ABC, abstractmethod
from typing import List

from stitcher.refactor.types import RefactorContext
from stitcher.refactor.intent import RefactorIntent


class AbstractOperation(ABC):
    @abstractmethod
    def collect_intents(self, ctx: RefactorContext) -> List[RefactorIntent]:
        """
        Analyzes the codebase and returns a list of high-level intents
        without planning execution.
        """
        pass
