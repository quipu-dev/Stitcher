import typer
from needle.spec import RendererProtocol as Renderer
from enum import Enum
from typing import Any


class LogLevel(str, Enum):
    DEBUG = "debug"
    INFO = "info"
    SUCCESS = "success"
    WARNING = "warning"
    ERROR = "error"


LEVEL_MAP = {
    "debug": 10,
    "info": 20,
    "success": 25,  # Custom level between info and warning
    "warning": 30,
    "error": 40,
}


class CliRenderer(Renderer):
    """Renders messages to the command line using Typer for colored output."""
    def __init__(self, loglevel: LogLevel = LogLevel.INFO):
        self.loglevel_value = LEVEL_MAP[loglevel.value]

    def render(self, message: str, level: str, **kwargs: Any):
        """Renders a message to the console with level-appropriate coloring."""
        if LEVEL_MAP.get(level, 0) < self.loglevel_value:
            return

        color = None
        if level == "success":
            color = typer.colors.GREEN
        elif level == "warning":
            color = typer.colors.YELLOW
        elif level == "error":
            color = typer.colors.RED
        elif level == "debug":
            color = typer.colors.BRIGHT_BLACK  # Dim/Gray for debug

        typer.secho(message, fg=color)


class StderrRenderer(Renderer):
    """Renders messages to stderr so machine-readable stdout stays clean."""

    def render(self, message: str, level: str, **kwargs: Any):
        typer.echo(message, err=True)
