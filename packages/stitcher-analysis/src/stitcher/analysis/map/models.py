"""Models and validation helpers for the ``stitcher.map.v1`` contract.

The schema is a stable envelope.  Payload fields belong to a language
``profile`` and are not maintained as a cross-language union.  ``contract``
carries the field semantics the envelope promises but does not encode in the
data itself.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional
from zoneinfo import ZoneInfo

MAP_SCHEMA = "stitcher.map.v1"
MAP_FORMAT_VERSION = 1
CONTRACT_VERSION = "stitcher.map.contract.1"

PYTHON_PROFILE = "stitcher.map.python.v3"
TYPESCRIPT_PROFILE = "stitcher.map.typescript.v3"

EXPORT_NAMES = ("files", "symbols", "references", "scopes", "edges")

#: Paths in a map are always workspace-relative POSIX paths.
_DRIVE_RE = re.compile(r"^[A-Za-z]:[\\/]")

COMMON_RESOLUTIONS = {
    "internal": "目标在本工作区，且已被当前剖面加载。",
    "external": "目标在工作区之外（第三方包、标准库或 Node 内置模块）。",
    "unresolved": "目标无法解析；原因写在 references.resolution_reason。",
}

_SHARED_RESOLUTIONS = {
    **COMMON_RESOLUTIONS,
    "internal-not-loaded": "目标属于本工作区，但当前剖面没有加载它。",
    "asset": "目标是静态资源（样式、图片、JSON 等），不是可执行符号。",
}

PYTHON_RESOLUTIONS = dict(_SHARED_RESOLUTIONS)

TYPESCRIPT_RESOLUTIONS = {
    **_SHARED_RESOLUTIONS,
    "pattern": "TypeScript 模式匹配（如声明合并）产生的派生引用。",
}


class MapError(ValueError):
    """Raised when a map cannot be produced or an input path is unsafe."""


def safe_relative_path(value: str, label: str = "path") -> str:
    """Validate and normalize a workspace-relative POSIX path.

    Absolute paths, Windows drive paths, URI-style paths and ``..`` segments
    are rejected: a map must never leak the host layout.
    """
    if not value:
        raise MapError(f"{label} must not be empty")
    if _DRIVE_RE.match(value) or value.startswith(("/", "\\", "file://")):
        raise MapError(f"{label} must be workspace-relative: {value!r}")
    if "\\" in value:
        raise MapError(f"{label} must use POSIX separators: {value!r}")
    path = Path(value)
    if path.is_absolute():
        raise MapError(f"{label} must be workspace-relative: {value!r}")
    if ".." in path.parts:
        raise MapError(f"{label} must not escape the workspace: {value!r}")
    normalized = path.as_posix()
    if normalized in {"", "."}:
        raise MapError(f"{label} must name a file: {value!r}")
    return normalized


def build_contract(resolutions: Dict[str, str]) -> Dict[str, Any]:
    """Return the language-appropriate field glossary and invariants."""
    return {
        "version": CONTRACT_VERSION,
        "fields": {
            "symbols.name_range": {
                "description": (
                    "标识符 token 的范围，不是声明体范围；"
                    "声明体范围见 symbols.declaration_range。"
                )
            },
            "symbols.declaration_range": {
                "description": (
                    "声明从首 token 到声明体结束的排他范围，含可见性/导出修饰符，"
                    "不含前置注释与装饰器；无法确定时等于 name_range。"
                )
            },
            "symbols.range": {
                "description": "兼容字段，值等于 name_range；新代码请使用 name_range。",
                "deprecated": True,
            },
            "symbols.exported": {
                "description": "是否从模块作用域导出；具体判定由语言剖面定义。"
            },
            "symbols.alias_target_id": {
                "description": "别名符号指向的目标符号；非别名时为 null。"
            },
            "symbols.logical_path": {
                "description": "模块内的逻辑路径，用于同名符号去重与嵌套定位。"
            },
            "references.resolution": {"enum": dict(resolutions)},
            "references.edge_kind": {
                "description": (
                    "站点级语义（calls/imports/type_ref/inherits 等）；"
                    "同一源码位置只属于一种 edge_kind。"
                )
            },
            "references.range": {
                "description": "引用发生位置的范围；一处源码位置一行。"
            },
            "edges": {
                "description": (
                    "结构边；同一 (source, target, kind) 在多个位置出现时有多行，"
                    "与 references 不是父子集关系，计数不能相加。"
                )
            },
            "edges_unique": {
                "description": "按 (source, target, kind) 去重后的拓扑图，用于图查询。"
            },
            "files.is_test": {
                "description": "按路径与命名启发式判定，是测试归属提示，不是精确覆盖关系。"
            },
            "impact_files": {
                "description": (
                    "受影响文件物化表：distance=1 表示存在 internal reference 指向该符号；"
                    "distance>1 表示沿文件级 imports/reexports 传递。"
                )
            },
            "file_imports": {
                "description": (
                    "文件级 import 投影：source_file_id 依赖 target_file_id；"
                    "只包含 imports/reexports 边。"
                )
            },
            "workspace_info": {
                "description": (
                    "工作区形态；检测不到的字段为 null，detection 说明来源可信度。"
                )
            },
        },
        "invariants": [
            "references 是站点级：一处源码位置一行，range 指向引用处。",
            "edges 与 references 不是父子集关系，不能相加。",
            "impact_files 仅由 references(resolution=internal) 与 file_imports 推导。",
            "impact_files 的 distance 是保守上界，不承诺符号级数据流精度。",
        ],
    }


def make_range(
    start_line: int, start_col: int, end_line: int, end_col: int
) -> Dict[str, List[int]]:
    """Build the canonical range object: 1-based lines, 0-based columns."""
    return {
        "start": [int(start_line), int(start_col)],
        "end": [int(end_line), int(end_col)],
    }


def now_iso() -> str:
    return datetime.now(ZoneInfo("Asia/Shanghai")).isoformat(timespec="seconds")


@dataclass
class MapManifest:
    profile: str
    language: str
    workspace: str
    git_commit: Optional[str]
    git_dirty: Optional[bool]
    generated_at: str
    tool_version: str
    capabilities: List[str]
    unsupported: List[str]
    counts: Dict[str, int]
    exports: Dict[str, str]
    exports_meta: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    index: Optional[str] = "index.sqlite"
    profile_options: Dict[str, Any] = field(default_factory=dict)
    schema: str = MAP_SCHEMA
    contract: Dict[str, Any] = field(default_factory=dict)
    workspace_info: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "schema": self.schema,
            "profile": self.profile,
            "language": self.language,
            "workspace": self.workspace,
            "workspace_info": dict(self.workspace_info),
            "git": {"commit": self.git_commit, "dirty": self.git_dirty},
            "generated_at": self.generated_at,
            "tool_version": self.tool_version,
            "capabilities": list(self.capabilities),
            "unsupported": list(self.unsupported),
            "contract": dict(self.contract),
            "counts": dict(self.counts),
            "index": self.index,
            "exports": dict(self.exports),
            "exports_meta": dict(self.exports_meta),
            "profile_options": dict(self.profile_options),
        }

    def dumps(self) -> str:
        return (
            json.dumps(self.to_dict(), ensure_ascii=False, indent=2, sort_keys=True)
            + "\n"
        )
