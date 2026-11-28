"""Initial SQLite schema migration (version 1) for SpendWise.

Creates ``categories``, ``transactions``, and ``budgets`` tables along with
CHECK constraints, foreign keys, non-redundant indexes, and integrity triggers.
"""

from __future__ import annotations

import sqlite3

VERSION: int = 1
NAME: str = "initial_schema"

_DDL_STATEMENTS: tuple[str, ...] = (
    # ------------------------------------------------------------------
    # Tables
    # ------------------------------------------------------------------
    """
    CREATE TABLE IF NOT EXISTS categories (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL CHECK (length(trim(name)) > 0),
        transaction_type TEXT NOT NULL CHECK (transaction_type IN ('income', 'expense')),
        is_default INTEGER NOT NULL DEFAULT 0 CHECK (is_default IN (0, 1)),
        created_at TEXT NOT NULL CHECK (length(trim(created_at)) > 0),
        UNIQUE (name COLLATE NOCASE, transaction_type)
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS transactions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        title TEXT NOT NULL CHECK (length(trim(title)) > 0),
        amount_paise INTEGER NOT NULL CHECK (
            amount_paise > 0 AND amount_paise <= 99999999999
        ),
        transaction_type TEXT NOT NULL CHECK (transaction_type IN ('income', 'expense')),
        category_id INTEGER NOT NULL,
        transaction_date TEXT NOT NULL CHECK (
            length(transaction_date) = 10
            AND transaction_date GLOB '[0-9][0-9][0-9][0-9]-[0-1][0-9]-[0-3][0-9]'
            AND date(transaction_date) IS transaction_date
        ),
        notes TEXT,
        idempotency_key TEXT CHECK (
            idempotency_key IS NULL OR length(trim(idempotency_key)) > 0
        ),
        created_at TEXT NOT NULL CHECK (length(trim(created_at)) > 0),
        updated_at TEXT NOT NULL CHECK (length(trim(updated_at)) > 0),
        FOREIGN KEY (category_id) REFERENCES categories(id) ON DELETE RESTRICT
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS budgets (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        month TEXT NOT NULL CHECK (
            length(month) = 7
            AND month GLOB '[0-9][0-9][0-9][0-9]-[0-1][0-9]'
            AND substr(month, 6, 2) BETWEEN '01' AND '12'
        ),
        budget_limit_paise INTEGER NOT NULL CHECK (
            budget_limit_paise > 0 AND budget_limit_paise <= 99999999999
        ),
        created_at TEXT NOT NULL CHECK (length(trim(created_at)) > 0),
        updated_at TEXT NOT NULL CHECK (length(trim(updated_at)) > 0),
        UNIQUE (month)
    );
    """,
    # ------------------------------------------------------------------
    # Non-redundant indexes
    # - idx_transactions_date: date range & recent-first sorting
    # - idx_transactions_category_id: category filters & ON DELETE RESTRICT checks
    # - idx_transactions_type_date: covers (transaction_type) via leftmost prefix
    #   and (transaction_type, transaction_date) monthly/range aggregations
    # - idx_transactions_idempotency_key: partial unique index for non-NULL keys
    # - idx_categories_type: type filter (UNIQUE leads with name, not type)
    # - budgets(month): already uniquely indexed by UNIQUE (month)
    # ------------------------------------------------------------------
    """
    CREATE INDEX IF NOT EXISTS idx_transactions_date
        ON transactions(transaction_date);
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_transactions_category_id
        ON transactions(category_id);
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_transactions_type_date
        ON transactions(transaction_type, transaction_date);
    """,
    """
    CREATE UNIQUE INDEX IF NOT EXISTS idx_transactions_idempotency_key
        ON transactions(idempotency_key)
        WHERE idempotency_key IS NOT NULL;
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_categories_type
        ON categories(transaction_type);
    """,
    # ------------------------------------------------------------------
    # Integrity triggers
    # ------------------------------------------------------------------
    """
    CREATE TRIGGER IF NOT EXISTS trg_transactions_category_type_insert
    BEFORE INSERT ON transactions
    FOR EACH ROW
    WHEN EXISTS (
        SELECT 1
        FROM categories
        WHERE id = NEW.category_id
          AND transaction_type != NEW.transaction_type
    )
    BEGIN
        SELECT RAISE(ABORT, 'Transaction type must match category transaction type');
    END;
    """,
    """
    CREATE TRIGGER IF NOT EXISTS trg_transactions_category_type_update
    BEFORE UPDATE OF category_id, transaction_type ON transactions
    FOR EACH ROW
    WHEN EXISTS (
        SELECT 1
        FROM categories
        WHERE id = NEW.category_id
          AND transaction_type != NEW.transaction_type
    )
    BEGIN
        SELECT RAISE(ABORT, 'Transaction type must match category transaction type');
    END;
    """,
    """
    CREATE TRIGGER IF NOT EXISTS trg_categories_prevent_type_change_in_use
    BEFORE UPDATE OF transaction_type ON categories
    FOR EACH ROW
    WHEN NEW.transaction_type != OLD.transaction_type
      AND EXISTS (SELECT 1 FROM transactions WHERE category_id = OLD.id)
    BEGIN
        SELECT RAISE(ABORT, 'Cannot change transaction type of a category referenced by transactions');
    END;
    """,
    """
    CREATE TRIGGER IF NOT EXISTS trg_categories_prevent_default_delete
    BEFORE DELETE ON categories
    FOR EACH ROW
    WHEN OLD.is_default = 1
    BEGIN
        SELECT RAISE(ABORT, 'Default categories cannot be deleted');
    END;
    """,
)


def apply(conn: sqlite3.Connection) -> None:
    """Apply the initial schema DDL inside the caller's active transaction.

    Executes statements individually with ``conn.execute`` (never
    ``executescript``) so all DDL participates in the surrounding transaction.
    """
    for statement in _DDL_STATEMENTS:
        conn.execute(statement)
