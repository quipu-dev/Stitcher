from pathlib import Path
from typing import Optional

from stitcher.app.core import StitcherApp
from stitcher.workspace.utils import find_workspace_root


def make_app(root: Optional[Path] = None) -> StitcherApp:
    """Create a StitcherApp rooted at `root` or the current directory."""
    project_root = find_workspace_root(root or Path.cwd())
    return StitcherApp(root_path=project_root)
