from typing import Protocol, List, Optional
from dataclasses import dataclass

from needle.pointer import SemanticPointer

from stitcher.spec import ResolutionAction


@dataclass
class InteractionContext:
    """Data packet passed to the handler to request a user decision."""
    file_path: str
    fqn: str
    violation_type: SemanticPointer
    signature_diff: Optional[str] = None
    doc_diff: Optional[str] = None


class InteractionHandler(Protocol):
    """Protocol for handling user interactions during a check."""
    def process_interactive_session(
        self, contexts: List[InteractionContext]
    ) -> List[ResolutionAction]:
        """
        Processes a list of conflicts, returning a list of chosen actions.
        The length of the returned list MUST match the input list.
        """
        ...
