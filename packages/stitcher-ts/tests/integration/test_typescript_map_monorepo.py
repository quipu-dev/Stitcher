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
def test_typescript_map_monorepo_packages(tmp_path):
    root = tmp_path / "monorepo"
    for package in ("a", "b"):
        (root / "packages" / package / "src").mkdir(parents=True)
        (root / "packages" / package / "package.json").write_text(
            json.dumps({"name": f"@demo/{package}", "version": "0.1.0"}),
            encoding="utf-8",
        )
    (root / "package.json").write_text(
        json.dumps({"name": "demo", "private": True}), encoding="utf-8"
    )
    (root / "pnpm-workspace.yaml").write_text(
        "packages:\n  - packages/*\n", encoding="utf-8"
    )
    (root / "tsconfig.json").write_text(
        json.dumps(
            {
                "compilerOptions": {
                    "target": "ES2022",
                    "module": "ESNext",
                    "moduleResolution": "Bundler",
                    "strict": True,
                    "baseUrl": ".",
                    "paths": {"@demo/*": ["packages/*/src/index.ts"]},
                    "skipLibCheck": True,
                },
                "include": ["packages"],
            }
        ),
        encoding="utf-8",
    )
    (root / "packages/a/src/index.ts").write_text(
        "export class A {}\n", encoding="utf-8"
    )
    (root / "packages/b/src/index.ts").write_text(
        "import { A } from '@demo/a';\nexport class B extends A {}\n",
        encoding="utf-8",
    )
    (root / "packages/b/src/types.d.ts").write_text(
        "export interface Shape { value: number }\n", encoding="utf-8"
    )
    (root / "packages/b/src/generated.gen.ts").write_text(
        "// @generated\nexport const Generated = 1;\n", encoding="utf-8"
    )

    target, manifest = TypeScriptStatusService(
        root=root, ts_morph_from=Path(TS_MORPH_FROM)
    ).export_map(out_dir=root / ".stitcher" / "map")

    files = {
        row["path"]: row
        for row in (
            json.loads(line)
            for line in (target / "exports" / "files.jsonl").read_text().splitlines()
        )
    }
    assert files["packages/a/src/index.ts"]["package"] == "@demo/a"
    assert files["packages/b/src/index.ts"]["package"] == "@demo/b"
    assert files["packages/b/src/types.d.ts"]["is_declaration"] is True
    assert files["packages/b/src/generated.gen.ts"]["is_generated"] is True

    references = [
        json.loads(line)
        for line in (target / "exports" / "references.jsonl").read_text().splitlines()
    ]
    package_import = [
        ref
        for ref in references
        if ref.get("module_specifier") == "@demo/a"
        and ref.get("imported_name") == "A"
    ]
    assert package_import
    assert package_import[0]["resolution"] == "internal"
    assert manifest.profile == "stitcher.map.typescript.v2"
