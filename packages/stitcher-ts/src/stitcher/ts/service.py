from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from .snapshot import snapshot_from_dir
from .map import write_typescript_map
from stitcher.analysis.map import MapManifest
from stitcher.analysis.status.models import StatusSnapshot


class TypeScriptStatusError(RuntimeError):
    """Raised when the TypeScript status bridge cannot produce a snapshot."""


def _node_binary() -> str:
    node = shutil.which("node")
    if not node:
        raise TypeScriptStatusError(
            "找不到 Node.js；TypeScript 状态分析需要 Node.js 20+。"
        )
    return node


def _find_ts_morph_package(
    root: Path, explicit: Optional[Path] = None, env_name: str = "STITCHER_TS_MORPH_FROM"
) -> Path:
    if explicit is not None:
        candidate = explicit.expanduser()
        if candidate.is_dir():
            candidate = candidate / "package.json"
        if not candidate.is_file():
            raise TypeScriptStatusError(f"ts-morph 包配置不存在: {candidate}")
        return candidate.resolve()

    env_value = os.getenv(env_name) or os.getenv("TS_MORPH_FROM")
    if env_value:
        candidate = Path(env_value).expanduser()
        if candidate.is_dir():
            candidate = candidate / "package.json"
        if not candidate.is_file():
            raise TypeScriptStatusError(f"ts-morph 包配置不存在: {candidate}")
        return candidate.resolve()

    current = root.resolve()
    for directory in (current, *current.parents):
        package_json = directory / "package.json"
        if (
            package_json.is_file()
            and (directory / "node_modules" / "ts-morph").is_dir()
        ):
            return package_json

    raise TypeScriptStatusError(
        "未找到 ts-morph。请在目标仓库中运行 `pnpm add -D ts-morph`，"
        "或设置 STITCHER_TS_MORPH_FROM 指向包含 ts-morph 的 package.json。"
    )


def _find_config(root: Path, explicit: Optional[Path] = None) -> Optional[Path]:
    if explicit is not None:
        candidate = explicit.expanduser()
        if not candidate.is_file():
            raise TypeScriptStatusError(f"项目配置不存在: {candidate}")
        return candidate.resolve()

    for name in ("tsconfig.json", "jsconfig.json"):
        candidate = root / name
        if candidate.is_file():
            return candidate.resolve()

    return None


def _find_tsconfig(root: Path, explicit: Optional[Path] = None) -> Path:
    config = _find_config(root, explicit)
    if config is None:
        raise TypeScriptStatusError(f"找不到 tsconfig.json: {root}")
    return config


def _resolve_script(name: str = "status.mjs") -> Path:
    script = Path(__file__).resolve().parent / "node" / name
    if not script.is_file():
        raise TypeScriptStatusError(f"TypeScript Node 脚本不存在: {script}")
    return script


@dataclass
class TypeScriptStatusService:
    """Run the Node bridge and normalize its projection into a StatusSnapshot."""

    root: Path
    tsconfig: Optional[Path] = None
    ts_morph_from: Optional[Path] = None
    language: str = "auto"
    timeout: int = 120

    def snapshot(self, include_tests: bool = False) -> StatusSnapshot:
        root = self.root.expanduser().resolve()
        if not root.is_dir():
            raise TypeScriptStatusError(f"项目根目录不存在: {root}")

        node = _node_binary()
        script = _resolve_script()
        tsconfig = _find_config(root, self.tsconfig)
        ts_morph_from = _find_ts_morph_package(root, self.ts_morph_from)

        state_dir = root / ".stitcher"
        state_dir.mkdir(parents=True, exist_ok=True)

        try:
            with tempfile.TemporaryDirectory(prefix="ts-status-", dir=state_dir) as tmp:
                out_dir = Path(tmp)
                env = os.environ.copy()
                env["TS_MORPH_FROM"] = str(ts_morph_from)
                command = [
                    node,
                    str(script),
                    "--root",
                    str(root),
                    "--out",
                    str(out_dir),
                    "--ts-morph-from",
                    str(ts_morph_from),
                    "--lang",
                    self.language,
                ]
                if tsconfig is not None:
                    command.extend(["--tsconfig", str(tsconfig)])
                try:
                    result = subprocess.run(
                        command,
                        capture_output=True,
                        text=True,
                        env=env,
                        timeout=self.timeout,
                    )
                except subprocess.TimeoutExpired as exc:
                    raise TypeScriptStatusError(
                        f"TypeScript status 超时（{self.timeout}s）"
                    ) from exc
                if result.returncode != 0:
                    detail = (result.stderr or result.stdout or "").strip()
                    raise TypeScriptStatusError(
                        f"TypeScript status 失败（exit {result.returncode}）："
                        f"{detail[-2000:]}"
                    )
                return snapshot_from_dir(out_dir, root, include_tests=include_tests)
        finally:
            try:
                state_dir.rmdir()
            except OSError:
                pass

    def export_map(
        self,
        out_dir: Optional[Path] = None,
        output_format: str = "both",
    ) -> tuple[Path, MapManifest]:
        """Export the TypeScript map through the shared map writer."""
        root = self.root.expanduser().resolve()
        if not root.is_dir():
            raise TypeScriptStatusError(f"项目根目录不存在: {root}")

        node = _node_binary()
        script = _resolve_script("map.mjs")
        tsconfig = _find_config(root, self.tsconfig)
        ts_morph_from = _find_ts_morph_package(root, self.ts_morph_from)

        state_dir = root / ".stitcher"
        state_dir.mkdir(parents=True, exist_ok=True)
        target = out_dir if out_dir is not None else state_dir / "map"
        target = target.expanduser()
        if not target.is_absolute():
            target = root / target

        try:
            with tempfile.TemporaryDirectory(prefix="ts-map-", dir=state_dir) as tmp:
                source_dir = Path(tmp)
                env = os.environ.copy()
                env["TS_MORPH_FROM"] = str(ts_morph_from)
                command = [
                    node,
                    str(script),
                    "--root",
                    str(root),
                    "--out",
                    str(source_dir),
                    "--ts-morph-from",
                    str(ts_morph_from),
                    "--lang",
                    self.language,
                ]
                if tsconfig is not None:
                    command.extend(["--tsconfig", str(tsconfig)])
                try:
                    result = subprocess.run(
                        command,
                        capture_output=True,
                        text=True,
                        env=env,
                        timeout=self.timeout,
                    )
                except subprocess.TimeoutExpired as exc:
                    raise TypeScriptStatusError(
                        f"TypeScript map 超时（{self.timeout}s）"
                    ) from exc
                if result.returncode != 0:
                    detail = (result.stderr or result.stdout or "").strip()
                    raise TypeScriptStatusError(
                        f"TypeScript map 失败（exit {result.returncode}）："
                        f"{detail[-2000:]}"
                    )
                manifest = write_typescript_map(
                    root=root,
                    source_dir=source_dir,
                    out_dir=target,
                    output_format=output_format,
                )
                return target, manifest
        finally:
            try:
                state_dir.rmdir()
            except OSError:
                pass


def run_status(
    root: Path,
    *,
    include_tests: bool = False,
    tsconfig: Optional[Path] = None,
    ts_morph_from: Optional[Path] = None,
) -> StatusSnapshot:
    return TypeScriptStatusService(
        root=root, tsconfig=tsconfig, ts_morph_from=ts_morph_from
    ).snapshot(include_tests=include_tests)
