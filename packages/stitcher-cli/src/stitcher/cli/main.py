import typer

from stitcher.common.ui import ui
from .rendering import CliRenderer, LogLevel

# Import commands
from .commands.check import check_command
from .commands.pump import pump_command
from .commands.refactor import refactor_command
from .commands.cov import cov_command
from .commands.basics import (
    generate_command,
    init_command,
    strip_command,
    inject_command,
)
from .commands.index import index_build_command
from .commands.status import status_command

app = typer.Typer(
    name="stitcher",
    help=ui.text("cli.app.description"),
    no_args_is_help=True,
)


@app.callback()
def main(
    loglevel: LogLevel = typer.Option(
        LogLevel.INFO,
        "--loglevel",
        help=ui.text("cli.option.loglevel.help"),
        case_sensitive=False,
    ),
):
    """Stitcher CLI entry point."""
    # The CLI is the composition root. It decides *which* renderer to use.
    # We configure it here to capture the global loglevel flag.
    cli_renderer = CliRenderer(loglevel=loglevel)
    ui.set_renderer(cli_renderer)


# Register commands
app.command(name="check", help=ui.text("cli.command.check.help"))(check_command)
app.command(name="cov", help=ui.text("cli.command.cov.help"))(cov_command)
app.command(name="pump", help=ui.text("cli.command.pump.help"))(pump_command)
app.command(name="generate", help=ui.text("cli.command.generate.help"))(generate_command)
app.command(name="init", help=ui.text("cli.command.init.help"))(init_command)
app.command(name="strip", help=ui.text("cli.command.strip.help"))(strip_command)
app.command(name="inject", help=ui.text("cli.command.inject.help"))(inject_command)

# Refactor is a group of commands
refactor_app = typer.Typer(
    name="refactor", help=ui.text("cli.command.refactor.help"), no_args_is_help=True
)
refactor_app.command(name="apply", help=ui.text("cli.command.refactor_apply.help"))(
    refactor_command
)
app.add_typer(refactor_app)

# Index commands
index_app = typer.Typer(
    name="index", help=ui.text("cli.command.index.help"), no_args_is_help=True
)
index_app.command(name="build", help=ui.text("cli.command.index_build.help"))(
    index_build_command
)
app.add_typer(index_app)

app.command(
    name="status",
    help="分析代码库状态并输出 JSON / Markdown 报告。",
)(status_command)


if __name__ == "__main__":
    app()
