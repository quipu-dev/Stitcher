# Stitcher

![License](https://img.shields.io/badge/License-Apache_2.0-blue.svg)

**Stitching the gap between dynamic code and static analysis.**

[English](./README.md) | [中文](./README.zh.md)

---

## What is Stitcher?

Stitcher builds a symbol/reference index for a Python workspace, reports the
state of that workspace, and resolves refactoring operations into a reviewable
plan that can be executed by a generated, dependency-free script.

It is a code-intelligence tool, not a documentation pipeline:

-   **Index:** scan a workspace and persist symbols, references, aliases, and
    file hashes in a disposable SQLite index.
-   **Status:** turn the index into a JSON or Markdown report with metrics,
    findings, and dependency cycles.
-   **Refactor:** resolve renames and file moves across packages, then emit a
    plan plus an independent script that a human or an AI can review and run.

## Key Features

-   **🔎 Semantic index:** symbols, references, aliases, and cross-package
    resolution for Python workspaces.
-   **📊 Status reports:** machine-readable JSON and human-readable Markdown with
    stable findings.
-   **🧭 Reviewable refactors:** `plan.json` freezes operations, edit sites, and
    content hashes.
-   **📦 Zero Stitcher dependency:** generated scripts only need `libcst`; they
    verify hashes and default to dry-run.
-   **🏗️ Monorepo aware:** uv workspaces, multiple packages, relative and
    absolute imports.
-   **🧹 Disposable index:** schema changes rebuild `.stitcher/index` safely.

## Installation

```bash
git clone https://github.com/doucx/stitcher-python.git
cd stitcher-python
python -m venv .venv
source .venv/bin/activate
uv sync --extra dev
```

## Usage (CLI Commands)

All commands run from the workspace root (where `pyproject.toml` is located).

-   `stitcher index build`
    Builds or incrementally updates the semantic index under `.stitcher/index/`.

-   `stitcher status [--format md|json] [--out FILE]`
    Analyzes the workspace and writes a status report. Python workspaces use
    the local index; TypeScript workspaces use `stitcher-ts` and `ts-morph`.

    For TypeScript, Node.js 20+ and `ts-morph` are required. Add `ts-morph` to
    the target repository once:

    ```bash
    pnpm add -D ts-morph
    ```

    Then `cd <ts-repo> && stitcher status` works without extra flags. Use
    `--lang ts`, `--tsconfig <file>`, or `--ts-morph-from <package.json>` only
    when auto-detection is not enough.

-   `stitcher refactor apply <migration.py> [--dry-run] [--yes]`
    Applies refactorings from a Python migration script.

-   `stitcher plan rename <old> <new> [--out plan.json]`
    Resolves a symbol rename into a reviewable plan without writing source files.

-   `stitcher plan move <src> <dst> [--out plan.json]`
    Resolves a file move and all affected imports into a plan.

-   `stitcher scaffold <plan.json> [--out-dir DIR] [--name NAME]`
    Emits `scripts/refactor/<timestamp>_<name>/` with `README.md`, `plan.json`,
    `core.py`, and `apply.py`. The generated script does not import Stitcher;
    it defaults to dry-run, verifies content hashes, and writes only with
    `--apply`. It requires `libcst`.

Reports are generated artifacts: they describe one commit and become stale.
They are not committed; `reports/` is gitignored.

## Configuration

Stitcher is configured via the `[tool.stitcher]` section in `pyproject.toml`.

**Minimal example:**

```toml
[tool.stitcher]
scan_paths = ["src"]
```

**Options:**

-   `scan_paths`: directories or files to scan.
-   `peripheral_paths`: additional files or directories to include in the index
    without treating them as importable packages.

When `scan_paths` is empty, Stitcher discovers packages from the workspace.

Python refactoring guide: [docs/python-refactoring.md](docs/python-refactoring.md)
Architecture decisions: [docs/adr](docs/adr/README.md)

## License

This project is licensed under the Apache License, Version 2.0. See the
[LICENSE](./LICENSE) file for details.
