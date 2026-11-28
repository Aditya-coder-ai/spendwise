"""Parameterized SQLite queries for SpendWise monthly budgets.

This module contains SQL operations only and returns plain dicts/integers.
Business logic and exception translation belong in ``backend/budget_service.py``.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from database.connection import database_transaction, get_connection
from repositories.transaction_repository import _next_month_start

_BUDGET_COLUMNS = "id, month, budget_limit_paise, created_at, updated_at"


def upsert_budget(
    month: str,
    budget_limit_paise: int,
    created_at: str,
    updated_at: str,
    db_path: str | Path | None = None,
) -> dict[str, Any]:
    """Insert or update the overall monthly budget limit for ``month``."""
    with database_transaction(db_path) as conn:
        conn.execute(
            """
            INSERT INTO budgets (month, budget_limit_paise, created_at, updated_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(month) DO UPDATE SET
                budget_limit_paise = excluded.budget_limit_paise,
                updated_at = excluded.updated_at;
            """,
            (month, budget_limit_paise, created_at, updated_at),
        )
        row = conn.execute(
            f"""
            SELECT {_BUDGET_COLUMNS}
            FROM budgets
            WHERE month = ?;
            """,
            (month,),
        ).fetchone()
    assert row is not None
    return dict(row)


def get_budget_by_month(
    month: str,
    db_path: str | Path | None = None,
) -> dict[str, Any] | None:
    """Return the budget row dict for ``month`` (``YYYY-MM``), or ``None``."""
    with get_connection(db_path) as conn:
        row = conn.execute(
            f"""
            SELECT {_BUDGET_COLUMNS}
            FROM budgets
            WHERE month = ?;
            """,
            (month,),
        ).fetchone()
    return dict(row) if row is not None else None


def get_monthly_expense_total(
    month: str,
    db_path: str | Path | None = None,
) -> int:
    """Return the total expense amount in integer paise for ``month`` (``YYYY-MM``)."""
    start_date = f"{month}-01"
    end_exclusive = _next_month_start(month)
    with get_connection(db_path) as conn:
        row = conn.execute(
            """
            SELECT COALESCE(SUM(amount_paise), 0) AS total_paise
            FROM transactions
            WHERE transaction_type = 'expense'
              AND transaction_date >= ?
              AND transaction_date < ?;
            """,
            (start_date, end_exclusive),
        ).fetchone()
    return int(row["total_paise"]) if row is not None else 0
