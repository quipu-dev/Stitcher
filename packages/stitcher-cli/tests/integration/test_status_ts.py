from typer.testing import CliRunner

from stitcher.cli.main import app

runner = CliRunner()


def test_status_ts_reports_missing_ts_morph(tmp_path, monkeypatch):
    (tmp_path / "package.json").write_text("{}", encoding="utf-8")
    (tmp_path / "tsconfig.json").write_text("{}", encoding="utf-8")
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "a.ts").write_text("export const a = 1;\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("STITCHER_TS_MORPH_FROM", raising=False)
    monkeypatch.delenv("TS_MORPH_FROM", raising=False)

    result = runner.invoke(app, ["status", "--lang", "ts"])

    assert result.exit_code == 1
    assert "ts-morph" in result.output
