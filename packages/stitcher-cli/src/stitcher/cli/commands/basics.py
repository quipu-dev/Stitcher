import typer
from stitcher.common.ui import ui
from stitcher.cli.factories import make_app
from stitcher.workspace import WorkspaceNotFoundError


def generate_command(
    dry_run: bool = typer.Option(
        False, "--dry-run", help=ui.text("cli.option.refactor_dry_run.help")
    ),
):
    """Generate .pyi stubs based on pyproject.toml config."""
    try:
        app_instance = make_app()
    except WorkspaceNotFoundError as e:
        ui.error("error.workspace.not_found", path=e.start_path)
        raise typer.Exit(code=1)
    app_instance.run_from_config(dry_run=dry_run)


def init_command():
    """Initialize Stitcher in the current project."""
    try:
        app_instance = make_app()
    except WorkspaceNotFoundError as e:
        ui.error("error.workspace.not_found", path=e.start_path)
        raise typer.Exit(code=1)
    app_instance.run_init()


def strip_command(
    dry_run: bool = typer.Option(
        False, "--dry-run", help=ui.text("cli.option.refactor_dry_run.help")
    ),
):
    """Remove docstrings from source files."""
    if not dry_run and not typer.confirm(ui.render_to_string("strip.run.confirm")):
        ui.warning("strip.run.aborted")
        raise typer.Abort()

    try:
        app_instance = make_app()
    except WorkspaceNotFoundError as e:
        ui.error("error.workspace.not_found", path=e.start_path)
        raise typer.Exit(code=1)
    app_instance.run_strip(dry_run=dry_run)


def inject_command(
    dry_run: bool = typer.Option(
        False, "--dry-run", help=ui.text("cli.option.refactor_dry_run.help")
    ),
):
    """Inject docstrings from .stitcher.yaml files back into code."""
    if not dry_run and not typer.confirm(ui.render_to_string("inject.run.confirm")):
        ui.warning("inject.run.aborted")
        raise typer.Abort()

    try:
        app_instance = make_app()
    except WorkspaceNotFoundError as e:
        ui.error("error.workspace.not_found", path=e.start_path)
        raise typer.Exit(code=1)
    app_instance.run_inject(dry_run=dry_run)
