
from stitcher.ts.service import _find_ts_morph_package, _find_tsconfig


def test_find_ts_morph_package_from_target_node_modules(tmp_path):
    root = tmp_path / "FormSight"
    root.mkdir()
    (root / "package.json").write_text("{}", encoding="utf-8")
    (root / "node_modules" / "ts-morph").mkdir(parents=True)

    assert _find_ts_morph_package(root) == root / "package.json"


def test_find_ts_morph_package_walks_up(tmp_path):
    root = tmp_path / "FormSight"
    nested = root / "src" / "cards"
    nested.mkdir(parents=True)
    (root / "package.json").write_text("{}", encoding="utf-8")
    (root / "node_modules" / "ts-morph").mkdir(parents=True)

    assert _find_ts_morph_package(nested) == root / "package.json"


def test_find_tsconfig_prefers_tsconfig(tmp_path):
    (tmp_path / "tsconfig.json").write_text("{}", encoding="utf-8")
    (tmp_path / "jsconfig.json").write_text("{}", encoding="utf-8")

    assert _find_tsconfig(tmp_path) == tmp_path / "tsconfig.json"


def test_find_tsconfig_falls_back_to_jsconfig(tmp_path):
    (tmp_path / "jsconfig.json").write_text("{}", encoding="utf-8")

    assert _find_tsconfig(tmp_path) == tmp_path / "jsconfig.json"
