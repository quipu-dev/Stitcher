import typer
from stitcher.common.ui import ui
from stitcher.cli.factories import make_app
from stitcher.workspace import WorkspaceNotFoundError


def index_build_command():
    try:
        app_instance = make_app()
    except WorkspaceNotFoundError as e:
        ui.error("error.workspace.not_found", path=e.start_path)
        raise typer.Exit(code=1)
    app_instance.run_index_build()
