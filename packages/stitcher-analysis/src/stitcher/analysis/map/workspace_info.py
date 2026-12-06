"""Best-effort workspace shape detection for ``manifest.workspace_info``.

The map does not analyze build systems.  This module records the cheap,
declared signals a consumer needs to answer "how is this workspace built and
tested": a lockfile names the package manager, ``pyproject.toml`` /
``package.json`` name the backend, and dependency lists name the test runner.

Detection is intentionally conservative: anything not found is ``None`` and
``detection`` says whether the values came from explicit configuration
(``declared``), from neighbouring files (``inferred``) or not at all
(``unknown``).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List, Optional

try:  # Python 3.11+
    import tomllib
except ImportError:  # pragma: no cover - Python 3.10
    import tomli as tomllib  # type: ignore[no-redef]

_PYTHON_CONFIGS = (
    "pyproject.toml",
    "setup.py",
    "setup.cfg",
    "requirements.txt",
    "uv.lock",
    "poetry.lock",
    "pdm.lock",
    "tox.ini",
    "pytest.ini",
)

_SCRIPT_CONFIGS = (
    "package.json",
    "tsconfig.json",
    "jsconfig.json",
    "pnpm-lock.yaml",
    "package-lock.json",
    "yarn.lock",
    "bun.lockb",
    "bun.lock",
    "biome.json",
    "vitest.config.ts",
    "jest.config.js",
)


def _existing(root: Path, names: tuple[str, ...]) -> List[str]:
    return [name for name in names if (root / name).is_file()]


def _read_json(path: Path) -> Dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def _read_toml(path: Path) -> Dict[str, Any]:
    try:
        with path.open("rb") as handle:
            data = tomllib.load(handle)
    except (OSError, tomllib.TOMLDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def _flake(value: Any) -> Optional[str]:
    return value if isinstance(value, str) and value.strip() else None


def _pyproject_strings(data: Dict[str, Any]) -> str:
    """Flatten dependency-ish sections into one searchable string."""
    chunks: List[str] = []

    def visit(value: Any) -> None:
        if isinstance(value, str):
            chunks.append(value)
        elif isinstance(value, list):
            for item in value:
                visit(item)
        elif isinstance(value, dict):
            for item in value.values():
                visit(item)

    for key in (
        "dependencies",
        "optional-dependencies",
        "dependency-groups",
        "dev-dependencies",
    ):
        visit(data.get(key))
    return "\n".join(chunks).lower()


def _detect_python(root: Path) -> Dict[str, Any]:
    pyproject_path = root / "pyproject.toml"
    pyproject = _read_toml(pyproject_path) if pyproject_path.is_file() else {}
    project = pyproject.get("project") or {}
    build_system = pyproject.get("build-system") or {}
    tool = pyproject.get("tool") or {}
    config_files = _existing(root, _PYTHON_CONFIGS)

    package_manager: Optional[str] = None
    for lockfile, manager in (
        ("uv.lock", "uv"),
        ("poetry.lock", "poetry"),
        ("pdm.lock", "pdm"),
        ("requirements.txt", "pip"),
    ):
        if (root / lockfile).is_file():
            package_manager = manager
            break

    scripts = project.get("scripts") or {}
    entrypoints = [
        f"{name}: {target}" if isinstance(target, str) else str(name)
        for name, target in sorted(scripts.items())
    ]

    dependency_text = _pyproject_strings(pyproject)
    test_framework: Optional[str] = None
    if "pytest" in dependency_text or "pytest" in tool:
        test_framework = "pytest"
    elif "unittest" in dependency_text:
        test_framework = "unittest"

    backend = _flake(build_system.get("build-backend"))
    language_version = _flake(project.get("requires-python"))

    if not pyproject and not config_files:
        detection = "unknown"
    elif pyproject and (backend or language_version or scripts):
        detection = "declared"
    else:
        detection = "inferred"

    return {
        "package_manager": package_manager,
        "build_backend": backend,
        "language_version": language_version,
        "test_framework": test_framework,
        "config_files": config_files,
        "entrypoints": entrypoints,
        "detection": detection,
    }


def _detect_script(root: Path) -> Dict[str, Any]:
    package_path = root / "package.json"
    package = _read_json(package_path) if package_path.is_file() else {}
    config_files = _existing(root, _SCRIPT_CONFIGS)

    declared_manager = _flake(package.get("packageManager"))
    package_manager = declared_manager.split("@", 1)[0] if declared_manager else None
    if package_manager is None:
        for lockfile, manager in (
            ("pnpm-lock.yaml", "pnpm"),
            ("yarn.lock", "yarn"),
            ("package-lock.json", "npm"),
            ("bun.lockb", "bun"),
            ("bun.lock", "bun"),
        ):
            if (root / lockfile).is_file():
                package_manager = manager
                break

    dependencies: Dict[str, Any] = {}
    for key in (
        "dependencies",
        "devDependencies",
        "peerDependencies",
        "optionalDependencies",
    ):
        value = package.get(key)
        if isinstance(value, dict):
            dependencies.update(value)

    build_backend: Optional[str] = None
    for dependency, backend in (
        ("next", "next"),
        ("vite", "vite"),
        ("webpack", "webpack"),
        ("tsup", "tsup"),
        ("rollup", "rollup"),
        ("esbuild", "esbuild"),
    ):
        if dependency in dependencies:
            build_backend = backend
            break

    test_framework: Optional[str] = None
    for dependency, framework in (
        ("vitest", "vitest"),
        ("jest", "jest"),
        ("mocha", "mocha"),
        ("@playwright/test", "playwright"),
        ("ava", "ava"),
    ):
        if dependency in dependencies:
            test_framework = framework
            break

    engines = package.get("engines") or {}
    language_version = (
        _flake(engines.get("node")) if isinstance(engines, dict) else None
    )

    entrypoints: List[str] = []
    for key in ("main", "module"):
        value = _flake(package.get(key))
        if value:
            entrypoints.append(value)
    bin_value = package.get("bin")
    if isinstance(bin_value, str):
        entrypoints.append(bin_value)
    elif isinstance(bin_value, dict):
        entrypoints.extend(
            str(value) for _, value in sorted(bin_value.items()) if value
        )

    if package_manager and declared_manager:
        detection = "declared"
    elif package or config_files:
        detection = "inferred"
    else:
        detection = "unknown"

    return {
        "package_manager": package_manager,
        "build_backend": build_backend,
        "language_version": language_version,
        "test_framework": test_framework,
        "config_files": config_files,
        "entrypoints": sorted(dict.fromkeys(entrypoints)),
        "detection": detection,
    }


def detect_workspace_info(root: Path, language: str) -> Dict[str, Any]:
    """Return the ``workspace_info`` object for one map export."""
    if language == "python":
        return _detect_python(root)
    return _detect_script(root)
