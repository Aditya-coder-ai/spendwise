"""Parameterized SQLite queries for SpendWise transactions.

This module contains SQL data access only and returns plain dictionaries.
Business rules, money conversions, and exception translation belong in
``backend/transaction_service.py``.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from database.connection import database_transaction, get_connection

_TRANSACTION_SELECT = """
SELECT
    t.id,
    t.title,
    t.amount_paise,
    t.transaction_type,
    t.category_id,
    c.name AS category_name,
    t.transaction_date,
    t.notes,
    t.idempotency_key,
    t.created_at,
    t.updated_at
FROM transactions AS t
INNER JOIN categories AS c ON c.id = t.category_id
"""

_SORT_COLUMN_MAP: dict[str, str] = {
    "transaction_date": "t.transaction_date",
    "amount_paise": "t.amount_paise",
    "created_at": "t.created_at",
    "id": "t.id",
    "title": "t.title",
}

_VALID_SORT_ORDERS: frozenset[str] = frozenset({"ASC", "DESC"})

_UPDATABLE_COLUMNS: frozenset[str] = frozenset(
    {
        "title",
        "amount_paise",
        "transaction_type",
        "category_id",
        "transaction_date",
        "notes",
        "updated_at",
    }
)


def _escape_like(term: str) -> str:
    escaped = term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def create_transaction(
    title: str,
    amount_paise: int,
    transaction_type: str,
    category_id: int,
    transaction_date: str,
    notes: str | None,
    idempotency_key: str | None,
    created_at: str,
    updated_at: str,
    db_path: str | Path | None = None,
) -> dict[str, Any]:
    """Insert a transaction and return the newly created joined row dict."""
    with database_transaction(db_path) as conn:
        cursor = conn.execute(
            """
            INSERT INTO transactions (
                title, amount_paise, transaction_type, category_id,
                transaction_date, notes, idempotency_key, created_at, updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?);
            """,
            (
                title,
                amount_paise,
                transaction_type,
                category_id,
                transaction_date,
                notes,
                idempotency_key,
                created_at,
                updated_at,
            ),
        )
        new_id = int(cursor.lastrowid)
        row = conn.execute(
            f"{_TRANSACTION_SELECT} WHERE t.id = ?;",
            (new_id,),
        ).fetchone()
    assert row is not None
    return dict(row)


def get_transaction_by_id(
    transaction_id: int,
    db_path: str | Path | None = None,
) -> dict[str, Any] | None:
    """Return a joined transaction dict by ID, or ``None`` if not found."""
    with get_connection(db_path) as conn:
        row = conn.execute(
            f"{_TRANSACTION_SELECT} WHERE t.id = ?;",
            (transaction_id,),
        ).fetchone()
    return dict(row) if row is not None else None


def get_transaction_by_idempotency_key(
    idempotency_key: str,
    db_path: str | Path | None = None,
) -> dict[str, Any] | None:
    """Return a joined transaction dict by ``idempotency_key``, or ``None``."""
    with get_connection(db_path) as conn:
        row = conn.execute(
            f"{_TRANSACTION_SELECT} WHERE t.idempotency_key = ?;",
            (idempotency_key,),
        ).fetchone()
    return dict(row) if row is not None else None


def list_transactions(
    search: str | None = None,
    category_id: int | None = None,
    transaction_type: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    sort_by: str = "transaction_date",
    sort_order: str = "DESC",
    limit: int | None = None,
    offset: int = 0,
    db_path: str | Path | None = None,
) -> list[dict[str, Any]]:
    """Query transactions with optional filtering, whitelisted sorting, and pagination."""
    if sort_by not in _SORT_COLUMN_MAP:
        raise ValueError(f"Unsupported sort column: {sort_by}")
    if sort_order not in _VALID_SORT_ORDERS:
        raise ValueError(f"Unsupported sort order: {sort_order}")

    conditions: list[str] = []
    params: list[Any] = []

    if search is not None:
        pattern = _escape_like(search)
        conditions.append(
            "(LOWER(t.title) LIKE LOWER(?) ESCAPE '\\' OR LOWER(COALESCE(t.notes, '')) LIKE LOWER(?) ESCAPE '\\')"
        )
        params.extend((pattern, pattern))
    if category_id is not None:
        conditions.append("t.category_id = ?")
        params.append(category_id)
    if transaction_type is not None:
        conditions.append("t.transaction_type = ?")
        params.append(transaction_type)
    if start_date is not None:
        conditions.append("t.transaction_date >= ?")
        params.append(start_date)
    if end_date is not None:
        conditions.append("t.transaction_date <= ?")
        params.append(end_date)

    where_sql = f"WHERE {' AND '.join(conditions)}" if conditions else ""
    order_col = _SORT_COLUMN_MAP[sort_by]
    order_clause = (
        f"ORDER BY t.id {sort_order}"
        if sort_by == "id"
        else f"ORDER BY {order_col} {sort_order}, t.id {sort_order}"
    )

    limit_sql = ""
    if limit is not None:
        limit_sql = "LIMIT ? OFFSET ?"
        params.extend((limit, offset))
    elif offset > 0:
        limit_sql = "LIMIT -1 OFFSET ?"
        params.append(offset)

    sql = f"{_TRANSACTION_SELECT} {where_sql} {order_clause} {limit_sql};"
    with get_connection(db_path) as conn:
        rows = conn.execute(sql, params).fetchall()
    return [dict(row) for row in rows]


def get_recent_transactions(
    limit: int = 10,
    db_path: str | Path | None = None,
) -> list[dict[str, Any]]:
    """Return the most recent ``limit`` transactions ordered newest-first."""
    return list_transactions(
        sort_by="transaction_date",
        sort_order="DESC",
        limit=limit,
        offset=0,
        db_path=db_path,
    )


def update_transaction(
    transaction_id: int,
    updates: dict[str, Any],
    db_path: str | Path | None = None,
) -> dict[str, Any] | None:
    """Apply whitelisted column updates to a transaction and return the updated row dict."""
    if not updates:
        raise ValueError("At least one column update is required.")
    invalid_cols = set(updates) - _UPDATABLE_COLUMNS
    if invalid_cols:
        raise ValueError(f"Unsupported update columns: {sorted(invalid_cols)}")

    assignments = [f"{col} = ?" for col in updates]
    params: list[Any] = list(updates.values())
    params.append(transaction_id)

    with database_transaction(db_path) as conn:
        cursor = conn.execute(
            f"""
            UPDATE transactions
            SET {', '.join(assignments)}
            WHERE id = ?;
            """,
            params,
        )
        if cursor.rowcount == 0:
            return None
        row = conn.execute(
            f"{_TRANSACTION_SELECT} WHERE t.id = ?;",
            (transaction_id,),
        ).fetchone()
    return dict(row) if row is not None else None


def delete_transaction(
    transaction_id: int,
    db_path: str | Path | None = None,
) -> bool:
    """Delete a transaction by ID; returns ``True`` if a row was deleted."""
    with database_transaction(db_path) as conn:
        cursor = conn.execute(
            "DELETE FROM transactions WHERE id = ?;",
            (transaction_id,),
        )
        return cursor.rowcount > 0


def get_overall_totals(
    db_path: str | Path | None = None,
) -> dict[str, int]:
    """Return all-time income, expense, and transaction count totals."""
    with get_connection(db_path) as conn:
        row = conn.execute(
            """
            SELECT
                COALESCE(SUM(CASE WHEN transaction_type = 'income' THEN amount_paise ELSE 0 END), 0) AS total_income_paise,
                COALESCE(SUM(CASE WHEN transaction_type = 'expense' THEN amount_paise ELSE 0 END), 0) AS total_expense_paise,
                COUNT(*) AS total_count
            FROM transactions;
            """
        ).fetchone()
    if row is None:
        return {
            "total_income_paise": 0,
            "total_expense_paise": 0,
            "total_count": 0,
        }
    return {
        "total_income_paise": int(row["total_income_paise"]),
        "total_expense_paise": int(row["total_expense_paise"]),
        "total_count": int(row["total_count"]),
    }


def _next_month_start(month: str) -> str:
    year_str, month_str = month.split("-")
    year, mon = int(year_str), int(month_str)
    if mon == 12:
        if year >= 9999:
            return "9999-12-32"
        return f"{year + 1:04d}-01-01"
    return f"{year:04d}-{mon + 1:02d}-01"


def get_monthly_totals(
    month: str,
    db_path: str | Path | None = None,
) -> dict[str, int]:
    """Return income, expense, and transaction counts for a single ``YYYY-MM`` month."""
    start_date = f"{month}-01"
    end_exclusive = _next_month_start(month)
    with get_connection(db_path) as conn:
        row = conn.execute(
            """
            SELECT
                COALESCE(SUM(CASE WHEN transaction_type = 'income' THEN amount_paise ELSE 0 END), 0) AS income_paise,
                COALESCE(SUM(CASE WHEN transaction_type = 'expense' THEN amount_paise ELSE 0 END), 0) AS expense_paise,
                COALESCE(SUM(CASE WHEN transaction_type = 'income' THEN 1 ELSE 0 END), 0) AS income_count,
                COALESCE(SUM(CASE WHEN transaction_type = 'expense' THEN 1 ELSE 0 END), 0) AS expense_count,
                COUNT(*) AS transaction_count
            FROM transactions
            WHERE transaction_date >= ?
              AND transaction_date < ?;
            """,
            (start_date, end_exclusive),
        ).fetchone()
    if row is None:
        return {
            "income_paise": 0,
            "expense_paise": 0,
            "income_count": 0,
            "expense_count": 0,
            "transaction_count": 0,
        }
    return {
        "income_paise": int(row["income_paise"]),
        "expense_paise": int(row["expense_paise"]),
        "income_count": int(row["income_count"]),
        "expense_count": int(row["expense_count"]),
        "transaction_count": int(row["transaction_count"]),
    }


def get_date_range_totals(
    start_date: str,
    end_date: str,
    db_path: str | Path | None = None,
) -> dict[str, int]:
    """Return income, expense, and transaction counts across an inclusive ISO date range."""
    with get_connection(db_path) as conn:
        row = conn.execute(
            """
            SELECT
                COALESCE(SUM(CASE WHEN transaction_type = 'income' THEN amount_paise ELSE 0 END), 0) AS income_paise,
                COALESCE(SUM(CASE WHEN transaction_type = 'expense' THEN amount_paise ELSE 0 END), 0) AS expense_paise,
                COALESCE(SUM(CASE WHEN transaction_type = 'income' THEN 1 ELSE 0 END), 0) AS income_count,
                COALESCE(SUM(CASE WHEN transaction_type = 'expense' THEN 1 ELSE 0 END), 0) AS expense_count,
                COUNT(*) AS transaction_count
            FROM transactions
            WHERE transaction_date >= ?
              AND transaction_date <= ?;
            """,
            (start_date, end_date),
        ).fetchone()
    if row is None:
        return {
            "income_paise": 0,
            "expense_paise": 0,
            "income_count": 0,
            "expense_count": 0,
            "transaction_count": 0,
        }
    return {
        "income_paise": int(row["income_paise"]),
        "expense_paise": int(row["expense_paise"]),
        "income_count": int(row["income_count"]),
        "expense_count": int(row["expense_count"]),
        "transaction_count": int(row["transaction_count"]),
    }


def get_category_totals_in_range(
    start_date: str,
    end_date: str,
    transaction_type: str | None = "expense",
    db_path: str | Path | None = None,
) -> list[dict[str, Any]]:
    """Return per-category total paise and counts within an inclusive ISO date range."""
    if transaction_type is not None and transaction_type not in ("income", "expense"):
        raise ValueError(f"Unsupported transaction_type: {transaction_type}")

    conditions = ["t.transaction_date >= ?", "t.transaction_date <= ?"]
    params: list[Any] = [start_date, end_date]
    if transaction_type is not None:
        conditions.append("t.transaction_type = ?")
        params.append(transaction_type)

    sql = f"""
        SELECT
            t.category_id,
            c.name AS category_name,
            t.transaction_type,
            COALESCE(SUM(t.amount_paise), 0) AS total_paise,
            COUNT(*) AS transaction_count
        FROM transactions AS t
        INNER JOIN categories AS c ON c.id = t.category_id
        WHERE {' AND '.join(conditions)}
        GROUP BY t.category_id, c.name, t.transaction_type
        ORDER BY total_paise DESC, c.name COLLATE NOCASE ASC, t.category_id ASC;
    """
    with get_connection(db_path) as conn:
        rows = conn.execute(sql, params).fetchall()
    return [
        {
            "category_id": int(row["category_id"]),
            "category_name": str(row["category_name"]),
            "transaction_type": str(row["transaction_type"]),
            "total_paise": int(row["total_paise"]),
            "transaction_count": int(row["transaction_count"]),
        }
        for row in rows
    ]


def get_monthly_series_totals(
    start_month: str,
    end_month: str,
    db_path: str | Path | None = None,
) -> list[dict[str, Any]]:
    """Return sparse monthly aggregations across ``[start_month, end_month]`` using exclusive next-month upper bound."""
    start_date = f"{start_month}-01"
    end_exclusive = _next_month_start(end_month)
    with get_connection(db_path) as conn:
        rows = conn.execute(
            """
            SELECT
                substr(transaction_date, 1, 7) AS month,
                COALESCE(SUM(CASE WHEN transaction_type = 'income' THEN amount_paise ELSE 0 END), 0) AS income_paise,
                COALESCE(SUM(CASE WHEN transaction_type = 'expense' THEN amount_paise ELSE 0 END), 0) AS expense_paise,
                COALESCE(SUM(CASE WHEN transaction_type = 'income' THEN 1 ELSE 0 END), 0) AS income_count,
                COALESCE(SUM(CASE WHEN transaction_type = 'expense' THEN 1 ELSE 0 END), 0) AS expense_count,
                COUNT(*) AS transaction_count
            FROM transactions
            WHERE transaction_date >= ?
              AND transaction_date < ?
            GROUP BY substr(transaction_date, 1, 7)
            ORDER BY month ASC;
            """,
            (start_date, end_exclusive),
        ).fetchall()
    return [
        {
            "month": str(row["month"]),
            "income_paise": int(row["income_paise"]),
            "expense_paise": int(row["expense_paise"]),
            "income_count": int(row["income_count"]),
            "expense_count": int(row["expense_count"]),
            "transaction_count": int(row["transaction_count"]),
        }
        for row in rows
    ]
