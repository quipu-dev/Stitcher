"""Tests for the conservative ``manifest.workspace_info`` detection."""

import json

from stitcher.analysis.map.workspace_info import detect_workspace_info


def test_python_workspace_info_uses_declared_metadata(tmp_path):
    (tmp_path / "pyproject.toml").write_text(
        """
[build-system]
build-backend = "hatchling.build"

[project]
requires-python = ">=3.12"
dependencies = ["httpx"]

[project.scripts]
demo = "demo.cli:main"

[dependency-groups]
dev = ["pytest>=8"]
""".strip()
        + "\n",
        encoding="utf-8",
    )
    (tmp_path / "uv.lock").write_text("", encoding="utf-8")

    info = detect_workspace_info(tmp_path, "python")

    assert info["package_manager"] == "uv"
    assert info["build_backend"] == "hatchling.build"
    assert info["language_version"] == ">=3.12"
    assert info["test_framework"] == "pytest"
    assert info["entrypoints"] == ["demo: demo.cli:main"]
    assert info["detection"] == "declared"
    assert info["config_files"] == ["pyproject.toml", "uv.lock"]


def test_script_workspace_info_infers_manager_and_framework(tmp_path):
    (tmp_path / "package.json").write_text(
        json.dumps(
            {
                "devDependencies": {"vite": "^5.0.0", "vitest": "^2.0.0"},
                "main": "src/index.ts",
                "engines": {"node": ">=20"},
            }
        ),
        encoding="utf-8",
    )
    (tmp_path / "pnpm-lock.yaml").write_text("", encoding="utf-8")

    info = detect_workspace_info(tmp_path, "typescript")

    assert info["package_manager"] == "pnpm"
    assert info["build_backend"] == "vite"
    assert info["test_framework"] == "vitest"
    assert info["language_version"] == ">=20"
    assert info["entrypoints"] == ["src/index.ts"]
    assert info["detection"] == "inferred"


def test_unknown_workspace_keeps_fields_null(tmp_path):
    info = detect_workspace_info(tmp_path, "python")

    assert info == {
        "package_manager": None,
        "build_backend": None,
        "language_version": None,
        "test_framework": None,
        "config_files": [],
        "entrypoints": [],
        "detection": "unknown",
    }
