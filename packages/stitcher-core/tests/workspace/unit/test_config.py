from pathlib import Path
from textwrap import dedent

from stitcher.workspace.config import load_config_from_path


def test_load_config_legacy_mode(tmp_path: Path):
    (tmp_path / "pyproject.toml").write_text(
        dedent("""
        [tool.stitcher]
        scan_paths = ["src/app"]
        peripheral_paths = ["scripts"]
    """)
    )

    configs, project_name = load_config_from_path(tmp_path)

    assert project_name is None
    assert len(configs) == 1
    config = configs[0]
    assert config.name == "default"
    assert config.scan_paths == ["src/app"]
    assert config.peripheral_paths == ["scripts"]


def test_load_config_multi_target_mode(tmp_path: Path):
    (tmp_path / "pyproject.toml").write_text(
        dedent("""
        [project]
        name = "multi-target-proj"

        [tool.stitcher.targets.core]
        scan_paths = ["src/core"]

        [tool.stitcher.targets.plugin]
        scan_paths = ["src/plugin"]
        peripheral_paths = ["scripts/plugin"]
    """)
    )

    configs, project_name = load_config_from_path(tmp_path)

    assert project_name == "multi-target-proj"
    assert len(configs) == 2

    config_map = {c.name: c for c in configs}
    assert config_map["core"].scan_paths == ["src/core"]
    assert config_map["plugin"].scan_paths == ["src/plugin"]
    assert config_map["plugin"].peripheral_paths == ["scripts/plugin"]
