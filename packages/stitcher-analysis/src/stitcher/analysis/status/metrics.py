from __future__ import annotations

from collections import Counter
from datetime import datetime, timezone
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from typing import Iterable

import networkx as nx

from .models import Finding, StatusReport, StatusSnapshot

MEMBER_KINDS = {"method", "property", "attribute", "constructor", "accessor"}
OWNER_KINDS = {"class", "interface"}
PUBLIC_KINDS = {"class", "function", "component"}
IMPORT_EDGE_KINDS = {"import", "import_path", "export"}


def _p95(values: Iterable[int]) -> int:
    ordered = sorted(values)
    if not ordered:
        return 0
    index = max(0, int(round(0.95 * (len(ordered) - 1))))
    return ordered[index]


def _parent(logical_path: str | None) -> str | None:
    if not logical_path or "." not in logical_path:
        return None
    return logical_path.rsplit(".", 1)[0]


def _build_file_graph(
    snapshot: StatusSnapshot,
    *,
    value_only: bool,
) -> nx.DiGraph:
    graph = nx.DiGraph()
    nodes = {file.path for file in snapshot.files}
    for file in snapshot.files:
        graph.add_node(file.path)
    for ref in snapshot.references:
        if ref.kind not in IMPORT_EDGE_KINDS:
            continue
        if not ref.target_file or ref.target_file == ref.source_file:
            continue
        if ref.source_file not in nodes or ref.target_file not in nodes:
            continue
        if value_only and ref.edge_kind != "value":
            continue
        graph.add_edge(ref.source_file, ref.target_file)
    return graph


def _cycles(graph: nx.DiGraph) -> list[list[str]]:
    components = [
        sorted(component)
        for component in nx.strongly_connected_components(graph)
        if len(component) > 1
    ]
    return sorted(components, key=lambda files: (-len(files), files))


def _finding_id(rule: str, subject: str) -> str:
    return f"{rule}:{subject}"


def _tool_version() -> str:
    try:
        return version("stitcher-cli")
    except PackageNotFoundError:
        return "0.4.0"


def _severity_rank(severity: str) -> int:
    return {"error": 0, "warn": 1, "info": 2}.get(severity, 3)


def analyze(snapshot: StatusSnapshot) -> StatusReport:
    symbols_by_id = {symbol.id: symbol for symbol in snapshot.symbols}

    # --- file metrics -----------------------------------------------------
    file_symbols: Counter[str] = Counter()
    behavioral_symbols: Counter[str] = Counter()
    behavioral_kinds = {"class", "function", "method"}
    if snapshot.language == "typescript":
        behavioral_kinds |= {"variable", "component"}
    for symbol in snapshot.symbols:
        if symbol.kind != "module":
            file_symbols[symbol.file] += 1
        if symbol.kind in behavioral_kinds:
            behavioral_symbols[symbol.file] += 1

    file_bytes = {file.path: file.bytes for file in snapshot.files}
    file_lines = {file.path: file.lines for file in snapshot.files}

    # --- member metrics ---------------------------------------------------
    owner_kind = {
        symbol.logical_path: symbol.kind
        for symbol in snapshot.symbols
        if symbol.kind in OWNER_KINDS and symbol.logical_path
    }
    owner_line = {
        symbol.logical_path: symbol.lineno
        for symbol in snapshot.symbols
        if symbol.kind in OWNER_KINDS and symbol.logical_path
    }
    members: Counter[str] = Counter()
    member_owner: dict[str, str] = {}
    for symbol in snapshot.symbols:
        if symbol.kind not in MEMBER_KINDS:
            continue
        parent = _parent(symbol.logical_path)
        if not parent:
            continue
        members[parent] += 1
        member_owner.setdefault(parent, symbol.file)

    # --- reference metrics ------------------------------------------------
    fan_in_symbols: Counter[str] = Counter()
    fan_in_files: Counter[str] = Counter()
    fan_out_files: Counter[str] = Counter()
    for ref in snapshot.references:
        if ref.target_id:
            fan_in_symbols[ref.target_id] += 1
        if ref.target_file:
            fan_in_files[ref.target_file] += 1
        fan_out_files[ref.source_file] += 1

    internal_references = [
        ref
        for ref in snapshot.references
        if ref.resolution in (None, "internal", "internal-not-loaded")
    ]
    resolved = sum(1 for ref in internal_references if ref.target_id)
    resolution_rate = (
        resolved / len(internal_references) if internal_references else 0.0
    )
    asset_references = sum(
        1 for ref in snapshot.references if ref.resolution == "asset"
    )
    external_references = sum(
        1 for ref in snapshot.references if ref.resolution == "external"
    )
    module_references = [
        ref
        for ref in snapshot.references
        if ref.kind in {"import", "import_path", "export"}
        and ref.resolution not in {"asset", "external"}
    ]
    module_resolved = sum(1 for ref in module_references if ref.target_id)
    module_resolution_rate = (
        module_resolved / len(module_references) if module_references else 0.0
    )
    test_ratio = (
        snapshot.test_reference_count / snapshot.all_reference_count
        if snapshot.all_reference_count
        else 0.0
    )

    # --- cycles -----------------------------------------------------------
    graph_all = _build_file_graph(snapshot, value_only=False)
    cycles_all = _cycles(graph_all)
    if snapshot.type_split:
        graph_value = _build_file_graph(snapshot, value_only=True)
        cycles_value = _cycles(graph_value)
    else:
        cycles_value = cycles_all

    # --- orphans ----------------------------------------------------------
    orphans = [
        symbol
        for symbol in snapshot.symbols
        if symbol.public
        and symbol.kind in PUBLIC_KINDS
        and (not symbol.logical_path or "." not in symbol.logical_path)
        and fan_in_symbols.get(symbol.id, 0) == 0
    ]
    orphans.sort(key=lambda symbol: (symbol.file, symbol.lineno, symbol.name))

    # --- thresholds -------------------------------------------------------
    file_symbol_threshold = 30
    file_line_threshold = 400
    fan_in_threshold = max(10, _p95(fan_in_files.values()))
    fan_out_threshold = max(10, _p95(fan_out_files.values()))
    class_threshold = 20
    interface_threshold = 40

    findings: list[Finding] = []

    top_files = sorted(
        file_symbols.items(), key=lambda item: (-item[1], item[0])
    )
    god_file_count = 0
    for path, count in top_files:
        behavior = behavioral_symbols.get(path, 0)
        lines = file_lines.get(path, 0)
        if lines < file_line_threshold and behavior < file_symbol_threshold:
            continue
        findings.append(
            Finding(
                id=_finding_id("god-file", path),
                rule="god-file",
                severity="warn",
                subject={"kind": "file", "path": path},
                metrics={
                    "symbols": count,
                    "behavioral_symbols": behavior,
                    "bytes": file_bytes.get(path, 0),
                    "lines": lines,
                    "line_threshold": file_line_threshold,
                    "behavior_threshold": file_symbol_threshold,
                },
                evidence=[{"file": path, "line": 1}],
                suggestion=(
                    "文件承载的职责过多，考虑按职责拆分；"
                    f"当前 {lines} 行 / {behavior} 个行为符号。"
                ),
            )
        )
        god_file_count += 1
        if god_file_count >= 10:
            break

    for name, count in sorted(members.items(), key=lambda item: (-item[1], item[0])):
        kind = owner_kind.get(name)
        if kind == "class" and count >= class_threshold:
            findings.append(
                Finding(
                    id=_finding_id("god-class", name),
                    rule="god-class",
                    severity="warn",
                    subject={"kind": "class", "name": name},
                    metrics={"members": count, "threshold": class_threshold},
                    evidence=[
                        {
                            "file": member_owner.get(name, ""),
                            "line": owner_line.get(name, 0),
                        }
                    ],
                    suggestion=(
                        "类承担的职责过多，考虑拆分或提取协作对象；"
                        f"当前 {count} 个成员（阈值 {class_threshold}）。"
                    ),
                )
            )
        elif kind == "interface" and count >= interface_threshold:
            findings.append(
                Finding(
                    id=_finding_id("god-interface", name),
                    rule="god-interface",
                    severity="info",
                    subject={"kind": "interface", "name": name},
                    metrics={"members": count, "threshold": interface_threshold},
                    evidence=[
                        {
                            "file": member_owner.get(name, ""),
                            "line": owner_line.get(name, 0),
                        }
                    ],
                    suggestion=(
                        "数据契约字段过多，考虑拆分或组合；"
                        f"当前 {count} 个字段（阈值 {interface_threshold}）。"
                    ),
                )
            )

    value_cycle_sets = [set(cycle) for cycle in cycles_value]
    cycle_kinds: dict[tuple[str, ...], str] = {}
    for cycle in cycles_all:
        cycle_set = set(cycle)
        if cycle_set in value_cycle_sets:
            kind = "value"
        elif any(value_set <= cycle_set for value_set in value_cycle_sets):
            kind = "mixed"
        else:
            kind = "type"
        cycle_kinds[tuple(cycle)] = kind
        has_value = kind in {"value", "mixed"}
        findings.append(
            Finding(
                id=_finding_id("cycle", "|".join(cycle)),
                rule="cycle",
                severity="error" if has_value else "warn",
                subject={"kind": "cycle", "files": cycle},
                metrics={"files": len(cycle), "kind": kind},
                evidence=[{"file": path, "line": 1} for path in cycle],
                suggestion=(
                    "包含运行时依赖环，优先处理 value 边：先断开最短的一条边，"
                    "或引入接口反转。"
                    if kind == "mixed"
                    else (
                        "运行时依赖环优先处理：先断开环中最短的一条边，"
                        "或引入接口反转。"
                        if kind == "value"
                        else "仅类型依赖环：可用 import type / 类型下沉消除。"
                    )
                ),
            )
        )

    if orphans:
        findings.append(
            Finding(
                id="orphan-export:all",
                rule="orphan-export",
                severity="info",
                subject={"kind": "workspace"},
                metrics={"count": len(orphans)},
                evidence=[
                    {
                        "file": symbol.file,
                        "line": symbol.lineno,
                        "symbol": symbol.canonical_fqn or symbol.name,
                    }
                    for symbol in orphans[:10]
                ],
                suggestion=(
                    "确认这些公开符号是否仍被使用；若无外部使用，考虑删除或降级为私有。"
                ),
            )
        )

    hub_count = 0
    for path, count in sorted(
        fan_in_files.items(), key=lambda item: (-item[1], item[0])
    ):
        if count < fan_in_threshold or fan_out_files.get(path, 0) < fan_out_threshold:
            continue
        findings.append(
            Finding(
                id=_finding_id("unstable-hub", path),
                rule="unstable-hub",
                severity="warn",
                subject={"kind": "file", "path": path},
                metrics={
                    "fan_in": count,
                    "fan_out": fan_out_files.get(path, 0),
                },
                evidence=[{"file": path, "line": 1}],
                suggestion=(
                    "同时具有高扇入和高扇出：考虑抽出稳定接口，"
                    "或把部分依赖下沉到更小的模块。"
                ),
            )
        )
        hub_count += 1
        if hub_count >= 5:
            break

    if test_ratio > 0.4:
        findings.append(
            Finding(
                id="test-heavy:workspace",
                rule="test-heavy",
                severity="info",
                subject={"kind": "workspace"},
                metrics={"test_reference_ratio": round(test_ratio, 4)},
                evidence=[],
                suggestion=(
                    "测试引用占比超过 40%，状态指标可能被测试放大；"
                    "默认已排除测试，可用 --include-tests 对比。"
                ),
            )
        )

    findings.sort(
        key=lambda finding: (
            _severity_rank(finding.severity),
            finding.rule,
            finding.id,
        )
    )

    top_fan_in_symbols = [
        {
            "fqn": symbols_by_id[symbol_id].canonical_fqn
            or symbols_by_id[symbol_id].name,
            "kind": symbols_by_id[symbol_id].kind,
            "file": symbols_by_id[symbol_id].file,
            "refs": count,
        }
        for symbol_id, count in sorted(
            fan_in_symbols.items(), key=lambda item: (-item[1], item[0])
        )
        if symbol_id in symbols_by_id
        and symbols_by_id[symbol_id].kind
        not in {"module", "alias", "variable", "property"}
    ][:10]

    top_fan_in_files = [
        {"path": path, "refs": count}
        for path, count in sorted(
            fan_in_files.items(), key=lambda item: (-item[1], item[0])
        )
    ][:10]

    top_fan_out_files = [
        {"path": path, "refs": count}
        for path, count in sorted(
            fan_out_files.items(), key=lambda item: (-item[1], item[0])
        )
    ][:10]

    top_classes = [
        {"name": name, "file": member_owner.get(name, ""), "members": count}
        for name, count in sorted(
            members.items(), key=lambda item: (-item[1], item[0])
        )
        if owner_kind.get(name) == "class"
    ][:10]

    top_interfaces = [
        {"name": name, "file": member_owner.get(name, ""), "members": count}
        for name, count in sorted(
            members.items(), key=lambda item: (-item[1], item[0])
        )
        if owner_kind.get(name) == "interface"
    ][:10]

    summary = {
        "files": len(snapshot.files),
        "symbols": len(snapshot.symbols),
        "references": len(snapshot.references),
        "all_files": snapshot.all_file_count,
        "all_references": snapshot.all_reference_count,
        "resolved_references": resolved,
        "resolution_rate": round(resolution_rate, 4),
        "module_resolved_references": module_resolved,
        "module_resolution_rate": round(module_resolution_rate, 4),
        "asset_references": asset_references,
        "external_references": external_references,
        "test_files": snapshot.test_file_count,
        "test_reference_ratio": round(test_ratio, 4),
        "cycles_all": len(cycles_all),
        "cycles_value": len(cycles_value),
        "type_split": snapshot.type_split,
    }

    metrics = {
        "top_files_by_symbols": [
            {
                "path": path,
                "symbols": count,
                "lines": file_lines.get(path, 0),
                "bytes": file_bytes.get(path, 0),
            }
            for path, count in top_files[:10]
        ],
        "top_classes_by_members": top_classes,
        "top_interfaces_by_members": top_interfaces,
        "top_fan_in_files": top_fan_in_files,
        "top_fan_in_symbols": top_fan_in_symbols,
        "top_fan_out_files": top_fan_out_files,
        "cycles_all": [
            {"files": cycle, "kind": cycle_kinds.get(tuple(cycle), "type")}
            for cycle in cycles_all
        ],
        "cycles_value": [{"files": cycle} for cycle in cycles_value],
        "orphan_exports": [
            {
                "fqn": symbol.canonical_fqn or symbol.name,
                "file": symbol.file,
                "line": symbol.lineno,
            }
            for symbol in orphans[:20]
        ],
    }

    return StatusReport(
        schema="stitcher.status.v1",
        workspace=Path(snapshot.root).name,
        language=snapshot.language,
        generated_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
        summary=summary,
        findings=findings,
        metrics=metrics,
        git_commit=snapshot.git_commit,
        git_dirty=snapshot.git_dirty,
        tool_version=_tool_version(),
    )
