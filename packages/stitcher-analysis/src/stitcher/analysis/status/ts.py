from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path


def resolve_ts_script(explicit: Path | None = None) -> Path:
    if explicit:
        return explicit.expanduser().resolve()

    env_path = os.getenv("STITCHER_TS_SPIKE")
    if env_path:
        return Path(env_path).expanduser().resolve()

    current = Path.cwd().resolve()
    for directory in (current, *current.parents):
        candidate = directory / "scripts" / "spikes" / "t0_ts_map" / "spike.mjs"
        if candidate.is_file():
            return candidate

    raise FileNotFoundError(
        "找不到 TS spike 脚本。请通过 --ts-script 指定，"
        "或设置 STITCHER_TS_SPIKE 环境变量。"
    )


def run_ts_spike(
    root: Path,
    script: Path,
    out_dir: Path,
    ts_morph_from: Path | None = None,
) -> None:
    node = shutil.which("node")
    if not node:
        raise RuntimeError("找不到 node；TS 状态分析需要 Node.js。")
    if not script.is_file():
        raise FileNotFoundError(f"TS spike 脚本不存在: {script}")

    out_dir.mkdir(parents=True, exist_ok=True)
    env = os.environ.copy()
    if ts_morph_from:
        env["TS_MORPH_FROM"] = str(ts_morph_from.expanduser().resolve())

    result = subprocess.run(
        [node, str(script), str(root), str(out_dir)],
        capture_output=True,
        text=True,
        env=env,
    )
    if result.returncode != 0:
        detail = (result.stderr or result.stdout or "").strip()
        raise RuntimeError(
            f"TS spike 执行失败（exit {result.returncode}）：{detail[-2000:]}"
        )
