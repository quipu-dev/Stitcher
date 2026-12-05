import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Any, Dict, Optional, Tuple
from .utils import find_workspace_root
from .exceptions import WorkspaceNotFoundError

if sys.version_info < (3, 11):
    import tomli as tomllib
else:
    import tomllib


@dataclass
class StitcherConfig:
    name: str = "default"
    scan_paths: List[str] = field(default_factory=list)
    peripheral_paths: List[str] = field(default_factory=list)


def load_config_from_path(
    search_path: Path,
) -> Tuple[List[StitcherConfig], Optional[str]]:
    project_name: Optional[str] = None
    stitcher_data: Dict[str, Any] = {}

    try:
        workspace_root = find_workspace_root(search_path)
        config_path = workspace_root / "pyproject.toml"

        if config_path.exists():
            with open(config_path, "rb") as f:
                data = tomllib.load(f)

            project_name = data.get("project", {}).get("name")
            stitcher_data = data.get("tool", {}).get("stitcher", {})
        else:
            return [StitcherConfig()], None

    except WorkspaceNotFoundError:
        return [StitcherConfig()], None

    configs: List[StitcherConfig] = []
    targets = stitcher_data.get("targets", {})

    if targets:
        for target_name, target_data in targets.items():
            configs.append(
                StitcherConfig(
                    name=target_name,
                    scan_paths=target_data.get("scan_paths", []),
                    peripheral_paths=target_data.get("peripheral_paths", []),
                )
            )
    else:
        configs.append(
            StitcherConfig(
                scan_paths=stitcher_data.get("scan_paths", []),
                peripheral_paths=stitcher_data.get("peripheral_paths", []),
            )
        )

    return configs, project_name
