"""Comprehensive tests for SpendWise SQLite connection, schema, constraints, triggers, and migrations."""

from __future__ import annotations

from pathlib import Path
import sqlite3

import pytest

from database.connection import (
    DB_BUSY_TIMEOUT_MS,
    DB_ENV_VAR,
    DEFAULT_DB_PATH,
    database_transaction,
    get_connection,
    get_database_path,
)
from database.migrations import MIGRATIONS, Migration, apply_migrations, get_schema_version
from database.schema import (
    CURRENT_SCHEMA_VERSION,
    DEFAULT_CATEGORIES,
    DEFAULT_EXPENSE_CATEGORIES,
    DEFAULT_INCOME_CATEGORIES,
    get_current_schema_version,
    initialize_database,
    seed_default_categories,
)

UTC_NOW = "2026-03-15T10:00:00+00:00"


# ---------------------------------------------------------------------------
# Connection & Path Resolution
# ---------------------------------------------------------------------------


def test_get_database_path_precedence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv(DB_ENV_VAR, raising=False)
    assert get_database_path() == DEFAULT_DB_PATH

    env_db = tmp_path / "env_spendwise.db"
    monkeypatch.setenv(DB_ENV_VAR, str(env_db))
    assert get_database_path() == env_db

    explicit_db = tmp_path / "explicit.db"
    assert get_database_path(explicit_db) == explicit_db
    assert get_database_path(str(explicit_db)) == explicit_db


@pytest.mark.parametrize("bad_path", ["", "   ", ":memory:", 42])
def test_get_database_path_rejects_invalid(bad_path: object) -> None:
    with pytest.raises(ValueError):
        get_database_path(bad_path)  # type: ignore[arg-type]


def test_get_database_path_rejects_memory_env(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv(DB_ENV_VAR, ":memory:")
    with pytest.raises(ValueError):
        get_database_path()


def test_get_connection_creates_parent_dir_and_configures_pragmas(
    tmp_path: Path,
) -> None:
    nested_db = tmp_path / "nested" / "sub" / "spendwise.db"
    assert not nested_db.parent.exists()

    with get_connection(nested_db) as conn:
        assert nested_db.parent.exists()
        assert conn.row_factory is sqlite3.Row
        assert conn.execute("PRAGMA foreign_keys;").fetchone()[0] == 1
        assert conn.execute("PRAGMA busy_timeout;").fetchone()[0] == DB_BUSY_TIMEOUT_MS
        assert str(conn.execute("PRAGMA journal_mode;").fetchone()[0]).lower() == "wal"

    with pytest.raises(sqlite3.ProgrammingError):
        conn.execute("SELECT 1;")


def test_get_connection_closes_on_exception_and_creates_fresh_connections(
    tmp_db_path: Path,
) -> None:
    captured_conns: list[sqlite3.Connection] = []
    with pytest.raises(RuntimeError, match="boom"):
        with get_connection(tmp_db_path) as conn1:
            captured_conns.append(conn1)
            raise RuntimeError("boom")

    with pytest.raises(sqlite3.ProgrammingError):
        captured_conns[0].execute("SELECT 1;")

    with get_connection(tmp_db_path) as conn2:
        assert conn2 is not captured_conns[0]
        assert conn2.execute("PRAGMA foreign_keys;").fetchone()[0] == 1


def test_database_transaction_commits_and_rolls_back(db_path: Path) -> None:
    with database_transaction(db_path) as conn:
        conn.execute(
            """
            INSERT INTO categories (name, transaction_type, is_default, created_at)
            VALUES (?, ?, 0, ?);
            """,
            ("Gifts", "income", UTC_NOW),
        )

    with get_connection(db_path) as conn:
        row = conn.execute(
            "SELECT name FROM categories WHERE name = ?;", ("Gifts",)
        ).fetchone()
        assert row is not None and row["name"] == "Gifts"

    with pytest.raises(RuntimeError, match="mid-transaction failure"):
        with database_transaction(db_path) as conn:
            conn.execute(
                """
                INSERT INTO categories (name, transaction_type, is_default, created_at)
                VALUES (?, ?, 0, ?);
                """,
                ("ShouldRollback", "expense", UTC_NOW),
            )
            raise RuntimeError("mid-transaction failure")

    with get_connection(db_path) as conn:
        rolled_back = conn.execute(
            "SELECT 1 FROM categories WHERE name = ?;", ("ShouldRollback",)
        ).fetchone()
        assert rolled_back is None


# ---------------------------------------------------------------------------
# Initialization, Seeding, and Migrations
# ---------------------------------------------------------------------------


def test_initialize_database_creates_tables_version_and_seeds_idempotently(
    tmp_db_path: Path,
) -> None:
    assert not tmp_db_path.exists()
    version = initialize_database(tmp_db_path)
    assert tmp_db_path.exists()
    assert version == CURRENT_SCHEMA_VERSION == 1
    assert get_current_schema_version(tmp_db_path) == 1

    with get_connection(tmp_db_path) as conn:
        tables = {
            row["name"]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table';"
            ).fetchall()
        }
        assert {"categories", "transactions", "budgets"}.issubset(tables)

        rows = conn.execute(
            "SELECT name, transaction_type, is_default FROM categories;"
        ).fetchall()
        assert len(rows) == len(DEFAULT_CATEGORIES) == 14
        income = {r["name"] for r in rows if r["transaction_type"] == "income"}
        expense = {r["name"] for r in rows if r["transaction_type"] == "expense"}
        assert income == set(DEFAULT_INCOME_CATEGORIES)
        assert expense == set(DEFAULT_EXPENSE_CATEGORIES)
        assert all(r["is_default"] == 1 for r in rows)

        # Add a custom category and verify re-initialization preserves it
        conn.execute(
            """
            INSERT INTO categories (name, transaction_type, is_default, created_at)
            VALUES (?, ?, 0, ?);
            """,
            ("Side Hustle", "income", UTC_NOW),
        )

    assert seed_default_categories(tmp_db_path) == 0
    assert initialize_database(tmp_db_path) == 1

    with get_connection(tmp_db_path) as conn:
        total = conn.execute("SELECT COUNT(*) FROM categories;").fetchone()[0]
        assert total == 15
        custom = conn.execute(
            "SELECT is_default FROM categories WHERE name = ?;", ("Side Hustle",)
        ).fetchone()
        assert custom is not None and custom["is_default"] == 0


def test_migrations_skip_already_applied_and_apply_new_versions(
    tmp_db_path: Path,
) -> None:
    v1_calls = 0
    v2_calls = 0

    def v1_spy(conn: sqlite3.Connection) -> None:
        nonlocal v1_calls
        v1_calls += 1
        MIGRATIONS[0].apply(conn)

    def v2_add_note_table(conn: sqlite3.Connection) -> None:
        nonlocal v2_calls
        v2_calls += 1
        conn.execute("CREATE TABLE migration_audit (id INTEGER PRIMARY KEY, info TEXT);")
        conn.execute("INSERT INTO migration_audit (info) VALUES ('v2 applied');")

    m1 = Migration(version=1, name="initial_spy", apply=v1_spy)
    m2 = Migration(version=2, name="add_audit", apply=v2_add_note_table)

    assert apply_migrations(tmp_db_path, migrations=(m1,)) == 1
    assert v1_calls == 1

    # Re-running with v1 only must NOT re-execute v1
    assert apply_migrations(tmp_db_path, migrations=(m1,)) == 1
    assert v1_calls == 1

    # Running with (m1, m2) must skip m1 and run m2 once
    assert apply_migrations(tmp_db_path, migrations=(m1, m2)) == 2
    assert v1_calls == 1
    assert v2_calls == 1

    with get_connection(tmp_db_path) as conn:
        assert get_schema_version(conn) == 2
        row = conn.execute("SELECT info FROM migration_audit;").fetchone()
        assert row is not None and row["info"] == "v2 applied"


def test_failed_migration_rolls_back_and_preserves_version_and_data(
    db_path: Path, seeded_categories: dict[tuple[str, str], int]
) -> None:
    food_id = seeded_categories[("Food", "expense")]
    with database_transaction(db_path) as conn:
        conn.execute(
            """
            INSERT INTO transactions (
                title, amount_paise, transaction_type, category_id,
                transaction_date, created_at, updated_at
            )
            VALUES ('Coffee', 15000, 'expense', ?, '2026-03-10', ?, ?);
            """,
            (food_id, UTC_NOW, UTC_NOW),
        )

    def broken_v2(conn: sqlite3.Connection) -> None:
        conn.execute("CREATE TABLE temp_should_rollback (id INTEGER PRIMARY KEY);")
        conn.execute("INSERT INTO temp_should_rollback (id) VALUES (1);")
        raise RuntimeError("Simulated v2 failure")

    m2_broken = Migration(version=2, name="broken_v2", apply=broken_v2)

    with pytest.raises(RuntimeError, match="Simulated v2 failure"):
        apply_migrations(db_path, migrations=(MIGRATIONS[0], m2_broken))

    with get_connection(db_path) as conn:
        assert get_schema_version(conn) == 1
        temp_table = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'temp_should_rollback';"
        ).fetchone()
        assert temp_table is None
        tx = conn.execute("SELECT title FROM transactions;").fetchone()
        assert tx is not None and tx["title"] == "Coffee"


def test_validate_migration_versions(tmp_db_path: Path) -> None:
    bad_zero = Migration(version=0, name="zero", apply=lambda c: None)
    with pytest.raises(ValueError):
        apply_migrations(tmp_db_path, migrations=(bad_zero,))

    dup_a = Migration(version=1, name="a", apply=lambda c: None)
    dup_b = Migration(version=1, name="b", apply=lambda c: None)
    with pytest.raises(ValueError):
        apply_migrations(tmp_db_path, migrations=(dup_a, dup_b))


# ---------------------------------------------------------------------------
# Categories Constraints & Triggers
# ---------------------------------------------------------------------------


def test_categories_constraints_and_triggers(db_path: Path) -> None:
    # Case-insensitive duplicate within same transaction_type fails
    with pytest.raises(sqlite3.IntegrityError):
        with database_transaction(db_path) as conn:
            conn.execute(
                """
                INSERT INTO categories (name, transaction_type, is_default, created_at)
                VALUES ('food', 'expense', 0, ?);
                """,
                (UTC_NOW,),
            )

    # Same name in a different transaction_type is allowed
    with database_transaction(db_path) as conn:
        conn.execute(
            """
            INSERT INTO categories (name, transaction_type, is_default, created_at)
            VALUES ('Food', 'income', 0, ?);
            """,
            (UTC_NOW,),
        )

    # Empty / whitespace name, invalid type, invalid is_default, blank created_at
    bad_inserts = [
        ("", "expense", 0, UTC_NOW),
        ("   ", "expense", 0, UTC_NOW),
        ("Travel", "transfer", 0, UTC_NOW),
        ("Travel", "expense", 2, UTC_NOW),
        ("Travel", "expense", 0, "  "),
    ]
    for params in bad_inserts:
        with pytest.raises(sqlite3.IntegrityError):
            with database_transaction(db_path) as conn:
                conn.execute(
                    """
                    INSERT INTO categories (name, transaction_type, is_default, created_at)
                    VALUES (?, ?, ?, ?);
                    """,
                    params,
                )

    # Deleting default category is blocked by trigger
    with pytest.raises(sqlite3.IntegrityError, match="Default categories cannot be deleted"):
        with database_transaction(db_path) as conn:
            conn.execute("DELETE FROM categories WHERE name = 'Food' AND is_default = 1;")

    # Deleting unused custom category succeeds
    with database_transaction(db_path) as conn:
        conn.execute(
            "DELETE FROM categories WHERE name = 'Food' AND transaction_type = 'income';"
        )


def test_category_type_change_blocked_when_referenced(
    db_path: Path, seeded_categories: dict[tuple[str, str], int]
) -> None:
    with database_transaction(db_path) as conn:
        cur = conn.execute(
            """
            INSERT INTO categories (name, transaction_type, is_default, created_at)
            VALUES ('Consulting', 'income', 0, ?);
            """,
            (UTC_NOW,),
        )
        custom_id = int(cur.lastrowid)

        # Allowed before any transaction references it
        conn.execute(
            "UPDATE categories SET transaction_type = 'expense' WHERE id = ?;",
            (custom_id,),
        )
        conn.execute(
            "UPDATE categories SET transaction_type = 'income' WHERE id = ?;",
            (custom_id,),
        )

        # Reference it from a transaction
        conn.execute(
            """
            INSERT INTO transactions (
                title, amount_paise, transaction_type, category_id,
                transaction_date, created_at, updated_at
            )
            VALUES ('Client Work', 500000, 'income', ?, '2026-03-11', ?, ?);
            """,
            (custom_id, UTC_NOW, UTC_NOW),
        )

    with pytest.raises(sqlite3.IntegrityError, match="Cannot change transaction type"):
        with database_transaction(db_path) as conn:
            conn.execute(
                "UPDATE categories SET transaction_type = 'expense' WHERE id = ?;",
                (custom_id,),
            )


# ---------------------------------------------------------------------------
# Transactions Constraints, Foreign Keys, Idempotency & Triggers
# ---------------------------------------------------------------------------


def test_transactions_constraints_and_boundaries(
    db_path: Path, seeded_categories: dict[tuple[str, str], int]
) -> None:
    food_id = seeded_categories[("Food", "expense")]

    # Valid boundary values, leap day, and multiple NULL idempotency keys
    with database_transaction(db_path) as conn:
        conn.execute(
            """
            INSERT INTO transactions (
                title, amount_paise, transaction_type, category_id,
                transaction_date, notes, idempotency_key, created_at, updated_at
            )
            VALUES ('Min Snack', 1, 'expense', ?, '2024-02-29', NULL, NULL, ?, ?);
            """,
            (food_id, UTC_NOW, UTC_NOW),
        )
        conn.execute(
            """
            INSERT INTO transactions (
                title, amount_paise, transaction_type, category_id,
                transaction_date, notes, idempotency_key, created_at, updated_at
            )
            VALUES ('Max Purchase', 99999999999, 'expense', ?, '2026-03-15', 'Big buy', NULL, ?, ?);
            """,
            (food_id, UTC_NOW, UTC_NOW),
        )
        conn.execute(
            """
            INSERT INTO transactions (
                title, amount_paise, transaction_type, category_id,
                transaction_date, idempotency_key, created_at, updated_at
            )
            VALUES ('Idempotent Buy', 1000, 'expense', ?, '2026-03-15', 'key-123', ?, ?);
            """,
            (food_id, UTC_NOW, UTC_NOW),
        )

    # Duplicate non-NULL idempotency key fails
    with pytest.raises(sqlite3.IntegrityError):
        with database_transaction(db_path) as conn:
            conn.execute(
                """
                INSERT INTO transactions (
                    title, amount_paise, transaction_type, category_id,
                    transaction_date, idempotency_key, created_at, updated_at
                )
                VALUES ('Dup Buy', 1000, 'expense', ?, '2026-03-15', 'key-123', ?, ?);
                """,
                (food_id, UTC_NOW, UTC_NOW),
            )

    invalid_rows = [
        ("", 100, "expense", food_id, "2026-03-15", None),
        ("   ", 100, "expense", food_id, "2026-03-15", None),
        ("Zero", 0, "expense", food_id, "2026-03-15", None),
        ("Neg", -100, "expense", food_id, "2026-03-15", None),
        ("OverMax", 100_000_000_000, "expense", food_id, "2026-03-15", None),
        ("BadType", 100, "transfer", food_id, "2026-03-15", None),
        ("NonLeap", 100, "expense", food_id, "2023-02-29", None),
        ("Apr31", 100, "expense", food_id, "2026-04-31", None),
        ("BadMonth", 100, "expense", food_id, "2026-13-01", None),
        ("ShortDate", 100, "expense", food_id, "2026-3-5", None),
        ("SlashDate", 100, "expense", food_id, "2026/03/15", None),
        ("BlankKey", 100, "expense", food_id, "2026-03-15", "   "),
        ("MissingFK", 100, "expense", 999999, "2026-03-15", None),
    ]
    for title, amt, tx_type, cat_id, tx_date, idem_key in invalid_rows:
        with pytest.raises(sqlite3.IntegrityError):
            with database_transaction(db_path) as conn:
                conn.execute(
                    """
                    INSERT INTO transactions (
                        title, amount_paise, transaction_type, category_id,
                        transaction_date, idempotency_key, created_at, updated_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?);
                    """,
                    (title, amt, tx_type, cat_id, tx_date, idem_key, UTC_NOW, UTC_NOW),
                )


def test_transactions_foreign_key_restrict_and_type_match_triggers(
    db_path: Path, seeded_categories: dict[tuple[str, str], int]
) -> None:
    food_id = seeded_categories[("Food", "expense")]
    salary_id = seeded_categories[("Salary", "income")]

    # Mismatched INSERT: income tx with expense category
    with pytest.raises(sqlite3.IntegrityError, match="Transaction type must match category"):
        with database_transaction(db_path) as conn:
            conn.execute(
                """
                INSERT INTO transactions (
                    title, amount_paise, transaction_type, category_id,
                    transaction_date, created_at, updated_at
                )
                VALUES ('Wrong Income', 1000, 'income', ?, '2026-03-15', ?, ?);
                """,
                (food_id, UTC_NOW, UTC_NOW),
            )

    # Mismatched INSERT: expense tx with income category
    with pytest.raises(sqlite3.IntegrityError, match="Transaction type must match category"):
        with database_transaction(db_path) as conn:
            conn.execute(
                """
                INSERT INTO transactions (
                    title, amount_paise, transaction_type, category_id,
                    transaction_date, created_at, updated_at
                )
                VALUES ('Wrong Expense', 1000, 'expense', ?, '2026-03-15', ?, ?);
                """,
                (salary_id, UTC_NOW, UTC_NOW),
            )

    # Create a custom category and attach a transaction to verify ON DELETE RESTRICT + UPDATE triggers
    with database_transaction(db_path) as conn:
        cur = conn.execute(
            """
            INSERT INTO categories (name, transaction_type, is_default, created_at)
            VALUES ('Snacks', 'expense', 0, ?);
            """,
            (UTC_NOW,),
        )
        custom_expense_id = int(cur.lastrowid)
        tx_cur = conn.execute(
            """
            INSERT INTO transactions (
                title, amount_paise, transaction_type, category_id,
                transaction_date, created_at, updated_at
            )
            VALUES ('Tea', 2000, 'expense', ?, '2026-03-15', ?, ?);
            """,
            (custom_expense_id, UTC_NOW, UTC_NOW),
        )
        tx_id = int(tx_cur.lastrowid)

    # ON DELETE RESTRICT blocks deleting in-use custom category
    with pytest.raises(sqlite3.IntegrityError):
        with database_transaction(db_path) as conn:
            conn.execute("DELETE FROM categories WHERE id = ?;", (custom_expense_id,))

    # Mismatched UPDATE of category_id
    with pytest.raises(sqlite3.IntegrityError, match="Transaction type must match category"):
        with database_transaction(db_path) as conn:
            conn.execute(
                "UPDATE transactions SET category_id = ? WHERE id = ?;",
                (salary_id, tx_id),
            )

    # Mismatched UPDATE of transaction_type
    with pytest.raises(sqlite3.IntegrityError, match="Transaction type must match category"):
        with database_transaction(db_path) as conn:
            conn.execute(
                "UPDATE transactions SET transaction_type = 'income' WHERE id = ?;",
                (tx_id,),
            )


# ---------------------------------------------------------------------------
# Budgets Constraints & Index Verification
# ---------------------------------------------------------------------------


def test_budgets_constraints(db_path: Path) -> None:
    with database_transaction(db_path) as conn:
        conn.execute(
            """
            INSERT INTO budgets (month, budget_limit_paise, created_at, updated_at)
            VALUES ('2026-03', 1, ?, ?);
            """,
            (UTC_NOW, UTC_NOW),
        )
        conn.execute(
            """
            INSERT INTO budgets (month, budget_limit_paise, created_at, updated_at)
            VALUES ('2026-04', 99999999999, ?, ?);
            """,
            (UTC_NOW, UTC_NOW),
        )

    # Duplicate month fails UNIQUE
    with pytest.raises(sqlite3.IntegrityError):
        with database_transaction(db_path) as conn:
            conn.execute(
                """
                INSERT INTO budgets (month, budget_limit_paise, created_at, updated_at)
                VALUES ('2026-03', 50000, ?, ?);
                """,
                (UTC_NOW, UTC_NOW),
            )

    bad_budgets = [
        ("2026-00", 50000),
        ("2026-13", 50000),
        ("2026-3", 50000),
        ("2026-03-01", 50000),
        ("abcd-03", 50000),
        ("2026-05", 0),
        ("2026-05", -500),
        ("2026-05", 100_000_000_000),
    ]
    for month, limit_paise in bad_budgets:
        with pytest.raises(sqlite3.IntegrityError):
            with database_transaction(db_path) as conn:
                conn.execute(
                    """
                    INSERT INTO budgets (month, budget_limit_paise, created_at, updated_at)
                    VALUES (?, ?, ?, ?);
                    """,
                    (month, limit_paise, UTC_NOW, UTC_NOW),
                )


def test_expected_non_redundant_indexes_exist(db_path: Path) -> None:
    with get_connection(db_path) as conn:
        tx_indexes = {
            row["name"]
            for row in conn.execute("PRAGMA index_list('transactions');").fetchall()
        }
        cat_indexes = {
            row["name"]
            for row in conn.execute("PRAGMA index_list('categories');").fetchall()
        }
        budget_indexes = [
            row["name"]
            for row in conn.execute("PRAGMA index_list('budgets');").fetchall()
        ]

    assert {
        "idx_transactions_date",
        "idx_transactions_category_id",
        "idx_transactions_type_date",
        "idx_transactions_idempotency_key",
    }.issubset(tx_indexes)
    assert "idx_categories_type" in cat_indexes
    # Only the implicit UNIQUE(month) autoindex should exist on budgets
    assert len(budget_indexes) == 1


def test_sample_data_fixture_works(sample_data: dict[str, object]) -> None:
    path = sample_data["db_path"]
    assert isinstance(path, Path)
    with get_connection(path) as conn:
        tx_count = conn.execute("SELECT COUNT(*) FROM transactions;").fetchone()[0]
        budget_count = conn.execute("SELECT COUNT(*) FROM budgets;").fetchone()[0]
    assert tx_count == 3
    assert budget_count == 1
