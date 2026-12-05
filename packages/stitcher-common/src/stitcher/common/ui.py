from __future__ import annotations

import json
import logging
import os
from pathlib import Path
from typing import Any, Protocol

LEVEL_VALUES = {
    "debug": 10,
    "info": 20,
    "success": 25,
    "warning": 30,
    "error": 40,
}


class Renderer(Protocol):
    def render(self, message: str, level: str, **kwargs: Any) -> None: ...


def _detect_lang() -> str:
    env_lang = os.getenv("STITCHER_LANG") or os.getenv("NEEDLE_LANG")
    if env_lang:
        return env_lang
    sys_lang = os.getenv("LANG")
    if sys_lang:
        base = sys_lang.split(".")[0].split("_")[0]
        if base:
            return base
    return "en"


def _flatten(data: Any, prefix: str, out: dict[str, str]) -> None:
    if isinstance(data, dict):
        for key, value in data.items():
            child = f"{prefix}.{key}" if prefix else key
            _flatten(value, child, out)
    elif isinstance(data, list):
        out[prefix] = ", ".join(str(item) for item in data)
    else:
        out[prefix] = "" if data is None else str(data)


def _load_catalog(root: Path) -> dict[str, str]:
    messages: dict[str, str] = {}
    if not root.is_dir():
        return messages
    for path in sorted(root.rglob("*.json")):
        parts = list(path.relative_to(root).with_suffix("").parts)
        if parts and parts[-1] == "__init__":
            parts = parts[:-1]
        prefix = ".".join(parts)
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        _flatten(data, prefix, messages)
    return messages


class _LoggingRenderer:
    def __init__(self) -> None:
        self.logger = logging.getLogger("stitcher")

    def render(self, message: str, level: str, **kwargs: Any) -> None:
        log_level = {
            "debug": logging.DEBUG,
            "info": logging.INFO,
            "success": logging.INFO,
            "warning": logging.WARNING,
            "error": logging.ERROR,
        }.get(level, logging.INFO)
        self.logger.log(log_level, message)


class UI:
    """Minimal message facade replacing the external bus.

    Messages are plain dotted keys resolved from the JSON catalog under
    `assets/messages/<lang>/`. Tests can install a renderer that records
    `(level, key, params)` without depending on a pointer framework.
    """

    def __init__(self, assets_root: Path | None = None) -> None:
        self._assets_root = assets_root or (Path(__file__).parent / "assets" / "messages")
        self._lang = _detect_lang()
        self._messages = _load_catalog(self._assets_root / self._lang)
        if not self._messages:
            self._messages = _load_catalog(self._assets_root / "en")
        self._renderer: Renderer | None = _LoggingRenderer()
        self._sink: Renderer | None = None

    def set_renderer(self, renderer: Renderer | None) -> None:
        self._renderer = renderer

    def render_to_string(self, msg_id: str, **params: Any) -> str:
        template = self._messages.get(msg_id)
        if template is None:
            return msg_id
        try:
            return template.format(**params)
        except (KeyError, IndexError, ValueError):
            return template

    text = render_to_string

    def _emit(self, level: str, msg_id: str, **params: Any) -> None:
        message = self.render_to_string(msg_id, **params)
        if self._sink is not None:
            loglevel = getattr(self._renderer, "loglevel_value", 0)
            if LEVEL_VALUES.get(level, 0) >= loglevel:
                self._sink.render(message, level, key=msg_id, params=params)
            return
        if self._renderer is not None:
            self._renderer.render(message, level, key=msg_id, params=params)
        else:
            _LoggingRenderer().render(message, level)

    def debug(self, msg_id: str, **params: Any) -> None:
        self._emit("debug", msg_id, **params)

    def info(self, msg_id: str, **params: Any) -> None:
        self._emit("info", msg_id, **params)

    def success(self, msg_id: str, **params: Any) -> None:
        self._emit("success", msg_id, **params)

    def warning(self, msg_id: str, **params: Any) -> None:
        self._emit("warning", msg_id, **params)

    def error(self, msg_id: str, **params: Any) -> None:
        self._emit("error", msg_id, **params)


ui = UI()
