import sqlite3

from stitcher.index.db import SCHEMA_VERSION, DatabaseManager


def test_old_schema_is_recreated(tmp_path):
    db_path = tmp_path / "index.db"
    conn = sqlite3.connect(str(db_path))
    conn.execute(
        "CREATE TABLE symbols (id TEXT PRIMARY KEY, signature_hash TEXT, "
        "docstring_content TEXT)"
    )
    conn.execute("PRAGMA user_version = 1")
    conn.commit()
    conn.close()

    DatabaseManager(db_path).initialize()

    conn = sqlite3.connect(str(db_path))
    version = conn.execute("PRAGMA user_version").fetchone()[0]
    columns = {
        row[1] for row in conn.execute("PRAGMA table_info(symbols)").fetchall()
    }
    conn.close()

    assert version == SCHEMA_VERSION
    assert "signature_hash" not in columns
    assert "docstring_content" not in columns
    assert "canonical_fqn" in columns


def test_removed_documentation_modules_are_gone():
    import importlib.util

    assert importlib.util.find_spec("stitcher.stubgen") is None
    assert importlib.util.find_spec("stitcher.lang.sidecar") is None
