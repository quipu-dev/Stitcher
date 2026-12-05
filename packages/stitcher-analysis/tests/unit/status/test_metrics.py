from __future__ import annotations

from stitcher.analysis.status import (
    FileInfo,
    ReferenceInfo,
    StatusSnapshot,
    SymbolInfo,
    analyze,
    is_test_path,
)


def _symbol(
    symbol_id: str,
    file: str,
    name: str,
    kind: str,
    *,
    logical_path: str | None = None,
    lineno: int = 1,
    public: bool = True,
) -> SymbolInfo:
    return SymbolInfo(
        id=symbol_id,
        file=file,
        name=name,
        kind=kind,
        logical_path=logical_path,
        canonical_fqn=f"{file}#{logical_path or name}",
        lineno=lineno,
        end_lineno=lineno,
        public=public,
    )


def _python_snapshot() -> StatusSnapshot:
    files = [
        FileInfo("pkg/a.py", "python", bytes=100, lines=500),
        FileInfo("pkg/b.py", "python", bytes=80, lines=8),
        FileInfo("pkg/c.py", "python", bytes=60, lines=6),
        FileInfo("tests/test_a.py", "python", bytes=40, lines=4, is_test=True),
    ]
    symbols = [
        _symbol("py://pkg/a.py#A", "pkg/a.py", "A", "class", logical_path="A"),
        _symbol(
            "py://pkg/a.py#used",
            "pkg/a.py",
            "used",
            "function",
            logical_path="used",
        ),
        _symbol(
            "py://pkg/a.py#dead",
            "pkg/a.py",
            "dead",
            "function",
            logical_path="dead",
        ),
        _symbol(
            "py://pkg/c.py#caller",
            "pkg/c.py",
            "caller",
            "function",
            logical_path="caller",
        ),
        _symbol(
            "py://tests/test_a.py#test_x",
            "tests/test_a.py",
            "test_x",
            "function",
            logical_path="test_x",
        ),
    ]
    for index in range(21):
        symbols.append(
            _symbol(
                f"py://pkg/a.py#A.m{index}",
                "pkg/a.py",
                f"m{index}",
                "method",
                logical_path=f"A.m{index}",
            )
        )

    references = [
        # a <-> c: value cycle
        ReferenceInfo("pkg/a.py", "import_path", target_file="pkg/c.py"),
        ReferenceInfo("pkg/c.py", "import_path", target_file="pkg/a.py"),
        # used is referenced, dead is not
        ReferenceInfo("pkg/b.py", "symbol", target_id="py://pkg/a.py#used"),
        ReferenceInfo("pkg/b.py", "symbol", target_id="py://pkg/a.py#A"),
        # test-only reference should not be part of the analyzed graph
        ReferenceInfo(
            "tests/test_a.py",
            "import_path",
            target_file="pkg/a.py",
        ),
    ]

    return StatusSnapshot(
        root="/tmp/demo",
        language="python",
        files=files[:3],
        symbols=[s for s in symbols if not s.file.startswith("tests/")],
        references=[r for r in references if not r.source_file.startswith("tests/")],
        type_split=False,
        all_file_count=4,
        all_reference_count=5,
        test_file_count=1,
        test_reference_count=1,
    )


def test_is_test_path() -> None:
    assert is_test_path("tests/test_a.py", "python")
    assert is_test_path("pkg/test_a.py", "python")
    assert is_test_path("src/__tests__/a.test.ts", "typescript")
    assert is_test_path("src/a.spec.tsx", "typescript")
    assert not is_test_path("src/a.py", "python")
    assert not is_test_path("src/a.ts", "typescript")


def test_analyze_python_findings() -> None:
    report = analyze(_python_snapshot())

    assert report.schema == "stitcher.status.v1"
    assert report.language == "python"
    assert report.summary["files"] == 3
    assert report.summary["test_files"] == 1
    assert report.summary["cycles_all"] == 1
    assert report.summary["cycles_value"] == 1
    assert report.summary["type_split"] is False

    rules = {finding.rule for finding in report.findings}
    assert "god-class" in rules
    assert "god-file" in rules
    assert "cycle" in rules
    assert "orphan-export" in rules

    cycle = next(f for f in report.findings if f.rule == "cycle")
    assert cycle.severity == "error"
    assert cycle.subject["files"] == ["pkg/a.py", "pkg/c.py"]

    orphan_finding = next(f for f in report.findings if f.rule == "orphan-export")
    orphan_files = {item["file"] for item in orphan_finding.evidence}
    assert "pkg/a.py" in orphan_files
    # test symbols are excluded from the snapshot and findings
    assert "tests/test_a.py" not in orphan_files


def test_analyze_type_only_cycle() -> None:
    files = [
        FileInfo("src/a.ts", "typescript", bytes=10, lines=1),
        FileInfo("src/b.ts", "typescript", bytes=10, lines=1),
    ]
    symbols = [
        _symbol("ts://src/a.ts#a", "src/a.ts", "a", "function"),
        _symbol("ts://src/b.ts#b", "src/b.ts", "b", "function"),
    ]
    references = [
        ReferenceInfo(
            "src/a.ts",
            "import",
            target_id="ts://src/b.ts#b",
            target_file="src/b.ts",
            edge_kind="value",
        ),
        ReferenceInfo(
            "src/b.ts",
            "import",
            target_id="ts://src/a.ts#a",
            target_file="src/a.ts",
            edge_kind="type",
        ),
    ]
    report = analyze(
        StatusSnapshot(
            root="/tmp/demo-ts",
            language="typescript",
            files=files,
            symbols=symbols,
            references=references,
            type_split=True,
        )
    )

    assert report.summary["cycles_all"] == 1
    assert report.summary["cycles_value"] == 0
    cycle = next(f for f in report.findings if f.rule == "cycle")
    assert cycle.severity == "warn"
    assert cycle.metrics["kind"] == "type"


def test_analyze_mixed_cycle_is_error() -> None:
    files = [
        FileInfo("src/a.ts", "typescript", bytes=10, lines=1),
        FileInfo("src/b.ts", "typescript", bytes=10, lines=1),
        FileInfo("src/c.ts", "typescript", bytes=10, lines=1),
    ]
    symbols = [
        _symbol("ts://src/a.ts#a", "src/a.ts", "a", "function"),
        _symbol("ts://src/b.ts#b", "src/b.ts", "b", "function"),
        _symbol("ts://src/c.ts#c", "src/c.ts", "c", "function"),
    ]
    references = [
        ReferenceInfo(
            "src/a.ts", "import", target_id="ts://src/b.ts#b",
            target_file="src/b.ts", edge_kind="value",
        ),
        ReferenceInfo(
            "src/b.ts", "import", target_id="ts://src/a.ts#a",
            target_file="src/a.ts", edge_kind="value",
        ),
        ReferenceInfo(
            "src/b.ts", "import", target_id="ts://src/c.ts#c",
            target_file="src/c.ts", edge_kind="value",
        ),
        ReferenceInfo(
            "src/c.ts", "import", target_id="ts://src/a.ts#a",
            target_file="src/a.ts", edge_kind="type",
        ),
    ]
    report = analyze(
        StatusSnapshot(
            root="/tmp/demo-mixed",
            language="typescript",
            files=files,
            symbols=symbols,
            references=references,
            type_split=True,
        )
    )

    assert report.summary["cycles_all"] == 1
    assert report.summary["cycles_value"] == 1
    cycle = next(f for f in report.findings if f.rule == "cycle")
    assert cycle.metrics["kind"] == "mixed"
    assert cycle.severity == "error"
