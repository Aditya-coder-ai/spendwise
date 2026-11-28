"""SQLite connection factory and atomic transaction management for SpendWise.

This module uses only Python's standard library so the database layer stays
strictly below ``repositories/`` and ``backend/`` with zero imports from
higher layers or Streamlit.
"""

from __future__ import annotations

from contextlib import contextmanager
import logging
import os
from pathlib import Path
import sqlite3
from typing import Iterator

logger = logging.getLogger(__name__)

DB_ENV_VAR: str = "SPENDWISE_DB_PATH"
DEFAULT_DB_FILENAME: str = "spendwise.db"
PROJECT_ROOT: Path = Path(__file__).resolve().parent.parent
DEFAULT_DB_PATH: Path = PROJECT_ROOT / DEFAULT_DB_FILENAME
DB_BUSY_TIMEOUT_MS: int = 5000


def get_database_path(db_path: str | Path | None = None) -> Path:
    """Resolve the SQLite database file path.

    Precedence:
        1. Explicit ``db_path`` argument (if not ``None``)
        2. ``SPENDWISE_DB_PATH`` environment variable (if set and non-blank)
        3. ``DEFAULT_DB_PATH`` (``<project_root>/spendwise.db``)

    Args:
        db_path: Optional path override for testing or custom environments.

    Returns:
        Resolved ``Path`` to the SQLite database file.

    Raises:
        ValueError: If an empty path, non-path type, or ``:memory:`` is supplied.
    """
    if db_path is not None:
        if not isinstance(db_path, (str, Path)):
            raise ValueError("Database path must be a string or pathlib.Path.")
        raw = str(db_path).strip()
        if not raw:
            raise ValueError("Database path cannot be empty.")
        if raw == ":memory:":
            raise ValueError(
                "In-memory ':memory:' databases are not supported across per-operation connections; use a file path."
            )
        return Path(raw)

    env_path = os.environ.get(DB_ENV_VAR, "").strip()
    if env_path:
        if env_path == ":memory:":
            raise ValueError(
                "In-memory ':memory:' databases are not supported across per-operation connections; use a file path."
            )
        return Path(env_path)

    return DEFAULT_DB_PATH


@contextmanager
def get_connection(db_path: str | Path | None = None) -> Iterator[sqlite3.Connection]:
    """Open a fresh per-operation SQLite connection with required PRAGMAs.

    Configures ``row_factory = sqlite3.Row``, ``PRAGMA foreign_keys = ON``,
    ``PRAGMA busy_timeout = 5000``, ``PRAGMA journal_mode = WAL`` (allowing
    concurrent reads alongside Streamlit reruns), and ``PRAGMA synchronous = NORMAL``.
    Always closes the connection on exit.

    Args:
        db_path: Optional database file path override.

    Yields:
        Configured ``sqlite3.Connection`` instance.

    Raises:
        ValueError: If ``db_path`` is invalid.
        sqlite3.Error: If opening or configuring the SQLite connection fails.
    """
    resolved_path = get_database_path(db_path)
    resolved_path.parent.mkdir(parents=True, exist_ok=True)

    conn: sqlite3.Connection | None = None
    try:
        conn = sqlite3.connect(
            str(resolved_path),
            timeout=DB_BUSY_TIMEOUT_MS / 1000.0,
            isolation_level=None,
        )
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.execute(f"PRAGMA busy_timeout = {DB_BUSY_TIMEOUT_MS};")
        conn.execute("PRAGMA journal_mode = WAL;")
        conn.execute("PRAGMA synchronous = NORMAL;")
        yield conn
    except sqlite3.Error:
        logger.exception("SQLite connection error for database %s", resolved_path)
        raise
    finally:
        if conn is not None:
            conn.close()


@contextmanager
def database_transaction(
    db_path: str | Path | None = None,
) -> Iterator[sqlite3.Connection]:
    """Execute one or more SQL statements atomically inside a transaction.

    Uses ``BEGIN IMMEDIATE`` to prevent mid-transaction write lock upgrades,
    commits on clean exit, and rolls back on any exception before closing.

    Args:
        db_path: Optional database file path override.

    Yields:
        ``sqlite3.Connection`` inside an active transaction.
    """
    with get_connection(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE;")
        try:
            yield conn
        except BaseException:
            if conn.in_transaction:
                try:
                    conn.execute("ROLLBACK;")
                except sqlite3.Error:
                    logger.exception("Failed to roll back SQLite transaction")
            raise
        else:
            if conn.in_transaction:
                conn.execute("COMMIT;")
