import typer
from stitcher.common.ui import ui
from stitcher.cli.factories import make_app, make_interaction_handler
from stitcher.workspace import WorkspaceNotFoundError


def check_command(
    force_relink: bool = typer.Option(
        False,
        "--force-relink",
        help=ui.text("cli.option.force_relink.help"),
    ),
    reconcile: bool = typer.Option(
        False,
        "--reconcile",
        help=ui.text("cli.option.reconcile_co_evolution.help"),
    ),
    non_interactive: bool = typer.Option(
        False,
        "--non-interactive",
        help=ui.text("cli.option.non_interactive.help"),
    ),
):
    """
    Verify consistency between code and docs.

    Args:
      force_relink: [Non-interactive] For 'Signature Drift' errors, forces relinking.
      reconcile: [Non-interactive] For 'Co-evolution' errors, accepts both changes.
      non_interactive: Force non-interactive mode, failing on unresolved conflicts.
      non_interactive: Force non-interactive mode, failing on unresolved conflicts.
    """
    if force_relink and reconcile:
        ui.error(
            "error.cli.conflicting_options", opt1="force-relink", opt2="reconcile"
        )
        raise typer.Exit(code=1)

    # Use factory to decide if we need an interaction handler
    handler = make_interaction_handler(
        non_interactive=non_interactive,
        auto_resolve_mode=(force_relink or reconcile),
    )

    try:
        app_instance = make_app(handler)
    except WorkspaceNotFoundError as e:
        ui.error("error.workspace.not_found", path=e.start_path)
        raise typer.Exit(code=1)

    success = app_instance.run_check(force_relink=force_relink, reconcile=reconcile)
    if not success:
        raise typer.Exit(code=1)
