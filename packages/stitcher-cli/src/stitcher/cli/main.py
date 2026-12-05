import typer

from stitcher.common.ui import ui
from .rendering import CliRenderer, LogLevel

# Import commands
from .commands.refactor import refactor_command
from .commands.index import index_build_command
from .commands.status import status_command
from .commands.plan import plan_app, scaffold_command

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
    cli_renderer = CliRenderer(loglevel=loglevel)
    ui.set_renderer(cli_renderer)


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

# Plan / scaffold: resolve operations, then emit an independent script.
app.add_typer(plan_app)
app.command(
    name="scaffold",
    help="从 plan.json 生成不依赖 Stitcher 的重构脚本。",
)(scaffold_command)


if __name__ == "__main__":
    app()
