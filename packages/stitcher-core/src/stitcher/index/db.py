import sqlite3
import logging
from pathlib import Path
from typing import Generator
from contextlib import contextmanager

try:
    from importlib.resources import files
except ImportError:
    # For Python < 3.9 compatibility if needed, though project requires >=3.10
    from importlib_resources import files  # type: ignore

log = logging.getLogger(__name__)

SCHEMA_VERSION = 3


class DatabaseManager:
    def __init__(self, db_path: Path):
        self.db_path = db_path
        self._active_connection: sqlite3.Connection | None = None

    def _get_raw_connection(self) -> sqlite3.Connection:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(self.db_path))

        # Performance & Integrity optimizations
        conn.execute("PRAGMA journal_mode = WAL;")
        conn.execute("PRAGMA synchronous = NORMAL;")
        conn.execute("PRAGMA foreign_keys = ON;")

        # Return rows as sqlite3.Row for dict-like access
        conn.row_factory = sqlite3.Row
        return conn

    def initialize(self) -> None:
        """Loads schema.sql and initializes the database tables."""
        # 1. Ensure directory structure and gitignore
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        gitignore_path = self.db_path.parent / ".gitignore"
        if not gitignore_path.exists():
            gitignore_path.write_text("*\n", encoding="utf-8")

        # 2. Recreate the disposable index when its schema changed.
        if self.db_path.exists():
            with sqlite3.connect(str(self.db_path)) as conn:
                version = conn.execute("PRAGMA user_version").fetchone()[0]
            if version != SCHEMA_VERSION:
                self.db_path.unlink()
                for suffix in ("-wal", "-shm"):
                    Path(str(self.db_path) + suffix).unlink(missing_ok=True)

        # 3. Initialize Schema
        schema_path = files("stitcher.index").joinpath("schema.sql")
        schema_sql = schema_path.read_text(encoding="utf-8")

        with self.get_connection() as conn:
            conn.executescript(schema_sql)
            conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
            log.debug(f"Initialized database at {self.db_path}")

    @contextmanager
    def session(self) -> Generator[None, None, None]:
        """
        Starts a persistent database session.
        Calls to get_connection() within this context will reuse the same connection.
        """
        if self._active_connection:
            yield
            return

        self._active_connection = self._get_raw_connection()
        try:
            yield
            self._active_connection.commit()
        except Exception:
            self._active_connection.rollback()
            raise
        finally:
            self._active_connection.close()
            self._active_connection = None

    @contextmanager
    def get_connection(self) -> Generator[sqlite3.Connection, None, None]:
        """
        Yields a managed connection.
        Commits on success, rolls back on exception.
        Closes connection at the end.
        """
        if self._active_connection:
            yield self._active_connection
            # In session mode, we assume the outer session handles the final commit/close.
            # However, we allow intermediate commits for data safety if code explicitly assumes transaction boundaries.
            # We explicitly do NOT close the connection here.
            return

        conn = self._get_raw_connection()
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()
