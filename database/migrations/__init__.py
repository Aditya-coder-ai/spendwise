"""Ordered, versioned SQLite migration runner using ``PRAGMA user_version``."""

from __future__ import annotations

from dataclasses import dataclass
import importlib
import logging
from pathlib import Path
import sqlite3
from typing import Callable, Sequence

from database.connection import database_transaction

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Migration:
    """Represents a single numbered database schema migration."""

    version: int
    name: str
    apply: Callable[[sqlite3.Connection], None]


_initial_schema = importlib.import_module("database.migrations.001_initial_schema")

MIGRATIONS: tuple[Migration, ...] = (
    Migration(
        version=_initial_schema.VERSION,
        name=_initial_schema.NAME,
        apply=_initial_schema.apply,
    ),
)


def get_schema_version(conn: sqlite3.Connection) -> int:
    """Return the current SQLite ``PRAGMA user_version`` integer."""
    row = conn.execute("PRAGMA user_version;").fetchone()
    return int(row[0]) if row is not None else 0


def _validate_migrations(migrations: Sequence[Migration]) -> None:
    previous_version = 0
    for migration in migrations:
        if isinstance(migration.version, bool) or not isinstance(migration.version, int):
            raise ValueError("Migration version must be an integer.")
        if migration.version <= previous_version:
            raise ValueError(
                f"Migration versions must be positive and strictly ascending (got {migration.version} after {previous_version})."
            )
        previous_version = migration.version


def apply_migrations(
    db_path: str | Path | None = None,
    *,
    migrations: Sequence[Migration] = MIGRATIONS,
) -> int:
    """Apply any pending migrations atomically and return the resulting version.

    Migrations with ``version <= current_version`` are never re-executed. If any
    migration fails, the surrounding transaction rolls back all schema changes
    and preserves the previous ``PRAGMA user_version`` and existing data.

    Args:
        db_path: Optional database file path override.
        migrations: Ordered sequence of migrations to consider (defaults to
            ``MIGRATIONS``).

    Returns:
        Schema ``user_version`` after applying pending migrations.
    """
    _validate_migrations(migrations)

    with database_transaction(db_path) as conn:
        current_version = get_schema_version(conn)
        pending = [m for m in migrations if m.version > current_version]
        if not pending:
            return current_version

        for migration in pending:
            logger.info(
                "Applying database migration v%d (%s)",
                migration.version,
                migration.name,
            )
            migration.apply(conn)
            conn.execute(f"PRAGMA user_version = {int(migration.version)};")
            current_version = migration.version

        return current_version
