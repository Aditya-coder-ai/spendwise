"""Tests for category repository and category service."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
import sqlite3

import pytest

import backend
from backend.category_service import (
    add_category,
    delete_category,
    get_categories,
    get_category_by_id,
    get_expense_categories,
    get_income_categories,
    reassign_and_delete_category,
    rename_category,
)
from backend.exceptions import (
    DatabaseError,
    DuplicateError,
    IntegrityError,
    NotFoundError,
    ValidationError,
)
from database.connection import database_transaction, get_connection
from database.migrations import apply_migrations
from repositories import category_repository

UTC_NOW = "2026-03-15T10:00:00+00:00"


# ---------------------------------------------------------------------------
# Listing & Lookup
# ---------------------------------------------------------------------------


def test_get_categories_returns_seeded_income_and_expense(db_path: Path) -> None:
    all_cats = get_categories(db_path=db_path)
    income_cats = get_income_categories(db_path=db_path)
    expense_cats = get_expense_categories(db_path=db_path)

    assert len(all_cats) == 14
    assert len(income_cats) == 5
    assert len(expense_cats) == 9
    assert all(isinstance(c["is_default"], bool) and c["is_default"] for c in all_cats)
    assert all(c["transaction_type"] == "income" for c in income_cats)
    assert all(c["transaction_type"] == "expense" for c in expense_cats)

    # Case/whitespace normalized filter works and invalid filter fails
    assert get_categories("  INCOME ", db_path=db_path) == income_cats
    with pytest.raises(ValidationError):
        get_categories("transfer", db_path=db_path)


def test_get_categories_on_empty_table(tmp_db_path: Path) -> None:
    apply_migrations(tmp_db_path)
    assert get_categories(db_path=tmp_db_path) == []
    assert get_income_categories(db_path=tmp_db_path) == []
    assert get_expense_categories(db_path=tmp_db_path) == []


def test_get_category_by_id_success_not_found_and_invalid(
    db_path: Path, seeded_categories: dict[tuple[str, str], int]
) -> None:
    food_id = seeded_categories[("Food", "expense")]
    cat = get_category_by_id(food_id, db_path=db_path)
    assert cat["id"] == food_id
    assert cat["name"] == "Food"
    assert cat["transaction_type"] == "expense"
    assert cat["is_default"] is True
    assert datetime.fromisoformat(cat["created_at"]).tzinfo is not None

    with pytest.raises(NotFoundError):
        get_category_by_id(999_999, db_path=db_path)

    for bad_id in (0, -5, True, "1", None):
        with pytest.raises(ValidationError):
            get_category_by_id(bad_id, db_path=db_path)  # type: ignore[arg-type]


# ---------------------------------------------------------------------------
# Creating Categories
# ---------------------------------------------------------------------------


def test_add_category_happy_path_and_cross_type_same_name(db_path: Path) -> None:
    created = add_category("  Coffee & Snacks  ", "expense", db_path=db_path)
    assert created["id"] > 0
    assert created["name"] == "Coffee & Snacks"
    assert created["transaction_type"] == "expense"
    assert created["is_default"] is False
    assert datetime.fromisoformat(created["created_at"]).tzinfo is not None

    # Same name in opposite type ('income') is valid
    food_income = add_category("Food", "income", db_path=db_path)
    assert food_income["name"] == "Food"
    assert food_income["transaction_type"] == "income"
    assert food_income["is_default"] is False

    # SQL-injection-like string is safely stored as literal text, not executed
    sqli_name = "'; DROP TABLE categories; --"
    sqli_cat = add_category(sqli_name, "expense", db_path=db_path)
    assert sqli_cat["name"] == sqli_name
    assert len(get_categories(db_path=db_path)) == 17


@pytest.mark.parametrize(
    ("name", "tx_type"),
    [
        ("food", "expense"),
        ("FOOD", "expense"),
        ("  Salary ", "income"),
    ],
)
def test_add_category_duplicate_raises_duplicate_error(
    db_path: Path, name: str, tx_type: str
) -> None:
    with pytest.raises(DuplicateError):
        add_category(name, tx_type, db_path=db_path)


@pytest.mark.parametrize(
    ("name", "tx_type"),
    [
        ("", "expense"),
        ("   ", "income"),
        ("x" * 61, "expense"),
        (123, "expense"),
        ("Valid", "transfer"),
        ("Valid", ""),
    ],
)
def test_add_category_invalid_inputs(
    db_path: Path, name: object, tx_type: object
) -> None:
    with pytest.raises(ValidationError):
        add_category(name, tx_type, db_path=db_path)  # type: ignore[arg-type]


# ---------------------------------------------------------------------------
# Renaming Categories
# ---------------------------------------------------------------------------


def test_rename_category_custom_and_case_only_self_rename(db_path: Path) -> None:
    cat = add_category("snacks", "expense", db_path=db_path)

    # Case-only self-rename should succeed without DuplicateError
    case_renamed = rename_category(cat["id"], "Snacks", db_path=db_path)
    assert case_renamed["id"] == cat["id"]
    assert case_renamed["name"] == "Snacks"

    renamed = rename_category(cat["id"], "  Evening Snacks  ", db_path=db_path)
    assert renamed["name"] == "Evening Snacks"
    assert get_category_by_id(cat["id"], db_path=db_path)["name"] == "Evening Snacks"


def test_rename_category_policy_and_errors(
    db_path: Path, seeded_categories: dict[tuple[str, str], int]
) -> None:
    food_id = seeded_categories[("Food", "expense")]
    with pytest.raises(IntegrityError, match="Default categories cannot be renamed"):
        rename_category(food_id, "Dining", db_path=db_path)

    custom = add_category("Subscriptions", "expense", db_path=db_path)
    with pytest.raises(DuplicateError):
        rename_category(custom["id"], "food", db_path=db_path)

    with pytest.raises(NotFoundError):
        rename_category(999_999, "Anything", db_path=db_path)

    with pytest.raises(ValidationError):
        rename_category(custom["id"], "   ", db_path=db_path)


# ---------------------------------------------------------------------------
# Deleting & Reassigning Categories
# ---------------------------------------------------------------------------


def test_delete_category_policy(
    db_path: Path, seeded_categories: dict[tuple[str, str], int]
) -> None:
    # Unused custom category can be deleted
    unused = add_category("Temp Custom", "expense", db_path=db_path)
    delete_category(unused["id"], db_path=db_path)
    with pytest.raises(NotFoundError):
        get_category_by_id(unused["id"], db_path=db_path)

    # Default category cannot be deleted
    food_id = seeded_categories[("Food", "expense")]
    with pytest.raises(IntegrityError, match="Default categories cannot be deleted"):
        delete_category(food_id, db_path=db_path)

    # Custom category referenced by a transaction cannot be deleted
    in_use = add_category("Gym", "expense", db_path=db_path)
    with database_transaction(db_path) as conn:
        conn.execute(
            """
            INSERT INTO transactions (
                title, amount_paise, transaction_type, category_id,
                transaction_date, created_at, updated_at
            )
            VALUES ('Monthly Gym', 150000, 'expense', ?, '2026-03-10', ?, ?);
            """,
            (in_use["id"], UTC_NOW, UTC_NOW),
        )
    with pytest.raises(IntegrityError, match="used by 1 transaction"):
        delete_category(in_use["id"], db_path=db_path)

    # Missing ID raises NotFoundError
    with pytest.raises(NotFoundError):
        delete_category(999_999, db_path=db_path)


def test_reassign_and_delete_category_happy_and_error_paths(
    db_path: Path, seeded_categories: dict[tuple[str, str], int]
) -> None:
    other_expense_id = seeded_categories[("Other Expense", "expense")]
    salary_id = seeded_categories[("Salary", "income")]
    food_id = seeded_categories[("Food", "expense")]

    custom_exp = add_category("Takeout", "expense", db_path=db_path)
    with database_transaction(db_path) as conn:
        for title in ("Pizza", "Sushi"):
            conn.execute(
                """
                INSERT INTO transactions (
                    title, amount_paise, transaction_type, category_id,
                    transaction_date, created_at, updated_at
                )
                VALUES (?, 50000, 'expense', ?, '2026-03-12', ?, ?);
                """,
                (title, custom_exp["id"], UTC_NOW, UTC_NOW),
            )

    moved = reassign_and_delete_category(
        custom_exp["id"], other_expense_id, db_path=db_path
    )
    assert moved == 2
    with pytest.raises(NotFoundError):
        get_category_by_id(custom_exp["id"], db_path=db_path)
    with get_connection(db_path) as conn:
        count = conn.execute(
            "SELECT COUNT(*) FROM transactions WHERE category_id = ?;",
            (other_expense_id,),
        ).fetchone()[0]
    assert count == 2

    # Custom with 0 transactions deletes cleanly and returns 0
    empty_custom = add_category("Unused", "expense", db_path=db_path)
    assert reassign_and_delete_category(empty_custom["id"], other_expense_id, db_path=db_path) == 0

    # Validation & policy errors
    with pytest.raises(ValidationError):
        reassign_and_delete_category(other_expense_id, other_expense_id, db_path=db_path)
    with pytest.raises(IntegrityError, match="Default categories cannot be deleted"):
        reassign_and_delete_category(food_id, other_expense_id, db_path=db_path)

    mismatch_custom = add_category("Coffee", "expense", db_path=db_path)
    with pytest.raises(IntegrityError, match="same transaction type"):
        reassign_and_delete_category(mismatch_custom["id"], salary_id, db_path=db_path)
    with pytest.raises(NotFoundError):
        reassign_and_delete_category(999_999, other_expense_id, db_path=db_path)
    with pytest.raises(NotFoundError):
        reassign_and_delete_category(mismatch_custom["id"], 999_999, db_path=db_path)


def test_reassign_and_delete_rolls_back_if_delete_fails_mid_transaction(
    db_path: Path, seeded_categories: dict[tuple[str, str], int]
) -> None:
    other_expense_id = seeded_categories[("Other Expense", "expense")]
    custom = add_category("Books", "expense", db_path=db_path)
    with database_transaction(db_path) as conn:
        conn.execute(
            """
            INSERT INTO transactions (
                title, amount_paise, transaction_type, category_id,
                transaction_date, created_at, updated_at
            )
            VALUES ('Python Book', 80000, 'expense', ?, '2026-03-14', ?, ?);
            """,
            (custom["id"], UTC_NOW, UTC_NOW),
        )
        # Add an ad-hoc trigger simulating a delete abort inside the atomic transaction
        conn.execute(
            """
            CREATE TRIGGER trg_fail_books_delete
            BEFORE DELETE ON categories
            WHEN OLD.name = 'Books'
            BEGIN
                SELECT RAISE(ABORT, 'Simulated delete failure');
            END;
            """
        )

    with pytest.raises(IntegrityError):
        reassign_and_delete_category(custom["id"], other_expense_id, db_path=db_path)

    # Transaction reassignment must be rolled back too!
    assert category_repository.count_transactions_for_category(custom["id"], db_path=db_path) == 1
    assert category_repository.count_transactions_for_category(other_expense_id, db_path=db_path) == 0


# ---------------------------------------------------------------------------
# Error Translation & Top-Level Exports
# ---------------------------------------------------------------------------


def test_sqlite_errors_translated_without_leaking_raw_details(
    db_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def boom(*args: object, **kwargs: object) -> object:
        raise sqlite3.OperationalError("raw sqlite internal path leak")

    monkeypatch.setattr(category_repository, "list_categories", boom)
    with pytest.raises(DatabaseError) as exc_info:
        get_categories(db_path=db_path)
    assert "raw sqlite internal path leak" not in str(exc_info.value)
    assert exc_info.value.details == "raw sqlite internal path leak"

    # Race-condition sqlite3.IntegrityError on create_category -> DuplicateError
    def dup_boom(*args: object, **kwargs: object) -> object:
        raise sqlite3.IntegrityError("UNIQUE constraint failed: categories.name, categories.transaction_type")

    monkeypatch.setattr(category_repository, "create_category", dup_boom)
    with pytest.raises(DuplicateError):
        add_category("UniqueRace", "expense", db_path=db_path)


def test_invalid_db_path_raises_validation_error() -> None:
    with pytest.raises(ValidationError):
        get_categories(db_path=":memory:")


def test_backend_top_level_exports_category_api(db_path: Path) -> None:
    assert backend.get_categories(db_path=db_path) == get_categories(db_path=db_path)
    assert backend.get_income_categories(db_path=db_path) == get_income_categories(db_path=db_path)
    assert backend.get_expense_categories(db_path=db_path) == get_expense_categories(db_path=db_path)
    cat = backend.add_category("Exported", "expense", db_path=db_path)
    assert cat["name"] == "Exported"
