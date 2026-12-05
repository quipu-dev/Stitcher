from __future__ import annotations

import json
import os
import shutil
from pathlib import Path

import pytest

from stitcher.ts import TypeScriptStatusService

TS_MORPH_FROM = os.environ.get("STITCHER_TEST_TS_MORPH_FROM")


@pytest.mark.skipif(
    not TS_MORPH_FROM or not shutil.which("node"),
    reason="set STITCHER_TEST_TS_MORPH_FROM to a package.json with ts-morph",
)
def test_typescript_map_end_to_end(tmp_path):
    root = tmp_path / "ts-project"
    (root / "src").mkdir(parents=True)
    (root / "package.json").write_text(
        json.dumps({"name": "fixture", "version": "0.1.0"}), encoding="utf-8"
    )
    (root / "tsconfig.json").write_text(
        json.dumps(
            {
                "compilerOptions": {
                    "target": "ES2022",
                    "module": "ESNext",
                    "moduleResolution": "Bundler",
                    "strict": True,
                    "jsx": "preserve",
                    "skipLibCheck": True,
                },
                "include": ["src"],
            }
        ),
        encoding="utf-8",
    )
    (root / "src" / "mod.ts").write_text(
        "export class OldHelper {\n"
        "  run(): number { return 1; }\n"
        "}\n",
        encoding="utf-8",
    )
    (root / "src" / "other.ts").write_text(
        "import { OldHelper } from './mod';\n"
        "export class Other extends OldHelper {}\n",
        encoding="utf-8",
    )
    (root / "src" / "button.tsx").write_text(
        "export function Button() { return null; }\n", encoding="utf-8"
    )
    (root / "src" / "app.tsx").write_text(
        "import { OldHelper as Helper } from './mod';\n"
        "import { Other } from './other';\n"
        "import { Button } from './button';\n"
        "export function use(value: Other) {\n"
        "  const helper = new Helper();\n"
        "  return <Button />;\n"
        "}\n",
        encoding="utf-8",
    )

    target, manifest = TypeScriptStatusService(
        root=root, ts_morph_from=Path(TS_MORPH_FROM)
    ).export_map(out_dir=root / ".stitcher" / "map", output_format="both")

    data = json.loads((target / "manifest.json").read_text())
    assert data["profile"] == "stitcher.map.typescript.v1"
    assert data["counts"]["files"] >= 4
    assert data["counts"]["references"] >= 4
    assert data["counts"]["scopes"] >= 4
    assert data["counts"]["edges"] >= 4
    assert (target / "index.sqlite").is_file()

    references = [
        json.loads(line)
        for line in (target / "exports" / "references.jsonl")
        .read_text()
        .splitlines()
    ]
    helper_import = [
        ref
        for ref in references
        if ref.get("imported_name") == "OldHelper"
        and ref.get("source_file_id") == "file:src/app.tsx"
    ]
    assert helper_import
    assert helper_import[0]["module_specifier"] == "./mod"
    assert helper_import[0]["local_name"] == "Helper"
    assert helper_import[0]["resolution"] == "internal"
    assert helper_import[0]["range"]["start"][1] == 9

    assert any(ref["edge_kind"] == "jsx" for ref in references)
    assert any(ref["edge_kind"] == "inherits" for ref in references)

    assert manifest.profile == "stitcher.map.typescript.v1"
    for path in target.rglob("*.json*"):
        assert str(root) not in path.read_text(encoding="utf-8")
