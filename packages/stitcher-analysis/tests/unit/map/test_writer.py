import json

from stitcher.analysis.map import MapExporter


def test_jsonl_writer_handles_large_streams(tmp_path):
    path = tmp_path / "large.jsonl"

    def rows():
        for index in range(10_000):
            yield {"index": index, "payload": "x" * 32}

    written = MapExporter._write_jsonl(path, rows())

    assert written == 10_000
    lines = path.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 10_000
    assert json.loads(lines[-1])["index"] == 9_999
