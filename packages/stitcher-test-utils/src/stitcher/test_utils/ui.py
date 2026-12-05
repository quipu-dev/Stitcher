from contextlib import contextmanager
from typing import Any, Dict, List, Optional

from stitcher.common.ui import ui


class SpyRenderer:
    """Captures structured UI messages without touching a renderer framework."""

    def __init__(self) -> None:
        self.messages: List[Dict[str, Any]] = []
        self.loglevel_value = 0

    def render(self, message: str, level: str, **kwargs: Any) -> None:
        self.messages.append(
            {
                "level": level,
                "id": kwargs.get("key"),
                "params": kwargs.get("params", {}),
                "message": message,
            }
        )


class SpyUI:
    """Replaces the global `ui` renderer with a recorder for assertions."""

    def __init__(self) -> None:
        self._spy_renderer = SpyRenderer()

    @contextmanager
    def patch(self, monkeypatch: Any, target: str = "stitcher.common.ui"):
        monkeypatch.setattr(ui, "_sink", self._spy_renderer)
        try:
            yield self
        finally:
            monkeypatch.setattr(ui, "_sink", None)

    def get_messages(self) -> List[Dict[str, Any]]:
        return self._spy_renderer.messages

    def assert_id_called(self, msg_id: str, level: Optional[str] = None) -> None:
        key = str(msg_id)
        for msg in self.get_messages():
            if msg["id"] == key and (level is None or msg["level"] == level):
                return
        ids_seen = [m["id"] for m in self.get_messages()]
        raise AssertionError(
            f"Message with ID '{key}' was not sent.\nCaptured IDs: {ids_seen}"
        )
