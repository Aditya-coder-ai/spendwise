"""Parameterized SQLite queries for SpendWise categories.

This module contains SQL operations only and returns plain dictionaries.
Business rules and exception translation belong in ``backend/category_service.py``.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from database.connection import database_transaction, get_connection

_CATEGORY_COLUMNS = "id, name, transaction_type, is_default, created_at"


def list_categories(
    transaction_type: str | None = None,
    db_path: str | Path | None = None,
) -> list[dict[str, Any]]:
    """Return all categories, optionally filtered by transaction type."""
    with get_connection(db_path) as conn:
        if transaction_type is None:
            rows = conn.execute(
                f"""
                SELECT {_CATEGORY_COLUMNS}
                FROM categories
                ORDER BY is_default DESC, name COLLATE NOCASE ASC, id ASC;
                """
            ).fetchall()
        else:
            rows = conn.execute(
                f"""
                SELECT {_CATEGORY_COLUMNS}
                FROM categories
                WHERE transaction_type = ?
                ORDER BY is_default DESC, name COLLATE NOCASE ASC, id ASC;
                """,
                (transaction_type,),
            ).fetchall()
    return [dict(row) for row in rows]


def get_category_by_id(
    category_id: int,
    db_path: str | Path | None = None,
) -> dict[str, Any] | None:
    """Return a single category dict by primary key, or ``None`` if not found."""
    with get_connection(db_path) as conn:
        row = conn.execute(
            f"""
            SELECT {_CATEGORY_COLUMNS}
            FROM categories
            WHERE id = ?;
            """,
            (category_id,),
        ).fetchone()
    return dict(row) if row is not None else None


def get_category_by_name(
    name: str,
    transaction_type: str,
    db_path: str | Path | None = None,
) -> dict[str, Any] | None:
    """Return a category matching ``name`` (case-insensitive) and ``transaction_type``."""
    with get_connection(db_path) as conn:
        row = conn.execute(
            f"""
            SELECT {_CATEGORY_COLUMNS}
            FROM categories
            WHERE name = ? COLLATE NOCASE AND transaction_type = ?;
            """,
            (name, transaction_type),
        ).fetchone()
    return dict(row) if row is not None else None


def create_category(
    name: str,
    transaction_type: str,
    created_at: str,
    db_path: str | Path | None = None,
) -> dict[str, Any]:
    """Insert a new custom category and return the created row dict."""
    with database_transaction(db_path) as conn:
        cursor = conn.execute(
            """
            INSERT INTO categories (name, transaction_type, is_default, created_at)
            VALUES (?, ?, 0, ?);
            """,
            (name, transaction_type, created_at),
        )
        new_id = int(cursor.lastrowid)
        row = conn.execute(
            f"""
            SELECT {_CATEGORY_COLUMNS}
            FROM categories
            WHERE id = ?;
            """,
            (new_id,),
        ).fetchone()
    assert row is not None
    return dict(row)


def rename_category(
    category_id: int,
    new_name: str,
    db_path: str | Path | None = None,
) -> dict[str, Any] | None:
    """Update a category's name and return the updated row dict, or ``None`` if missing."""
    with database_transaction(db_path) as conn:
        cursor = conn.execute(
            """
            UPDATE categories
            SET name = ?
            WHERE id = ?;
            """,
            (new_name, category_id),
        )
        if cursor.rowcount == 0:
            return None
        row = conn.execute(
            f"""
            SELECT {_CATEGORY_COLUMNS}
            FROM categories
            WHERE id = ?;
            """,
            (category_id,),
        ).fetchone()
    return dict(row) if row is not None else None


def count_transactions_for_category(
    category_id: int,
    db_path: str | Path | None = None,
) -> int:
    """Count transactions currently referencing ``category_id``."""
    with get_connection(db_path) as conn:
        row = conn.execute(
            """
            SELECT COUNT(*) AS tx_count
            FROM transactions
            WHERE category_id = ?;
            """,
            (category_id,),
        ).fetchone()
    return int(row["tx_count"]) if row is not None else 0


def delete_category(
    category_id: int,
    db_path: str | Path | None = None,
) -> bool:
    """Delete a category by ID; returns ``True`` if a row was deleted."""
    with database_transaction(db_path) as conn:
        cursor = conn.execute(
            """
            DELETE FROM categories
            WHERE id = ?;
            """,
            (category_id,),
        )
        return cursor.rowcount > 0


def reassign_and_delete_category(
    source_category_id: int,
    target_category_id: int,
    updated_at: str,
    db_path: str | Path | None = None,
) -> int:
    """Atomically move transactions to ``target_category_id`` and delete ``source_category_id``.

    Returns:
        Number of reassigned transactions.
    """
    with database_transaction(db_path) as conn:
        update_cur = conn.execute(
            """
            UPDATE transactions
            SET category_id = ?, updated_at = ?
            WHERE category_id = ?;
            """,
            (target_category_id, updated_at, source_category_id),
        )
        del_cur = conn.execute(
            """
            DELETE FROM categories
            WHERE id = ?;
            """,
            (source_category_id,),
        )
        if del_cur.rowcount == 0:
            raise LookupError(f"Category {source_category_id} no longer exists.")
        return int(update_cur.rowcount)
