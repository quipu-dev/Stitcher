# T0 spike — TypeScript → Stitcher-shaped tables

A throwaway-but-runnable probe: load a TypeScript project with `ts-morph`,
project it into the three tables Stitcher already uses (`files`, `symbols`,
`references`), and measure resolution coverage, timing, memory, and module
cycles.

It exists to answer one question before writing a `stitcher-lang-ts` adapter:

> Does the Python index model survive contact with a real TypeScript repo?

The short answer is in [REPORT.md](./REPORT.md).

## Requirements

- Node.js 20+
- `ts-morph` installed **somewhere**. The target project does not need it.
  Point `TS_MORPH_FROM` at a `package.json` that can resolve `ts-morph`
  (for example, a sibling project that already depends on it).
- TypeScript 5.x is expected; `ts-morph` resolves its own `typescript`.

## Run

```bash
TS_MORPH_FROM=<repo-with-ts-morph>/package.json \
  node scripts/spikes/t0_ts_map/spike.mjs <project-root> [out-dir]
```

Example (from the repository root):

```bash
TS_MORPH_FROM=<some-project>/package.json \
  node scripts/spikes/t0_ts_map/spike.mjs <some-ts-project> \
  scripts/spikes/t0_ts_map/out/<name>
```

The project must have a `tsconfig.json` at its root. Files outside
`tsconfig.include` are not loaded.

## Output

| file | contents |
|---|---|
| `files.json` | path, bytes, lines, symbol count, reference count |
| `symbols.json` | id (SURI-like), file, name, kind, logical path, canonical fqn, export flags, type-only flag, span, signature text |
| `references.json` | source file, kind (`import`/`export`/`jsx`/`type`/`heritage`/`call`), span, module specifier, imported/local name, type-only flag, resolution kind, resolved target |
| `summary.json` | timing, memory, counts, coverage, top fan-in, god classes, cycles, unresolved samples |
| `summary.md` | human-readable version of the above |

Paths in the output are project-relative. The `project` field is a basename,
so the artifacts do not embed host paths.

## What it measures (and what it does not)

Measured:

- module specifier resolution (relative / `tsconfig` alias / package / unresolved)
- import-binding resolution (does the imported name land on an internal declaration?)
- symbol-level fan-in (imports, JSX, type references, calls with an internal target)
- module-level SCC cycles, both all-edges and value-only (type-only edges removed)
- per-phase timing (`load`, `symbols`, `references`, `aggregate`) and heap usage
- god-file / god-class candidates by symbol count and member count

Not measured (deliberately, for T0):

- incremental runs (every run is cold)
- hooks / JSX depth / props count (needed for a real React god-component metric)
- local symbol references (locals, closures, object properties)
- docstrings / sidecars (out of scope for TS)
- dynamic imports, `export =`, complex namespace merges, `.vue`/`.svelte`

## Notes

- The projection is intentionally close to `stitcher-index`'s schema, not to
  Stitcher's Python `ModuleDef` IR. TypeScript does not need the IR.
- `?raw` / `?url` / `?worker` Vite imports and JSON imports are classified as
  assets, not symbols. They are the main sources of "unresolved" entries.
- The script is a probe, not production code. It has no tests and no cache.
