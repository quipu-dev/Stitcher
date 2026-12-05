import ast
import subprocess
import sys

from stitcher.analysis.semantic import SemanticGraph
from stitcher.refactor.emission import ScaffoldEmitter
from stitcher.refactor.planning import PlanResolver
from stitcher.refactor.types import RefactorContext
from stitcher.spec import PlanOperation
from stitcher.test_utils import WorkspaceFactory, create_populated_index
from stitcher.workspace import Workspace


def _context(project_root) -> RefactorContext:
    index_store = create_populated_index(project_root)
    workspace = Workspace(root_path=project_root)
    graph = SemanticGraph(workspace=workspace, index_store=index_store)
    graph.load("mypkg")
    return RefactorContext(workspace=workspace, graph=graph)


def _emit(project_root, operations):
    plan = PlanResolver(_context(project_root)).resolve(operations)
    out_dir = project_root / "scripts" / "refactor" / "test"
    ScaffoldEmitter(plan).emit(out_dir, project_root)
    return out_dir, plan


def _run(project_root, out_dir, *args):
    return subprocess.run(
        [sys.executable, str(out_dir / "apply.py"), "--root", str(project_root), *args],
        cwd=str(project_root),
        capture_output=True,
        text=True,
    )


def _rename_workspace(tmp_path):
    return (
        WorkspaceFactory(tmp_path)
        .with_pyproject(".")
        .with_source("mypkg/__init__.py", "")
        .with_source("mypkg/core.py", "class Old:\n    pass\n")
        .with_source(
            "mypkg/app.py",
            "from mypkg.core import Old\n\nvalue = Old()\n",
        )
        .build()
    )


def _assert_no_stitcher_import(path):
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            assert all(
                not alias.name.startswith("stitcher") for alias in node.names
            ), f"{path} imports stitcher"
        elif isinstance(node, ast.ImportFrom):
            assert not (node.module or "").startswith(
                "stitcher"
            ), f"{path} imports stitcher"


def test_generated_script_is_independent(tmp_path):
    project_root = _rename_workspace(tmp_path)
    out_dir, _ = _emit(
        project_root,
        [PlanOperation.rename_symbol("mypkg.core.Old", "mypkg.core.New")],
    )

    assert {path.name for path in out_dir.iterdir()} == {
        "README.md",
        "plan.json",
        "core.py",
        "apply.py",
    }
    _assert_no_stitcher_import(out_dir / "core.py")
    _assert_no_stitcher_import(out_dir / "apply.py")


def test_dry_run_does_not_write(tmp_path):
    project_root = _rename_workspace(tmp_path)
    out_dir, _ = _emit(
        project_root,
        [PlanOperation.rename_symbol("mypkg.core.Old", "mypkg.core.New")],
    )

    result = _run(project_root, out_dir)

    assert result.returncode == 0, result.stderr
    assert "-class Old:" in result.stdout
    assert "+class New:" in result.stdout
    assert "dry-run" in result.stdout
    assert "Old" in (project_root / "mypkg" / "core.py").read_text()
    assert "Old" in (project_root / "mypkg" / "app.py").read_text()


def test_apply_renames_definition_and_usage(tmp_path):
    project_root = _rename_workspace(tmp_path)
    out_dir, _ = _emit(
        project_root,
        [PlanOperation.rename_symbol("mypkg.core.Old", "mypkg.core.New")],
    )

    result = _run(project_root, out_dir, "--apply")

    assert result.returncode == 0, result.stderr
    assert "class New:" in (project_root / "mypkg" / "core.py").read_text()
    assert (
        "from mypkg.core import New"
        in (project_root / "mypkg" / "app.py").read_text()
    )
    assert "value = New()" in (project_root / "mypkg" / "app.py").read_text()


def test_stale_hash_aborts_without_writing(tmp_path):
    project_root = _rename_workspace(tmp_path)
    out_dir, _ = _emit(
        project_root,
        [PlanOperation.rename_symbol("mypkg.core.Old", "mypkg.core.New")],
    )
    app = project_root / "mypkg" / "app.py"
    app.write_text(app.read_text() + "# changed after planning\n", encoding="utf-8")

    result = _run(project_root, out_dir, "--apply")

    assert result.returncode == 2
    assert "aborting" in result.stderr
    assert "stale file" in result.stderr
    assert "Old" in (project_root / "mypkg" / "core.py").read_text()
    assert "New" not in (project_root / "mypkg" / "core.py").read_text()


def test_apply_moves_file_and_rewrites_imports(tmp_path):
    project_root = (
        WorkspaceFactory(tmp_path)
        .with_pyproject(".")
        .with_source("mypkg/__init__.py", "")
        .with_source("mypkg/old.py", "class A:\n    pass\n")
        .with_source("mypkg/app.py", "from mypkg.old import A\n\nx = A()\n")
        .build()
    )
    out_dir, _ = _emit(
        project_root, [PlanOperation.move_file("mypkg/old.py", "mypkg/new.py")]
    )

    result = _run(project_root, out_dir, "--apply")

    assert result.returncode == 0, result.stderr
    assert not (project_root / "mypkg" / "old.py").exists()
    assert (project_root / "mypkg" / "new.py").exists()
    assert (
        "from mypkg.new import A"
        in (project_root / "mypkg" / "app.py").read_text()
    )
