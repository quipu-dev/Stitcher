# Stitcher

![License](https://img.shields.io/badge/License-Apache_2.0-blue.svg)

**A deterministic codebase map for Python, TypeScript and JavaScript, built for AI-driven refactoring.**

[English](./README.md) | [中文](./README.zh.md)

---

## What is Stitcher?

Stitcher indexes a workspace and exports a versioned, self-contained map:
files, symbols, lexical scopes, references, resolution states and generic
edges. Python and the TypeScript/JavaScript family share a stable envelope and
protocol invariants, while each language keeps an independent payload profile. It
answers *what is here, who references whom, and where*. It does not decide
*how* to refactor.

The intended workflow is:

```text
Stitcher: index -> stitcher.map.v1
AI:       read map -> compute blast radius -> write apply.py -> test -> fix
```

## Key Features

- **Map export:** `stitcher map export` writes `manifest.json`, a queryable
  `index.sqlite`, and deterministic JSONL tables for Python, TypeScript and
  JavaScript.
- **Resolution-complete:** every reference carries `internal` / `external` /
  `unresolved` / `asset` / `internal-not-loaded`.
- **Edit-complete:** precise ranges (1-based lines, 0-based columns, exclusive
  end), content hashes, and import metadata (`module_specifier`,
  `imported_name`, `local_name`, `is_relative`, `is_type_only`).
- **Scopes and bindings:** distinguish a module-level symbol from a same-named
  local variable.
- **Generic edges:** `contains`, `exports`, `imports`, `references`, `aliases`,
  `inherits`, `calls`, `type_ref`.
- **Self-describing contract:** `manifest.contract` carries field semantics,
  resolution enums and cross-table invariants; no external schema needed.
- **Impact-complete:** `impact_files` materializes direct and transitive
  affected files under one documented definition.
- **Deterministic:** two exports differ only in `generated_at`.
- **Portable:** workspace-relative POSIX paths; no host paths, usernames or
  hostnames.
- **Disposable index:** schema changes rebuild `.stitcher/index` safely.

## Installation

```bash
git clone https://github.com/doucx/stitcher-python.git
cd stitcher-python
python -m venv .venv
source .venv/bin/activate
uv sync --extra dev
```

## Usage

All commands run from the workspace root (where `pyproject.toml` is located).

### Build the index

```bash
stitcher index build
```

Writes or incrementally updates `.stitcher/index/`. The semantic index is
Python-only: TypeScript and JavaScript workspaces use `stitcher status` or
`stitcher map export` instead. For a mixed workspace that also contains
TypeScript, pass `--lang python` to build only the Python index.

Options: `--root DIR`, `--lang auto|python|ts|js`.

### Export the map

```bash
stitcher map export
```

TypeScript workspaces use the same command with the TypeScript bridge:

```bash
stitcher map export --lang ts --tsconfig tsconfig.json
```

JavaScript projects work without a tsconfig:

```bash
stitcher map export --lang js
```

Writes:

```text
.stitcher/map/
  manifest.json
  index.sqlite
  exports/
    files.jsonl
    symbols.jsonl
    references.jsonl
    scopes.jsonl
    edges.jsonl
    file_imports.jsonl
    impact_files.jsonl
```

Options: `--format both|sqlite|jsonl`, `--out DIR`, `--root DIR`,
`--lang auto|python|ts|js`, `--tsconfig FILE`, `--ts-morph-from PACKAGE_JSON`.

The default `.stitcher/map` output writes its own `.gitignore`; a custom
`--out` directory is left untouched.

The manifest carries a `profile` (for example
`stitcher.map.typescript.v3`), language-specific `profile_options`, explicit
`capabilities` / `unsupported` lists, an embedded `contract` (field glossary
and cross-table invariants), and `workspace_info` (build/test shape).


### Query the map

```bash
sqlite3 .stitcher/map/index.sqlite
```

```sql
SELECT source_file_id, start_line, start_col, local_name
FROM "references"
WHERE target_id = 'py://src/pkg/mod.py#OldHelper'
  AND resolution = 'internal';
```

Or stream `exports/*.jsonl` with any language. The map does not depend on
`libcst` or on Stitcher.

### Status report

```bash
stitcher status --format md|json --out report.md
```

Python workspaces use the local index; TypeScript workspaces use `stitcher-ts`
and `ts-morph`. For TypeScript, Node.js 20+ and `ts-morph` are required:

```bash
pnpm add -D ts-morph
```

Then `cd <ts-repo> && stitcher status` works without extra flags. Use
`--lang ts`, `--tsconfig <file>`, or `--ts-morph-from <package.json>` only when
auto-detection is not enough.

`auto` first inspects the workspace root (`tsconfig.json`, `jsconfig.json`,
`package.json`, `pyproject.toml`). When no root config decides, the source
files tracked by git choose the language. A workspace that mixes Python with
TypeScript/JavaScript and has no root config produces the Python report plus a
warning; a workspace with no source files is rejected. Pass `--lang` to choose
the slice explicitly.

## Map contract

`stitcher.map.v1` contains:

- `files`: path, module FQN, package, content hash, bytes, lines, test flag;
- `symbols`: stable SURI, kind, canonical FQN, precise range, scope, export and
  alias metadata;
- `scopes`: module / class / function scopes plus name bindings;
- `references`: ranges, import metadata and one of the five resolution states;
- `edges`: generic graph edges with the same range and resolution metadata.

Unresolved and external targets are explicit, never silently dropped. Dynamic
imports, `getattr` and runtime-generated code are listed in
`manifest.unsupported`.

## Configuration

Stitcher is configured via the `[tool.stitcher]` section in `pyproject.toml`.

```toml
[tool.stitcher]
scan_paths = ["src"]
```

- `scan_paths`: directories or files to scan.
- `peripheral_paths`: additional files or directories to include in the index
  without treating them as importable packages.

When `scan_paths` is empty, Stitcher discovers packages from the workspace.

Python map and AI workflow guide: [docs/python-map.md](docs/python-map.md)
TypeScript / JavaScript map guide: [docs/typescript-map.md](docs/typescript-map.md)
Architecture decisions: [docs/adr](docs/adr/README.md)

## License

This project is licensed under the Apache License, Version 2.0. See the
[LICENSE](./LICENSE) file for details.
