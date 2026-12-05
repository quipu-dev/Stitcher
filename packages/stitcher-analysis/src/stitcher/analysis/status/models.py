from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class FileInfo:
    path: str
    language: str
    bytes: int = 0
    lines: int = 0
    is_test: bool = False


@dataclass(frozen=True)
class SymbolInfo:
    id: str
    file: str
    name: str
    kind: str
    logical_path: str | None = None
    canonical_fqn: str | None = None
    lineno: int = 0
    end_lineno: int = 0
    public: bool = True
    is_type_only: bool = False


@dataclass(frozen=True)
class ReferenceInfo:
    source_file: str
    kind: str
    target_id: str | None = None
    target_file: str | None = None
    target_fqn: str | None = None
    lineno: int = 0
    edge_kind: str = "value"
    resolution: str | None = None


@dataclass
class StatusSnapshot:
    root: str
    language: str
    files: list[FileInfo]
    symbols: list[SymbolInfo]
    references: list[ReferenceInfo]
    type_split: bool = False
    git_commit: str | None = None
    git_dirty: bool | None = None
    all_file_count: int = 0
    all_reference_count: int = 0
    test_file_count: int = 0
    test_reference_count: int = 0
    asset_reference_count: int = 0
    external_reference_count: int = 0

    def __post_init__(self) -> None:
        if not self.all_file_count:
            self.all_file_count = len(self.files)
        if not self.all_reference_count:
            self.all_reference_count = len(self.references)
        if not self.test_file_count:
            self.test_file_count = sum(1 for f in self.files if f.is_test)
        if not self.test_reference_count:
            test_files = {f.path for f in self.files if f.is_test}
            self.test_reference_count = sum(
                1 for r in self.references if r.source_file in test_files
            )


@dataclass
class Finding:
    id: str
    rule: str
    severity: str
    subject: dict[str, Any]
    metrics: dict[str, Any]
    evidence: list[dict[str, Any]] = field(default_factory=list)
    suggestion: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "rule": self.rule,
            "severity": self.severity,
            "subject": self.subject,
            "metrics": self.metrics,
            "evidence": self.evidence,
            "suggestion": self.suggestion,
        }


@dataclass
class StatusReport:
    schema: str
    workspace: str
    language: str
    generated_at: str
    summary: dict[str, Any]
    findings: list[Finding]
    metrics: dict[str, Any]
    git_commit: str | None = None
    git_dirty: bool | None = None
    tool_version: str = "0.4.0"

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema": self.schema,
            "workspace": self.workspace,
            "language": self.language,
            "generated_at": self.generated_at,
            "tool_version": self.tool_version,
            "git": {
                "commit": self.git_commit,
                "dirty": self.git_dirty,
            },
            "summary": self.summary,
            "findings": [f.to_dict() for f in self.findings],
            "metrics": self.metrics,
        }
