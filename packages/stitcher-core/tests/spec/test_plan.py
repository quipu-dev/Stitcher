import json

import pytest

from stitcher.spec import (
    PLAN_SCHEMA_VERSION,
    EditPlan,
    PlanError,
    PlanFile,
    PlanMove,
    PlanOperation,
    PlanScaffold,
    PlanSite,
    hash_text,
)


def _plan() -> EditPlan:
    return EditPlan(
        tool_version="0.1.0",
        generated_at="2026-12-05T19:00:00+08:00",
        workspace="demo",
        git_commit="abc1234",
        git_dirty=False,
        operations=[
            PlanOperation.rename_symbol("pkg.core.Old", "pkg.core.New"),
            PlanOperation.move_file("pkg/old.py", "pkg/new.py"),
        ],
        renames={"pkg.core.Old": "pkg.core.New"},
        files=[PlanFile(path="pkg/core.py", content_hash=hash_text("class Old: pass\n"))],
        moves=[
            PlanMove(
                src="pkg/old.py",
                dst="pkg/new.py",
                content_hash=hash_text("class Old: pass\n"),
            )
        ],
        scaffolds=[PlanScaffold(path="pkg/__init__.py")],
        sites=[
            PlanSite(
                file="pkg/core.py",
                start=(1, 6),
                end=(1, 9),
                kind="definition",
                old="pkg.core.Old",
                new="pkg.core.New",
                old_text="Old",
                content_hash=hash_text("class Old: pass\n"),
            )
        ],
    )


def test_plan_json_round_trip():
    plan = _plan()
    payload = json.loads(plan.to_json())

    assert payload["version"] == PLAN_SCHEMA_VERSION
    assert payload["git"] == {"commit": "abc1234", "dirty": False}
    assert payload["sites"][0]["start"] == [1, 6]

    restored = EditPlan.from_json(plan.to_json())
    assert restored.to_dict() == plan.to_dict()


def test_plan_rejects_unknown_version():
    payload = _plan().to_dict()
    payload["version"] = 99

    with pytest.raises(PlanError, match="unsupported plan version"):
        EditPlan.from_dict(payload)


def test_plan_rejects_empty_operations():
    plan = EditPlan()

    with pytest.raises(PlanError, match="no operations"):
        plan.validate()


@pytest.mark.parametrize("path", ["/etc/passwd", "../outside.py"])
def test_plan_rejects_non_relative_paths(path):
    with pytest.raises(PlanError):
        PlanFile.from_dict({"path": path, "content_hash": "sha256:0"})


def test_plan_rejects_conflicting_rename_destinations():
    plan = _plan()
    plan.moves = [
        PlanMove(src="a.py", dst="same.py", content_hash="sha256:0"),
        PlanMove(src="b.py", dst="same.py", content_hash="sha256:1"),
    ]

    with pytest.raises(PlanError, match="duplicate move destinations"):
        plan.validate()


def test_hash_text_is_stable_and_prefixed():
    assert hash_text("abc").startswith("sha256:")
    assert hash_text("abc") == hash_text("abc")
    assert hash_text("abc") != hash_text("abd")
