from contextlib import contextmanager
from typing import List, Dict, Any, Optional, Union

# Import the actual singleton to patch it in-place
import stitcher.common
from needle.spec import RendererProtocol as Renderer
from needle.pointer import SemanticPointer

# This creates a dependency, but it's a necessary and deliberate one for a test utility
# designed to test the CLI's rendering behavior.
from stitcher.cli.rendering import LEVEL_MAP


class SpyRenderer(Renderer):
    """A renderer that captures structured message data."""
    def __init__(self):
        self.messages: List[Dict[str, Any]] = []

    def render(self, message: str, level: str, **kwargs: Any) -> None:
        """Mock render implementation."""
        # The spy logic mostly acts on record(), but satisfy interface
        pass

    def record(self, level: str, msg_id: SemanticPointer, params: Dict[str, Any]):
        """Records a semantic message call."""
        self.messages.append({"level": level, "id": str(msg_id), "params": params})


class SpyBus:
    """
    A Test Utility that spies on the global stitcher.common.bus singleton.

    Instead of replacing the bus instance (which fails if modules have already
    imported the instance via 'from stitcher.common import bus'),
    this utility patches the instance methods directly.
    """
    def __init__(self):
        self._spy_renderer = SpyRenderer()

    @contextmanager
    def patch(self, monkeypatch: Any, target: str = "stitcher.common.bus"):
        """
        Patches the global bus to capture messages.

        Args:
            monkeypatch: The pytest monkeypatch fixture.
            target: Kept for compatibility with existing tests, but functionally
                    we always patch the singleton instance found at stitcher.common.bus.
        """
        real_bus = stitcher.common.bus

        def intercept_present(
            ptr: Union[str, SemanticPointer], level: str = "info", **kwargs: Any
        ) -> None:
            # This is the critical change. We now simulate the filtering logic
            # of the CliRenderer before deciding to record the message.
            renderer = real_bus._renderer
            if not renderer:
                return

            # Get the loglevel value from the actual renderer instance
            loglevel_value = getattr(renderer, "loglevel_value", 0)

            # Perform the filtering
            if LEVEL_MAP.get(level, 0) < loglevel_value:
                return

            # If the message passes the filter, record it.
            if isinstance(ptr, SemanticPointer):
                self._spy_renderer.record(level, ptr, kwargs)

        # In pyneedle-bus, the entry point is 'present' instead of '_render'
        monkeypatch.setattr(real_bus, "present", intercept_present)

        # Ensure our spy renderer is set
        monkeypatch.setattr(real_bus, "_renderer", self._spy_renderer)

        yield self

    def get_messages(self) -> List[Dict[str, Any]]:
        """Returns all messages captured by the spy."""
        return self._spy_renderer.messages

    def assert_id_called(self, msg_id: SemanticPointer, level: Optional[str] = None):
        """Asserts that a message with the given ID was sent."""
        key = str(msg_id)
        found = False
        captured = self.get_messages()

        for msg in captured:
            if msg["id"] == key and (level is None or msg["level"] == level):
                found = True
                break

        if not found:
            # Enhanced error message for debugging
            ids_seen = [m["id"] for m in captured]
            raise AssertionError(
                f"Message with ID '{key}' was not sent.\nCaptured IDs: {ids_seen}"
            )
