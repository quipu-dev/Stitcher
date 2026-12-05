from __future__ import annotations

import json
from typing import Any

from .models import StatusReport


def to_json(report: StatusReport) -> str:
    return json.dumps(report.to_dict(), ensure_ascii=False, indent=2)


def _table(headers: list[str], rows: list[list[Any]]) -> list[str]:
    lines = [
        "| " + " | ".join(headers) + " |",
        "|" + "|".join(["---"] * len(headers)) + "|",
    ]
    for row in rows:
        lines.append("| " + " | ".join(str(cell) for cell in row) + " |")
    return lines


def to_markdown(report: StatusReport) -> str:
    summary = report.summary
    lines: list[str] = [
        f"# 代码库状态：{report.workspace}",
        "",
        f"- 语言：`{report.language}`",
        f"- 生成时间：{report.generated_at}",
        f"- 工具版本：`{report.tool_version}`",
        f"- Commit：`{report.git_commit or 'unknown'}`"
        f"（{'dirty' if report.git_dirty else 'clean' if report.git_dirty is False else 'unknown'}）",
        f"- Schema：`{report.schema}`",
        "",
        "## 概览",
        "",
    ]
    lines.extend(
        _table(
            ["指标", "数值"],
            [
                ["文件", summary["files"]],
                ["符号", summary["symbols"]],
                ["引用", summary["references"]],
                ["已解析引用", summary["resolved_references"]],
                ["引用解析率", f"{summary['resolution_rate']:.1%}"],
                ["模块解析率", f"{summary.get('module_resolution_rate', 0):.1%}"],
                ["测试文件", summary["test_files"]],
                ["测试引用占比", f"{summary['test_reference_ratio']:.1%}"],
                ["环（全部边）", summary["cycles_all"]],
                ["环（value-only）", summary["cycles_value"]],
                ["type/value 分边", "是" if summary["type_split"] else "否"],
            ],
        )
    )
    lines.append("")

    lines.extend(["## 发现", ""])
    if not report.findings:
        lines.append("无。")
        lines.append("")
    else:
        lines.extend(
            _table(
                ["严重度", "规则", "对象", "证据", "建议"],
                [
                    [
                        finding.severity,
                        f"`{finding.rule}`",
                        _subject(finding.subject),
                        _evidence(finding.evidence),
                        finding.suggestion,
                    ]
                    for finding in report.findings
                ],
            )
        )
        lines.append("")

    metrics = report.metrics
    lines.extend(["## 文件（按符号数）", ""])
    lines.extend(
        _table(
            ["文件", "符号", "行数", "字节"],
            [
                [
                    f"`{item['path']}`",
                    item["symbols"],
                    item["lines"],
                    item["bytes"],
                ]
                for item in metrics["top_files_by_symbols"]
            ],
        )
    )
    lines.append("")

    if metrics["top_classes_by_members"]:
        lines.extend(["## 类（按成员数）", ""])
        lines.extend(
            _table(
                ["类", "文件", "成员数"],
                [
                    [f"`{item['name']}`", f"`{item['file']}`", item["members"]]
                    for item in metrics["top_classes_by_members"]
                ],
            )
        )
        lines.append("")

    if metrics["top_interfaces_by_members"]:
        lines.extend(["## 接口（按字段数）", ""])
        lines.extend(
            _table(
                ["接口", "文件", "字段数"],
                [
                    [f"`{item['name']}`", f"`{item['file']}`", item["members"]]
                    for item in metrics["top_interfaces_by_members"]
                ],
            )
        )
        lines.append("")

    lines.extend(["## Fan-in（文件）", ""])
    lines.extend(
        _table(
            ["文件", "引用数"],
            [
                [f"`{item['path']}`", item["refs"]]
                for item in metrics["top_fan_in_files"]
            ],
        )
    )
    lines.append("")

    lines.extend(["## Fan-in（符号）", ""])
    lines.extend(
        _table(
            ["符号", "种类", "文件", "引用数"],
            [
                [
                    f"`{item['fqn']}`",
                    item["kind"],
                    f"`{item['file']}`",
                    item["refs"],
                ]
                for item in metrics["top_fan_in_symbols"]
            ],
        )
    )
    lines.append("")

    if metrics["cycles_all"]:
        lines.extend(["## 环", ""])
        for item in metrics["cycles_all"]:
            marker = item.get("kind", "type")
            lines.append(
                f"- ({marker}, {len(item['files'])} 文件) "
                + " → ".join(f"`{path}`" for path in item["files"])
            )
        lines.append("")

    if metrics["orphan_exports"]:
        lines.extend(["## 无引用的公开符号（Top 20）", ""])
        lines.extend(
            _table(
                ["符号", "文件", "行"],
                [
                    [f"`{item['fqn']}`", f"`{item['file']}`", item["line"]]
                    for item in metrics["orphan_exports"]
                ],
            )
        )
        lines.append("")

    lines.extend(["## 说明", ""])
    lines.append("- 默认排除测试文件与测试引用；使用 `--include-tests` 可对比。")
    if not summary["type_split"]:
        lines.append(
            "- Python 适配器当前不产生 type-only 边；`cycles_value` 与 `cycles_all` 相同。"
        )
    lines.append("- 路径均为仓库相对路径；报告不包含主机绝对路径。")
    lines.append("")

    return "\n".join(lines)


def _subject(subject: dict[str, Any]) -> str:
    if subject.get("kind") == "cycle":
        files = subject.get("files", [])
        return f"环（{len(files)} 文件）"
    if "path" in subject:
        return f"`{subject['path']}`"
    if "name" in subject:
        return f"`{subject['name']}`"
    return f"`{subject.get('kind', 'workspace')}`"


def _evidence(evidence: list[dict[str, Any]]) -> str:
    if not evidence:
        return "—"
    first = evidence[0]
    if "file" in first:
        line = first.get("line", 0)
        return f"`{first['file']}:{line}`"
    return "—"
