"""End-to-end map-driven refactors.

Each test exports a map, then runs a standalone ``apply.py`` that reads only
the map and source files.  The script never imports Stitcher, which is the
workflow ADR-010 asks for.
"""

from __future__ import annotations

import os
import subprocess
import sys
import textwrap

from stitcher.index.db import DatabaseManager
from stitcher.index.indexer import FileIndexer
from stitcher.index.store import IndexStore
from stitcher.lang.python import PythonAdapter, PythonURIGenerator
from stitcher.analysis.map import MapExporter
from stitcher.test_utils import WorkspaceFactory
from stitcher.workspace import Workspace


FILES = {
    "src/pkg/__init__.py": "from pkg.mod import OldHelper\n",
    "src/pkg/mod.py": "class OldHelper:\n    def run(self):\n        return 1\n",
    "src/pkg/other.py": (
        "from pkg.mod import OldHelper\n"
        "\n"
        "class Other(OldHelper):\n"
        "    pass\n"
    ),
    "src/pkg/app.py": (
        "import os\n"
        "from pkg.mod import OldHelper as Helper\n"
        "from pkg.other import Other\n"
        "\n"
        "def use(value: Other):\n"
        "    helper = Helper()\n"
        "    return helper\n"
    ),
    "src/pkg/legacy.py": (
        "from .missing import Thing\n"
        "from pkg.not_indexed import Absent\n"
    ),
}


def _prepare(tmp_path):
    factory = (
        WorkspaceFactory(tmp_path)
        .with_project_name("pkg")
        .with_config({"scan_paths": ["src"]})
    )
    for path, content in FILES.items():
        factory.with_source(path, content)
    root = factory.build()

    workspace = Workspace(root)
    db = DatabaseManager(root / ".stitcher" / "index" / "index.db")
    db.initialize()
    indexer = FileIndexer(root, IndexStore(db))
    indexer.register_adapter(
        ".py",
        PythonAdapter(root, workspace.get_search_paths(), PythonURIGenerator()),
    )
    indexer.index_files(workspace.discover_files())

    exporter = MapExporter(
        root=root,
        db=db,
        search_paths=workspace.get_search_paths(),
        internal_packages=set(workspace.import_to_source_dirs.keys()),
        generated_at="2026-12-05T00:00:00+08:00",
    )
    exporter.export(root / ".stitcher" / "map", "both")
    return root


def _run_apply(root, script: str) -> None:
    (root / "apply.py").write_text(textwrap.dedent(script), encoding="utf-8")
    env = dict(os.environ)
    env["PYTHONPATH"] = str(root / "src")
    result = subprocess.run(
        [sys.executable, "apply.py"],
        cwd=root,
        env=env,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stdout + result.stderr


RENAME_SCRIPT = r"""
import json
from pathlib import Path

root = Path.cwd()
exports = root / ".stitcher" / "map" / "exports"
target = "py://src/pkg/mod.py#OldHelper"
old, new = "OldHelper", "NewHelper"


def load(name):
    text = (exports / f"{name}.jsonl").read_text(encoding="utf-8")
    return [json.loads(line) for line in text.splitlines()]


symbols = load("symbols")
references = load("references")

sites = set()
for symbol in symbols:
    if symbol["id"] == target:
        start = tuple(symbol["range"]["start"])
        end = tuple(symbol["range"]["end"])
        sites.add((symbol["file_id"], start, end))

for ref in references:
    if ref["target_id"] != target:
        continue
    # Local aliases keep their own name; only the imported name changes.
    is_import_site = (
        ref["edge_kind"] == "imports" and ref["imported_name"] == old
    )
    if ref["local_name"] not in (None, old) and not is_import_site:
        continue
    sites.add(
        (
            ref["source_file_id"],
            tuple(ref["range"]["start"]),
            tuple(ref["range"]["end"]),
        )
    )

by_file = {}
for file_id, start, end in sites:
    by_file.setdefault(file_id, set()).add((start, end))

for file_id, ranges in by_file.items():
    path = root / file_id[len("file:") :]
    text = path.read_text(encoding="utf-8")
    lines = text.splitlines(keepends=True)
    offsets = [0]
    for line in lines:
        offsets.append(offsets[-1] + len(line))

    edits = []
    for (start_line, start_col), (end_line, end_col) in ranges:
        edits.append(
            (offsets[start_line - 1] + start_col, offsets[end_line - 1] + end_col)
        )

    for start, end in sorted(set(edits), reverse=True):
        if text[start:end] != old:
            raise SystemExit(f"unexpected slice {text[start:end]!r} in {path}")
        text = text[:start] + new + text[end:]
    path.write_text(text, encoding="utf-8")
"""


MOVE_SCRIPT = r"""
import json
import shutil
from pathlib import Path

root = Path.cwd()
exports = root / ".stitcher" / "map" / "exports"
old_module = "pkg.mod"
new_module = "pkg.core.mod"


def load(name):
    text = (exports / f"{name}.jsonl").read_text(encoding="utf-8")
    return [json.loads(line) for line in text.splitlines()]


references = load("references")

by_file = {}
for ref in references:
    if ref["kind"] != "import_path":
        continue
    if ref["module_specifier"] != old_module:
        continue
    if ref["target_fqn"] != old_module:
        continue
    by_file.setdefault(ref["source_file_id"], set()).add(
        (tuple(ref["range"]["start"]), tuple(ref["range"]["end"]))
    )

for file_id, ranges in by_file.items():
    path = root / file_id[len("file:") :]
    text = path.read_text(encoding="utf-8")
    lines = text.splitlines(keepends=True)
    offsets = [0]
    for line in lines:
        offsets.append(offsets[-1] + len(line))

    edits = []
    for (start_line, start_col), (end_line, end_col) in ranges:
        edits.append(
            (offsets[start_line - 1] + start_col, offsets[end_line - 1] + end_col)
        )

    for start, end in sorted(set(edits), reverse=True):
        if text[start:end] != old_module:
            raise SystemExit(f"unexpected slice {text[start:end]!r} in {path}")
        text = text[:start] + new_module + text[end:]
    path.write_text(text, encoding="utf-8")

source = root / "src" / "pkg" / "mod.py"
target = root / "src" / "pkg" / "core" / "mod.py"
target.parent.mkdir(parents=True, exist_ok=True)
init = target.parent / "__init__.py"
if not init.exists():
    init.write_text("", encoding="utf-8")
shutil.move(str(source), str(target))
"""


def test_cross_package_rename_with_map_only(tmp_path):
    root = _prepare(tmp_path)
    _run_apply(root, RENAME_SCRIPT)

    assert "class NewHelper" in (root / "src/pkg/mod.py").read_text()
    app = (root / "src/pkg/app.py").read_text()
    assert "from pkg.mod import NewHelper as Helper" in app
    assert "Helper()" in app
    assert "NewHelper()" not in app  # the local alias keeps its name
    other = (root / "src/pkg/other.py").read_text()
    assert "from pkg.mod import NewHelper" in other
    assert "class Other(NewHelper)" in other
    assert "NewHelper" in (root / "src/pkg/__init__.py").read_text()

    env = dict(os.environ)
    env["PYTHONPATH"] = str(root / "src")
    smoke = subprocess.run(
        [sys.executable, "-c", "import pkg; from pkg.other import Other"],
        cwd=root,
        env=env,
        capture_output=True,
        text=True,
    )
    assert smoke.returncode == 0, smoke.stdout + smoke.stderr

    apply_text = (root / "apply.py").read_text()
    assert "import stitcher" not in apply_text


def test_move_file_and_rewrite_imports_with_map_only(tmp_path):
    root = _prepare(tmp_path)
    _run_apply(root, MOVE_SCRIPT)

    assert not (root / "src/pkg/mod.py").exists()
    assert (root / "src/pkg/core/mod.py").exists()
    assert "pkg.core.mod" in (root / "src/pkg/__init__.py").read_text()
    assert "pkg.core.mod" in (root / "src/pkg/app.py").read_text()
    assert "pkg.core.mod" in (root / "src/pkg/other.py").read_text()

    env = dict(os.environ)
    env["PYTHONPATH"] = str(root / "src")
    smoke = subprocess.run(
        [
            sys.executable,
            "-c",
            "import pkg; from pkg.core.mod import OldHelper; "
            "from pkg.other import Other",
        ],
        cwd=root,
        env=env,
        capture_output=True,
        text=True,
    )
    assert smoke.returncode == 0, smoke.stdout + smoke.stderr

    apply_text = (root / "apply.py").read_text()
    assert "import stitcher" not in apply_text
