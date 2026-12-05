import pytest

from stitcher.analysis.semantic import SemanticGraph
from stitcher.refactor.planning import PlanResolver
from stitcher.refactor.types import RefactorContext
from stitcher.spec import PlanError, PlanOperation, hash_file
from stitcher.test_utils import WorkspaceFactory, create_populated_index
from stitcher.workspace import Workspace


def _context(project_root, package: str = "mypkg") -> RefactorContext:
    index_store = create_populated_index(project_root)
    workspace = Workspace(root_path=project_root)
    graph = SemanticGraph(workspace=workspace, index_store=index_store)
    graph.load(package)
    return RefactorContext(workspace=workspace, graph=graph)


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


def test_rename_symbol_resolves_definition_and_references(tmp_path):
    project_root = _rename_workspace(tmp_path)
    plan = PlanResolver(_context(project_root)).resolve(
        [PlanOperation.rename_symbol("mypkg.core.Old", "mypkg.core.New")]
    )

    assert plan.renames == {"mypkg.core.Old": "mypkg.core.New"}
    assert plan.moves == []
    assert {site.file for site in plan.sites} == {"mypkg/core.py", "mypkg/app.py"}

    core_site = next(site for site in plan.sites if site.file == "mypkg/core.py")
    assert core_site.kind == "definition"
    assert core_site.old_text == "Old"

    app_sites = [site for site in plan.sites if site.file == "mypkg/app.py"]
    assert len(app_sites) == 2
    assert all(site.kind == "reference" for site in app_sites)

    for item in plan.files:
        assert item.content_hash == hash_file(project_root / item.path)


def test_move_file_resolves_imports(tmp_path):
    project_root = (
        WorkspaceFactory(tmp_path)
        .with_pyproject(".")
        .with_source("mypkg/__init__.py", "")
        .with_source("mypkg/old.py", "class A:\n    pass\n")
        .with_source("mypkg/app.py", "from mypkg.old import A\n\nx = A()\n")
        .build()
    )
    plan = PlanResolver(_context(project_root)).resolve(
        [PlanOperation.move_file("mypkg/old.py", "mypkg/new.py")]
    )

    assert [move.to_dict() for move in plan.moves] == [
        {
            "src": "mypkg/old.py",
            "dst": "mypkg/new.py",
            "content_hash": hash_file(project_root / "mypkg/old.py"),
        }
    ]
    assert plan.renames == {
        "mypkg.old": "mypkg.new",
        "mypkg.old.A": "mypkg.new.A",
    }

    import_site = next(
        site
        for site in plan.sites
        if site.file == "mypkg/app.py" and site.kind == "import"
    )
    assert import_site.old_text == "mypkg.old"
    assert import_site.old == "mypkg.old"


def test_unknown_symbol_is_rejected(tmp_path):
    project_root = _rename_workspace(tmp_path)

    with pytest.raises(PlanError, match="no resolved sites"):
        PlanResolver(_context(project_root)).resolve(
            [PlanOperation.rename_symbol("mypkg.core.Missing", "mypkg.core.Other")]
        )


def test_existing_move_destination_is_rejected(tmp_path):
    project_root = _rename_workspace(tmp_path)
    (project_root / "mypkg" / "new.py").write_text("", encoding="utf-8")

    with pytest.raises(PlanError, match="destination already exists"):
        PlanResolver(_context(project_root)).resolve(
            [PlanOperation.move_file("mypkg/core.py", "mypkg/new.py")]
        )


@pytest.mark.parametrize(
    "operation",
    [
        PlanOperation.move_file("/abs/path.py", "mypkg/new.py"),
        PlanOperation.move_file("mypkg/core.py", "../escape.py"),
        PlanOperation.rename_symbol("mypkg.core.Old", "mypkg.core.Old"),
    ],
)
def test_invalid_operations_are_rejected(tmp_path, operation):
    project_root = _rename_workspace(tmp_path)
    resolver = PlanResolver(_context(project_root))

    with pytest.raises(PlanError):
        resolver.resolve([operation])
