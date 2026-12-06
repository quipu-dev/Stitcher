#!/usr/bin/env python3
"""Audit a Python ``stitcher.map.v1`` export against Python's own AST.

Usage:
    python3 scripts/audit_map.py [repo_root] [--map .stitcher/map] [--strict]

The audit is read-only. It prints an INFO section with every measured metric
and a FINDINGS section with ``ERR_*`` (integrity) and ``WARN_*`` (semantics)
lines. ``--strict`` exits non-zero when an ERR finding is present, so the
script can gate CI.

Ground truth is ``ast`` plus the exported SQLite/JSONL files. The script does
not import Stitcher, so it also works on a map produced by another checkout.
"""

from __future__ import annotations

import argparse
import ast
import builtins
import collections
import hashlib
import json
import pathlib
import sqlite3
import sys


def pct(part: int, total: int) -> str:
    return f"{part}/{total} = {part / total * 100:.1f}%" if total else "n/a"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("root", nargs="?", default=".")
    parser.add_argument("--map", default=".stitcher/map")
    parser.add_argument(
        "--strict",
        action="store_true",
        help="exit 1 when an ERR finding is present",
    )
    args = parser.parse_args()

    root = pathlib.Path(args.root).resolve()
    mdir = root / args.map
    db = sqlite3.connect(mdir / "index.sqlite")
    problems: list[str] = []
    info: list[str] = []

    # ---------- 1. manifest vs exports ----------
    manifest = json.loads((mdir / "manifest.json").read_text())
    for name, meta in manifest["exports_meta"].items():
        raw = (mdir / meta["path"]).read_bytes()
        rows = sum(1 for _ in raw.splitlines())
        ok = (
            len(raw) == meta["bytes"]
            and rows == meta["rows"]
            and hashlib.sha256(raw).hexdigest() == meta["sha256"]
        )
        info.append(f"export {name:14} rows={rows:6} intact={ok}")
        if not ok:
            problems.append(f"ERR_EXPORT_INTEGRITY {name}")

    # ---------- 2. sqlite vs jsonl ----------
    for table in (
        "files",
        "symbols",
        "scopes",
        "references",
        "edges",
        "edges_unique",
        "scope_bindings",
        "file_imports",
        "impact_files",
    ):
        try:
            count_db = db.execute(f'select count(*) from "{table}"').fetchone()[0]
        except sqlite3.OperationalError:
            problems.append(f"ERR_MISSING_TABLE {table}")
            continue
        export = mdir / "exports" / f"{table}.jsonl"
        if not export.is_file():
            problems.append(f"ERR_MISSING_EXPORT {table}")
            continue
        count_json = sum(1 for _ in export.open())
        info.append(
            f"table  {table:14} sqlite={count_db:6} jsonl={count_json:6} "
            f"match={count_db == count_json}"
        )
        if count_db != count_json:
            problems.append(f"ERR_SQLITE_JSONL_MISMATCH {table}")

    # ---------- 3. coverage ----------
    on_disk = {
        path.relative_to(root).as_posix()
        for path in root.rglob("*.py")
        if not any(
            part in {".venv", ".git", "node_modules", "target", ".stitcher"}
            for part in path.parts
        )
    }
    indexed = {row[0] for row in db.execute("select path from files")}
    info.append(f"coverage .py: {pct(len(on_disk & indexed), len(on_disk))}")
    if on_disk - indexed:
        problems.append(f"ERR_UNINDEXED_FILES {sorted(on_disk - indexed)[:5]}")

    # ---------- 4. referential integrity ----------
    checks = {
        "symbols->files": "select count(*) from symbols where file_id not in (select id from files)",
        "scopes->files": "select count(*) from scopes where file_id not in (select id from files)",
        "scopes->parent": "select count(*) from scopes where parent_id is not null and parent_id not in (select id from scopes)",
        "bindings->scopes": "select count(*) from scope_bindings where scope_id not in (select id from scopes)",
        "refs->source": 'select count(*) from "references" where source_file_id not in (select id from files)',
        "refs->target(known)": 'select count(*) from "references" where target_id is not null and target_id like \'py://%\' and target_id not in (select id from symbols) and target_id not in (select id from files)',
        "symbol.scope_id": "select count(*) from symbols where scope_id is not null and scope_id not in (select id from scopes)",
    }
    for label, query in checks.items():
        count = db.execute(query).fetchone()[0]
        if count:
            problems.append(f"ERR_DANGLING {label} = {count}")
    for label, query in {
        "file path": "select count(*) from (select path from files group by path having count(*)>1)",
        "symbol id": "select count(*) from (select id from symbols group by id having count(*)>1)",
        "scope id": "select count(*) from (select id from scopes group by id having count(*)>1)",
    }.items():
        count = db.execute(query).fetchone()[0]
        if count:
            problems.append(f"ERR_DUPLICATE {label} = {count}")

    # ---------- 5. file size/line fidelity ----------
    bad_files = 0
    for path, lines, size in db.execute("select path,lines,bytes from files"):
        raw = (root / path).read_bytes()
        if len(raw) != size or raw.count(b"\n") not in (lines, lines - 1):
            bad_files += 1
    info.append(f"file bytes/lines mismatches: {bad_files}")
    if bad_files:
        problems.append(f"ERR_FILE_SIZE {bad_files}")

    # ---------- 6. symbol extraction vs AST ----------
    files = dict(db.execute("select id,path from files"))
    found = collections.defaultdict(set)
    for file_id, name, kind, start in db.execute(
        "select file_id,name,kind,start_line from symbols "
        "where kind in ('class','function','method')"
    ):
        found[file_id].add((name, start))

    ast_classes = ast_functions = index_classes = index_functions = 0
    missing: collections.Counter[str] = collections.Counter()
    declared_lines: dict[int, set[int]] = collections.defaultdict(set)
    for file_id, raw in db.execute(
        "select file_id,declarations_json from symbols where declarations_json is not null"
    ):
        for declaration in json.loads(raw):
            declared_lines[file_id].add(declaration["range"]["start"][0])
    for file_id, path in files.items():
        tree = ast.parse((root / path).read_text(encoding="utf-8", errors="replace"))
        parents = {child: node for node in ast.walk(tree) for child in ast.iter_child_nodes(node)}
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef):
                ast_classes += 1
                if (node.name, node.lineno) not in found[file_id]:
                    nested = not isinstance(parents.get(node), ast.Module)
                    missing["class/nested" if nested else "class/toplevel"] += 1
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                ast_functions += 1
                if (node.name, node.lineno) not in found[file_id]:
                    declared = declared_lines.get(file_id, set())
                    decorated_line = (
                        node.decorator_list[0].lineno
                        if node.decorator_list
                        else node.lineno
                    )
                    if node.lineno in declared or decorated_line in declared:
                        continue
                    if isinstance(parents.get(node), ast.ClassDef):
                        missing["method(property?)"] += 1
                    elif not isinstance(parents.get(node), ast.Module):
                        missing["nested closure"] += 1
                    else:
                        missing["toplevel(overload dup?)"] += 1

    index_classes = db.execute("select count(*) from symbols where kind='class'").fetchone()[0]
    index_functions = db.execute(
        "select count(*) from symbols where kind in ('function','method')"
    ).fetchone()[0]
    covered_classes = ast_classes - (
        missing["class/nested"] + missing["class/toplevel"]
    )
    covered_functions = ast_functions - (
        missing["nested closure"]
        + missing["method(property?)"]
        + missing["toplevel(overload dup?)"]
    )
    info.append(
        f"classes  AST={ast_classes} index={index_classes} "
        f"covered={covered_classes} ({pct(covered_classes, ast_classes)})"
    )
    info.append(
        f"functions AST={ast_functions} index={index_functions} "
        f"covered={covered_functions} ({pct(covered_functions, ast_functions)})"
    )
    if covered_classes != ast_classes:
        problems.append(
            f"WARN_SYMBOL_COVERAGE classes={covered_classes}/{ast_classes}"
        )
    if covered_functions != ast_functions:
        problems.append(
            f"WARN_SYMBOL_COVERAGE functions={covered_functions}/{ast_functions}"
        )
    if missing:
        info.append(f"missing defs breakdown: {dict(missing)}")

    scope_kinds = dict(db.execute("select kind,count(*) from scopes group by kind"))
    info.append(f"scopes: {scope_kinds}")

    # ---------- 7. scope ranges ----------
    inverted = db.execute(
        "select count(*) from scopes where kind!='module' and end_line<start_line"
    ).fetchone()[0]
    placeholder = db.execute(
        "select count(*) from scopes where kind='module' and start_line=0 and end_line=0"
    ).fetchone()[0]
    module_count = db.execute("select count(*) from scopes where kind='module'").fetchone()[0]
    info.append(
        f"scopes inverted ranges: {inverted}; module scopes with (0,0) range: "
        f"{placeholder}/{module_count}"
    )
    if inverted:
        problems.append(f"ERR_SCOPE_INVERTED {inverted}")
    if placeholder:
        problems.append(
            f"WARN_MODULE_SCOPE_RANGE placeholder (0,0) on {placeholder}/{module_count} module scopes"
        )

    # ---------- 8. import specifier precision/recall ----------
    def normalize(fqn: str, spec: str, is_init: bool) -> str:
        level = len(spec) - len(spec.lstrip("."))
        rest = spec[level:]
        if level == 0:
            return spec
        parts = fqn.split(".") if is_init else fqn.split(".")[:-1]
        base = parts[: len(parts) - (level - 1)] if level - 1 <= len(parts) else []
        return ".".join(base + ([rest] if rest else []))

    module_fqn = dict(db.execute("select id,module_fqn from files"))
    truth: dict[int, set[str]] = {}
    for file_id, path in files.items():
        tree = ast.parse((root / path).read_text(encoding="utf-8", errors="replace"))
        specs: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                specs.update(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom):
                if node.level:
                    specs.add(
                        normalize(
                            module_fqn[file_id] or "",
                            "." * node.level + (node.module or ""),
                            path.endswith("__init__.py"),
                        )
                    )
                elif node.module:
                    specs.add(node.module)
        truth[file_id] = specs

    indexed_specs = collections.defaultdict(set)
    for file_id, spec in db.execute(
        "select source_file_id, module_specifier from \"references\" "
        "where kind='import_path' and module_specifier is not null"
    ):
        indexed_specs[file_id].add(spec)

    true_positive = false_positive = false_negative = 0
    for file_id, expected in truth.items():
        actual = indexed_specs.get(file_id, set())
        true_positive += len(expected & actual)
        false_positive += len(actual - expected)
        false_negative += len(expected - actual)
    if true_positive or false_positive or false_negative:
        precision = true_positive / (true_positive + false_positive)
        recall = true_positive / (true_positive + false_negative)
        info.append(f"import specifiers: precision={precision:.4f} recall={recall:.4f}")
        if false_positive or false_negative:
            problems.append(
                f"WARN_IMPORT_SPEC_DRIFT fp={false_positive} fn={false_negative}"
            )

    # ---------- 9. edge semantics ----------
    rows = db.execute("select count(*) from edges").fetchone()[0]
    topology = db.execute(
        "select count(*) from (select distinct source,target,kind from edges)"
    ).fetchone()[0]
    exact = db.execute(
        "select count(*) from (select distinct source,target,kind,resolution,"
        "start_line,start_col,end_line,end_col from edges)"
    ).fetchone()[0]
    unique_rows = db.execute("select count(*) from edges_unique").fetchone()[0]
    info.append(
        f"edges rows={rows} topology={topology} exact_rows={exact} "
        f"edges_unique={unique_rows}"
    )
    if unique_rows != topology:
        problems.append(
            f"ERR_EDGES_UNIQUE_DRIFT edges_unique={unique_rows} topology={topology}"
        )
    if exact != rows:
        info.append(f"duplicate exact edge rows: {rows - exact}")

    # ---------- 10. import row amplification ----------
    import_rows = db.execute(
        "select count(*) from \"references\" where kind='import_path'"
    ).fetchone()[0]
    import_statements = db.execute(
        "select count(*) from (select distinct source_file_id,module_specifier,"
        "start_line from \"references\" where kind='import_path')"
    ).fetchone()[0]
    amplification = import_rows / max(import_statements, 1)
    info.append(
        f"import_path rows={import_rows} statements={import_statements} "
        f"amplification={amplification:.2f}x"
    )
    if amplification > 1.2:
        problems.append(f"WARN_IMPORT_AMPLIFICATION {amplification:.2f}x")

    # ---------- 11. namespace collisions ----------
    collisions = db.execute(
        "select module_fqn,count(*) from files group by 1 having count(*)>1 order by 2 desc"
    ).fetchall()
    info.append(f"module_fqn collisions: {collisions}")
    for name, count in collisions:
        references = db.execute(
            "select count(*) from \"references\" where target_fqn=? and kind='import_path'",
            (name,),
        ).fetchone()[0]
        targets = db.execute(
            "select target_id,count(*) from \"references\" where target_fqn=? "
            "and kind='import_path' group by 1",
            (name,),
        ).fetchall()
        info.append(f"  ambiguous '{name}' n={count} refs={references} chosen={targets}")
        if len(targets) == 1 and count > 1:
            problems.append(
                f"WARN_NAMESPACE_COLLISION '{name}' x{count} -> 1 target ({references} refs)"
            )

    # ---------- 12. resolution quality ----------
    resolution = dict(
        db.execute(
            "select resolution,count(*) from \"references\" group by 1 order by 2 desc"
        ).fetchall()
    )
    info.append(f"resolution: {resolution}")
    total = sum(resolution.values())
    not_loaded = resolution.get("internal-not-loaded", 0)
    info.append(
        f"internal-not-loaded: {not_loaded} ({not_loaded / total * 100:.1f}% of refs)"
    )
    reasons = dict(
        db.execute(
            "select coalesce(resolution_reason,'none'),count(*) from \"references\" "
            "where resolution in ('internal-not-loaded','unresolved') group by 1"
        ).fetchall()
    )
    info.append(f"resolution reasons: {reasons}")

    internal_roots = {
        (row[0] or "").split(".")[0] for row in db.execute("select module_fqn from files")
    }
    internal_roots.discard("")
    aliases = db.execute(
        "select count(*), sum(alias_target_id is null) from symbols where kind='alias'"
    ).fetchone()
    internal_missing = db.execute(
        "select count(*) from symbols where kind='alias' and alias_target_id is null "
        "and alias_target_fqn is not null"
    ).fetchone()[0]
    internal_alias_missing = 0
    for (target_fqn,) in db.execute(
        "select alias_target_fqn from symbols where kind='alias' "
        "and alias_target_id is null and alias_target_fqn is not null"
    ):
        if (target_fqn or "").split(".")[0] in internal_roots:
            internal_alias_missing += 1
    info.append(
        f"aliases total={aliases[0]} with_target_id={aliases[0] - aliases[1]} "
        f"missing_external={internal_missing - internal_alias_missing} "
        f"missing_internal={internal_alias_missing}"
    )
    if internal_alias_missing:
        problems.append(f"WARN_ALIAS_TARGET_ID_MISSING internal={internal_alias_missing}")

    # ---------- 13. call graph coverage ----------
    calls = collections.defaultdict(list)
    for file_id, line, name in db.execute(
        "select source_file_id,start_line,local_name from \"references\" "
        "where kind='symbol' and edge_kind='calls'"
    ):
        calls[file_id].append((line, name))
    builtins_set = set(dir(builtins))
    total_calls = hits = 0
    dropped: collections.Counter[str] = collections.Counter()
    for file_id, path in files.items():
        tree = ast.parse((root / path).read_text(encoding="utf-8", errors="replace"))
        file_calls = calls.get(file_id, [])
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            if isinstance(node.func, ast.Name) and node.func.id in builtins_set:
                continue
            total_calls += 1
            candidates: set[str] = set()
            if isinstance(node.func, ast.Name):
                candidates = {node.func.id}
            elif isinstance(node.func, ast.Attribute):
                candidates = {node.func.attr}
                value = node.func.value
                while isinstance(value, ast.Attribute):
                    value = value.value
                if isinstance(value, ast.Name):
                    candidates.add(value.id)
            low, high = node.lineno, node.end_lineno or node.lineno
            if any(
                low <= line <= high and name in candidates
                for line, name in file_calls
            ):
                hits += 1
            else:
                dropped[
                    "attr-on-local/expr"
                    if isinstance(node.func, ast.Attribute)
                    else "bare-name"
                ] += 1
    info.append(
        f"non-builtin call sites: {pct(hits, total_calls)} indexed; "
        f"dropped={dict(dropped)}"
    )

    # ---------- 14. export completeness ----------
    exported = set(manifest["exports"])
    tables = {
        row[0]
        for row in db.execute("select name from sqlite_master where type='table'")
    }
    hidden = tables - exported - {"sqlite_sequence"}
    info.append(f"sqlite tables not exported: {sorted(hidden)}")
    for table in hidden:
        count = db.execute(f'select count(*) from "{table}"').fetchone()[0]
        if count:
            problems.append(f"WARN_TABLE_NOT_EXPORTED {table} ({count} rows)")

    # ---------- report ----------
    print("=== INFO ===")
    for line in info:
        print("  " + line)
    print("\n=== FINDINGS ===")
    errors = [problem for problem in problems if problem.startswith("ERR_")]
    if not problems:
        print("  clean")
    for problem in problems:
        print("  " + problem)
    print(f"\n{len(problems)} finding(s), {len(errors)} error(s)")
    if args.strict and errors:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
