"""Shared pytest fixtures for SpendWise tests.

Provides isolated temporary SQLite database paths, initialized/seeded databases,
and deterministic dates so tests never touch production data or depend on the
real system clock.
"""

from __future__ import annotations

from datetime import date, datetime, timezone
from pathlib import Path

import pytest

from backend.config import DB_ENV_VAR
from database.connection import database_transaction, get_connection
from database.schema import initialize_database


@pytest.fixture()
def tmp_db_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Return an isolated per-test SQLite path and point SPENDWISE_DB_PATH to it."""
    db_file = tmp_path / "test_spendwise.db"
    monkeypatch.setenv(DB_ENV_VAR, str(db_file))
    return db_file


@pytest.fixture()
def db_path(tmp_db_path: Path) -> Path:
    """Initialize schema and seed default categories in an isolated test DB."""
    initialize_database(tmp_db_path)
    return tmp_db_path


@pytest.fixture()
def seeded_categories(db_path: Path) -> dict[tuple[str, str], int]:
    """Return a lookup mapping (name, transaction_type) -> category_id."""
    with get_connection(db_path) as conn:
        rows = conn.execute(
            "SELECT id, name, transaction_type FROM categories;"
        ).fetchall()
    return {(row["name"], row["transaction_type"]): int(row["id"]) for row in rows}


@pytest.fixture()
def sample_data(
    db_path: Path,
    seeded_categories: dict[tuple[str, str], int],
) -> dict[str, object]:
    """Populate a deterministic sample dataset (transactions and budget) for tests."""
    now = datetime(2026, 3, 15, 10, 0, 0, tzinfo=timezone.utc).isoformat()
    salary_id = seeded_categories[("Salary", "income")]
    food_id = seeded_categories[("Food", "expense")]
    rent_id = seeded_categories[("Rent", "expense")]

    with database_transaction(db_path) as conn:
        conn.execute(
            """
            INSERT INTO transactions (
                title, amount_paise, transaction_type, category_id,
                transaction_date, notes, created_at, updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?);
            """,
            ("March Salary", 5_000_000, "income", salary_id, "2026-03-01", "Primary pay", now, now),
        )
        conn.execute(
            """
            INSERT INTO transactions (
                title, amount_paise, transaction_type, category_id,
                transaction_date, notes, created_at, updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?);
            """,
            ("Apartment Rent", 1_500_000, "expense", rent_id, "2026-03-05", None, now, now),
        )
        conn.execute(
            """
            INSERT INTO transactions (
                title, amount_paise, transaction_type, category_id,
                transaction_date, notes, created_at, updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?);
            """,
            ("Weekly Groceries", 250_000, "expense", food_id, "2026-03-10", "Supermarket", now, now),
        )
        conn.execute(
            """
            INSERT INTO budgets (month, budget_limit_paise, created_at, updated_at)
            VALUES (?, ?, ?, ?);
            """,
            ("2026-03", 2_500_000, now, now),
        )

    return {
        "db_path": db_path,
        "month": "2026-03",
        "categories": seeded_categories,
    }


@pytest.fixture()
def fixed_today() -> date:
    """Return a deterministic reference date for calendar and future-date tests."""
    return date(2026, 3, 15)


@pytest.fixture()
def fixed_month() -> str:
    """Return a deterministic YYYY-MM month matching fixed_today."""
    return "2026-03"
