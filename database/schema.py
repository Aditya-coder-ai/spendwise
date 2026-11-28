"""Database schema initialization and idempotent default category seeding."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from database.connection import database_transaction, get_connection
from database.migrations import MIGRATIONS, apply_migrations, get_schema_version

CURRENT_SCHEMA_VERSION: int = MIGRATIONS[-1].version

DEFAULT_INCOME_CATEGORIES: tuple[str, ...] = (
    "Salary",
    "Business",
    "Freelance",
    "Investment",
    "Other Income",
)

DEFAULT_EXPENSE_CATEGORIES: tuple[str, ...] = (
    "Food",
    "Transportation",
    "Shopping",
    "Education",
    "Entertainment",
    "Healthcare",
    "Bills",
    "Rent",
    "Other Expense",
)

DEFAULT_CATEGORIES: tuple[tuple[str, str], ...] = tuple(
    [(name, "income") for name in DEFAULT_INCOME_CATEGORIES]
    + [(name, "expense") for name in DEFAULT_EXPENSE_CATEGORIES]
)


def seed_default_categories(db_path: str | Path | None = None) -> int:
    """Insert default income and expense categories idempotently.

    Uses ``INSERT OR IGNORE`` against ``UNIQUE(name COLLATE NOCASE, transaction_type)``
    so re-running never creates duplicates or overwrites existing records.

    Args:
        db_path: Optional database file path override.

    Returns:
        Count of newly inserted default categories.
    """
    created_at = datetime.now(timezone.utc).isoformat()
    inserted = 0

    with database_transaction(db_path) as conn:
        for name, transaction_type in DEFAULT_CATEGORIES:
            cursor = conn.execute(
                """
                INSERT OR IGNORE INTO categories (
                    name, transaction_type, is_default, created_at
                )
                VALUES (?, ?, 1, ?);
                """,
                (name, transaction_type, created_at),
            )
            if cursor.rowcount > 0:
                inserted += cursor.rowcount

    return inserted


def initialize_database(db_path: str | Path | None = None) -> int:
    """Initialize the SpendWise SQLite database, migrations, and default seed data.

    Safe to call repeatedly on every application startup or test setup.

    Args:
        db_path: Optional database file path override.

    Returns:
        Resulting schema ``PRAGMA user_version``.
    """
    version = apply_migrations(db_path)
    seed_default_categories(db_path)
    return version


def get_current_schema_version(db_path: str | Path | None = None) -> int:
    """Read the current ``PRAGMA user_version`` from the database."""
    with get_connection(db_path) as conn:
        return get_schema_version(conn)
