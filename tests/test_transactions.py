"""Tests for transaction repository and transaction service."""

from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path
import sqlite3

import pytest

import backend
from backend.exceptions import (
    DatabaseError,
    DuplicateError,
    IntegrityError,
    NotFoundError,
    ValidationError,
)
from backend.transaction_service import (
    add_transaction,
    delete_transaction,
    get_recent_transactions,
    get_transaction_by_id,
    get_transactions,
    update_transaction,
)
from repositories import transaction_repository


# ---------------------------------------------------------------------------
# Creating Transactions & Money / Date Validation
# ---------------------------------------------------------------------------


def test_add_transaction_happy_paths_and_formatting(
    db_path: Path, seeded_categories: dict[tuple[str, str], int]
) -> None:
    salary_id = seeded_categories[("Salary", "income")]
    food_id = seeded_categories[("Food", "expense")]

    income_tx = add_transaction(
        "  Monthly Salary  ",
        "123456.78",
        "income",
        salary_id,
        "2026-03-01",
        "  March payroll  ",
        db_path=db_path,
    )
    assert income_tx["id"] > 0
    assert income_tx["title"] == "Monthly Salary"
    assert income_tx["amount_paise"] == 12_345_678
    assert income_tx["amount_formatted"] == "₹1,23,456.78"
    assert income_tx["transaction_type"] == "income"
    assert income_tx["category_id"] == salary_id
    assert income_tx["category_name"] == "Salary"
    assert income_tx["transaction_date"] == "2026-03-01"
    assert income_tx["notes"] == "March payroll"
    assert income_tx["idempotency_key"] is None
    assert datetime.fromisoformat(income_tx["created_at"]).tzinfo is not None
    assert income_tx["created_at"] == income_tx["updated_at"]

    # Blank notes normalize to None, rounding 0.005 -> 1 paise and 10.999 -> 1100 paise
    tx_round_low = add_transaction(
        "Micro Fee",
        Decimal("0.005"),
        "expense",
        food_id,
        date(2024, 2, 29),
        "   ",
        db_path=db_path,
    )
    assert tx_round_low["amount_paise"] == 1
    assert tx_round_low["amount_formatted"] == "₹0.01"
    assert tx_round_low["transaction_date"] == "2024-02-29"
    assert tx_round_low["notes"] is None

    tx_round_high = add_transaction(
        "Coffee",
        "10.999",
        "expense",
        food_id,
        "2026-03-10",
        db_path=db_path,
    )
    assert tx_round_high["amount_paise"] == 1100
    assert tx_round_high["amount_formatted"] == "₹11.00"


def test_add_transaction_allows_identical_manual_transactions_without_idempotency_key(
    db_path: Path, seeded_categories: dict[tuple[str, str], int]
) -> None:
    food_id = seeded_categories[("Food", "expense")]
    tx1 = add_transaction("Metro Ticket", "40.00", "expense", food_id, "2026-03-15", db_path=db_path)
    tx2 = add_transaction("Metro Ticket", "40.00", "expense", food_id, "2026-03-15", db_path=db_path)

    assert tx1["id"] != tx2["id"]
    assert len(get_transactions(db_path=db_path)) == 2


def test_add_transaction_idempotency_key_rules(
    db_path: Path, seeded_categories: dict[tuple[str, str], int]
) -> None:
    food_id = seeded_categories[("Food", "expense")]
    rent_id = seeded_categories[("Rent", "expense")]
    salary_id = seeded_categories[("Salary", "income")]

    first = add_transaction(
        "Lunch",
        "250.00",
        "expense",
        food_id,
        "2026-03-15",
        notes="Team meal",
        idempotency_key="  req-lunch-01  ",
        db_path=db_path,
    )
    assert first["idempotency_key"] == "req-lunch-01"

    # Rule 1: Same key + identical normalized payload -> idempotent replay
    replayed = add_transaction(
        "  Lunch  ",
        Decimal("250.00"),
        "EXPENSE",
        food_id,
        date(2026, 3, 15),
        notes="  Team meal  ",
        idempotency_key="req-lunch-01",
        db_path=db_path,
    )
    assert replayed == first
    assert len(get_transactions(db_path=db_path)) == 1

    # Rule 2: Same key + different payload -> DuplicateError for any changed field
    variants = [
        ("Dinner", "250.00", "expense", food_id, "2026-03-15", "Team meal"),
        ("Lunch", "251.00", "expense", food_id, "2026-03-15", "Team meal"),
        ("Lunch", "250.00", "expense", rent_id, "2026-03-15", "Team meal"),
        ("Lunch", "250.00", "expense", food_id, "2026-03-16", "Team meal"),
        ("Lunch", "250.00", "expense", food_id, "2026-03-15", None),
        ("Lunch", "250.00", "income", salary_id, "2026-03-15", "Team meal"),
    ]
    for title, amt, tx_type, cat_id, tx_date, notes in variants:
        with pytest.raises(DuplicateError):
            add_transaction(
                title,
                amt,
                tx_type,
                cat_id,
                tx_date,
                notes=notes,
                idempotency_key="req-lunch-01",
                db_path=db_path,
            )

    # Blank / invalid idempotency keys are rejected
    with pytest.raises(ValidationError):
        add_transaction(
            "Tea",
            "20",
            "expense",
            food_id,
            "2026-03-15",
            idempotency_key="   ",
            db_path=db_path,
        )


def test_add_transaction_idempotency_race_condition_handling(
    db_path: Path,
    seeded_categories: dict[tuple[str, str], int],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    food_id = seeded_categories[("Food", "expense")]
    existing = add_transaction(
        "Groceries",
        "500",
        "expense",
        food_id,
        "2026-03-15",
        idempotency_key="race-key",
        db_path=db_path,
    )

    calls = 0
    real_lookup = transaction_repository.get_transaction_by_idempotency_key

    def miss_first_then_hit(key: str, db_path: str | Path | None = None):
        nonlocal calls
        calls += 1
        if calls == 1:
            return None
        return real_lookup(key, db_path=db_path)

    monkeypatch.setattr(
        transaction_repository, "get_transaction_by_idempotency_key", miss_first_then_hit
    )

    replayed = add_transaction(
        "Groceries",
        "500",
        "expense",
        food_id,
        "2026-03-15",
        idempotency_key="race-key",
        db_path=db_path,
    )
    assert replayed == existing

    calls = 0
    with pytest.raises(DuplicateError):
        add_transaction(
            "Different Groceries",
            "500",
            "expense",
            food_id,
            "2026-03-15",
            idempotency_key="race-key",
            db_path=db_path,
        )


def test_add_transaction_validation_and_category_type_integrity(
    db_path: Path,
    seeded_categories: dict[tuple[str, str], int],
    fixed_today: date,
) -> None:
    food_id = seeded_categories[("Food", "expense")]
    salary_id = seeded_categories[("Salary", "income")]

    # Invalid amounts, titles, dates
    for bad_amt in (0, "-5", 10.5, "NaN", "Infinity", "0.004", "1000000000.00"):
        with pytest.raises(ValidationError):
            add_transaction("Test", bad_amt, "expense", food_id, "2026-03-15", db_path=db_path)  # type: ignore[arg-type]

    for bad_date in ("2023-02-29", "2026-04-31", "2026-13-01", "2026-3-5"):
        with pytest.raises(ValidationError):
            add_transaction("Test", "100", "expense", food_id, bad_date, db_path=db_path)

    with pytest.raises(ValidationError, match="future"):
        add_transaction(
            "Future Bill",
            "100",
            "expense",
            food_id,
            "2026-03-16",
            today=fixed_today,
            allow_future=False,
            db_path=db_path,
        )

    # Nonexistent category -> NotFoundError
    with pytest.raises(NotFoundError):
        add_transaction("Ghost", "100", "expense", 999_999, "2026-03-15", db_path=db_path)

    # Category type mismatch -> IntegrityError
    with pytest.raises(IntegrityError, match="cannot be used"):
        add_transaction("Mismatch", "100", "income", food_id, "2026-03-15", db_path=db_path)
    with pytest.raises(IntegrityError, match="cannot be used"):
        add_transaction("Mismatch", "100", "expense", salary_id, "2026-03-15", db_path=db_path)

    # SQL-injection strings in title and notes stored safely
    sqli = "'; DROP TABLE transactions; --"
    saved = add_transaction(sqli, "100", "expense", food_id, "2026-03-15", notes=sqli, db_path=db_path)
    assert saved["title"] == sqli
    assert saved["notes"] == sqli


# ---------------------------------------------------------------------------
# Querying, Searching, Filtering, Sorting & Pagination
# ---------------------------------------------------------------------------


def test_get_transactions_empty_db(db_path: Path) -> None:
    assert get_transactions(db_path=db_path) == []
    assert get_recent_transactions(db_path=db_path) == []


def test_get_transactions_search_filters_sorting_and_pagination(
    db_path: Path, seeded_categories: dict[tuple[str, str], int]
) -> None:
    salary_id = seeded_categories[("Salary", "income")]
    food_id = seeded_categories[("Food", "expense")]
    rent_id = seeded_categories[("Rent", "expense")]

    t1 = add_transaction(
        "Jan Salary", "50000", "income", salary_id, "2026-01-31", notes="100% bonus", db_path=db_path
    )
    t2 = add_transaction(
        "Feb_Rent", "15000", "expense", rent_id, "2026-02-28", notes="Paid via bank\\transfer", db_path=db_path
    )
    t3 = add_transaction(
        "Coffee Shop", "250", "expense", food_id, "2026-03-01", notes="Latte and muffin", db_path=db_path
    )
    t4 = add_transaction(
        "Lunch 50% Deal", "400", "expense", food_id, "2026-03-15", notes=None, db_path=db_path
    )

    # Default sort: transaction_date DESC, id DESC
    all_tx = get_transactions(db_path=db_path)
    assert [t["id"] for t in all_tx] == [t4["id"], t3["id"], t2["id"], t1["id"]]

    # Case-insensitive search across title and notes
    assert [t["id"] for t in get_transactions(search="MUFFIN", db_path=db_path)] == [t3["id"]]
    assert [t["id"] for t in get_transactions(search="coffee", db_path=db_path)] == [t3["id"]]

    # Literal LIKE wildcard characters '%', '_', '\' must NOT match unintended rows
    assert [t["id"] for t in get_transactions(search="50%", db_path=db_path)] == [t4["id"]]
    assert [t["id"] for t in get_transactions(search="Feb_Rent", db_path=db_path)] == [t2["id"]]
    assert [t["id"] for t in get_transactions(search="bank\\transfer", db_path=db_path)] == [t2["id"]]

    # SQL-injection string in search returns empty list without crashing
    assert get_transactions(search="' OR '1'='1", db_path=db_path) == []

    # Filters: category_id, transaction_type, inclusive start_date/end_date
    assert [t["id"] for t in get_transactions(category_id=food_id, db_path=db_path)] == [t4["id"], t3["id"]]
    assert [t["id"] for t in get_transactions(transaction_type="income", db_path=db_path)] == [t1["id"]]
    assert [
        t["id"]
        for t in get_transactions(start_date="2026-01-31", end_date="2026-02-28", db_path=db_path)
    ] == [t2["id"], t1["id"]]

    # Sorting by amount_paise ASC and title ASC
    by_amt = get_transactions(sort_by="amount_paise", sort_order="ASC", db_path=db_path)
    assert [t["id"] for t in by_amt] == [t3["id"], t4["id"], t2["id"], t1["id"]]

    by_id_asc = get_transactions(sort_by="id", sort_order="ASC", db_path=db_path)
    assert [t["id"] for t in by_id_asc] == [t1["id"], t2["id"], t3["id"], t4["id"]]

    # Pagination: limit + offset, and offset without limit
    page1 = get_transactions(limit=2, offset=0, db_path=db_path)
    page2 = get_transactions(limit=2, offset=2, db_path=db_path)
    offset_only = get_transactions(limit=None, offset=2, db_path=db_path)
    assert [t["id"] for t in page1] == [t4["id"], t3["id"]]
    assert [t["id"] for t in page2] == [t2["id"], t1["id"]]
    assert [t["id"] for t in offset_only] == [t2["id"], t1["id"]]

    # Recent transactions
    assert [t["id"] for t in get_recent_transactions(limit=2, db_path=db_path)] == [t4["id"], t3["id"]]


def test_get_transactions_and_recent_validation_errors(db_path: Path) -> None:
    with pytest.raises(ValidationError, match="start_date"):
        get_transactions(start_date="2026-03-15", end_date="2026-03-01", db_path=db_path)

    with pytest.raises(ValidationError, match="sort_by"):
        get_transactions(sort_by="amount_paise; DROP TABLE transactions", db_path=db_path)

    with pytest.raises(ValidationError):
        get_transactions(sort_order="SIDEWAYS", db_path=db_path)

    with pytest.raises(ValidationError):
        get_recent_transactions(limit=0, db_path=db_path)

    with pytest.raises(ValidationError):
        get_recent_transactions(limit=None, db_path=db_path)  # type: ignore[arg-type]


def test_get_transaction_by_id(sample_data: dict[str, object]) -> None:
    path = sample_data["db_path"]
    assert isinstance(path, Path)
    txs = get_transactions(db_path=path)
    fetched = get_transaction_by_id(txs[0]["id"], db_path=path)
    assert fetched == txs[0]

    with pytest.raises(NotFoundError):
        get_transaction_by_id(999_999, db_path=path)

    for bad in (0, -1, True, "1"):
        with pytest.raises(ValidationError):
            get_transaction_by_id(bad, db_path=path)  # type: ignore[arg-type]


# ---------------------------------------------------------------------------
# Updating & Deleting Transactions
# ---------------------------------------------------------------------------


def test_update_transaction_partial_and_full_type_switch(
    db_path: Path, seeded_categories: dict[tuple[str, str], int]
) -> None:
    food_id = seeded_categories[("Food", "expense")]
    rent_id = seeded_categories[("Rent", "expense")]
    salary_id = seeded_categories[("Salary", "income")]

    created = add_transaction(
        "Snack",
        "100.00",
        "expense",
        food_id,
        "2026-03-10",
        notes="Initial note",
        db_path=db_path,
    )

    # Partial update: title, amount, and clearing notes with None
    updated1 = update_transaction(
        created["id"],
        title="  Dinner  ",
        amount="350.50",
        notes=None,
        db_path=db_path,
    )
    assert updated1["title"] == "Dinner"
    assert updated1["amount_paise"] == 35_050
    assert updated1["amount_formatted"] == "₹350.50"
    assert updated1["notes"] is None
    assert updated1["category_id"] == food_id
    assert updated1["created_at"] == created["created_at"]
    assert updated1["updated_at"] >= created["updated_at"]

    # Partial category switch within same type + date update
    updated2 = update_transaction(
        created["id"],
        category_id=rent_id,
        transaction_date="2026-03-12",
        db_path=db_path,
    )
    assert updated2["category_id"] == rent_id
    assert updated2["category_name"] == "Rent"
    assert updated2["transaction_date"] == "2026-03-12"

    # Simultaneous switch of transaction_type + compatible category_id
    updated3 = update_transaction(
        created["id"],
        transaction_type="income",
        category_id=salary_id,
        db_path=db_path,
    )
    assert updated3["transaction_type"] == "income"
    assert updated3["category_id"] == salary_id
    assert updated3["category_name"] == "Salary"


def test_update_transaction_errors(
    db_path: Path,
    seeded_categories: dict[tuple[str, str], int],
    fixed_today: date,
) -> None:
    food_id = seeded_categories[("Food", "expense")]
    salary_id = seeded_categories[("Salary", "income")]
    tx = add_transaction("Lunch", "200", "expense", food_id, "2026-03-10", db_path=db_path)

    # Empty or unknown fields
    with pytest.raises(ValidationError):
        update_transaction(tx["id"], db_path=db_path)
    with pytest.raises(ValidationError, match="Unsupported"):
        update_transaction(tx["id"], idempotency_key="nope", db_path=db_path)

    # Missing transaction or missing category
    with pytest.raises(NotFoundError):
        update_transaction(999_999, title="New", db_path=db_path)
    with pytest.raises(NotFoundError):
        update_transaction(tx["id"], category_id=999_999, db_path=db_path)

    # Type mismatch when changing only category_id or only transaction_type
    with pytest.raises(IntegrityError):
        update_transaction(tx["id"], category_id=salary_id, db_path=db_path)
    with pytest.raises(IntegrityError):
        update_transaction(tx["id"], transaction_type="income", db_path=db_path)

    # Future date blocked when allow_future=False
    with pytest.raises(ValidationError, match="future"):
        update_transaction(
            tx["id"],
            transaction_date="2026-03-16",
            today=fixed_today,
            allow_future=False,
            db_path=db_path,
        )


def test_delete_transaction(
    db_path: Path, seeded_categories: dict[tuple[str, str], int]
) -> None:
    food_id = seeded_categories[("Food", "expense")]
    tx = add_transaction("Delete Me", "50", "expense", food_id, "2026-03-10", db_path=db_path)

    delete_transaction(tx["id"], db_path=db_path)
    with pytest.raises(NotFoundError):
        get_transaction_by_id(tx["id"], db_path=db_path)
    with pytest.raises(NotFoundError):
        delete_transaction(tx["id"], db_path=db_path)


# ---------------------------------------------------------------------------
# Repository Guards, Error Translation & Top-Level Exports
# ---------------------------------------------------------------------------


def test_repository_direct_whitelists_reject_bad_inputs(db_path: Path) -> None:
    with pytest.raises(ValueError):
        transaction_repository.list_transactions(sort_by="bad_col", db_path=db_path)
    with pytest.raises(ValueError):
        transaction_repository.list_transactions(sort_order="BAD", db_path=db_path)
    with pytest.raises(ValueError):
        transaction_repository.update_transaction(1, {}, db_path=db_path)
    with pytest.raises(ValueError):
        transaction_repository.update_transaction(1, {"id": 99}, db_path=db_path)


def test_transaction_sqlite_errors_translated_safely(
    db_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def boom(*args: object, **kwargs: object) -> object:
        raise sqlite3.OperationalError("raw sqlite error hidden from GUI")

    monkeypatch.setattr(transaction_repository, "list_transactions", boom)
    with pytest.raises(DatabaseError) as exc_info:
        get_transactions(db_path=db_path)
    assert "raw sqlite error hidden from GUI" not in str(exc_info.value)
    assert exc_info.value.details == "raw sqlite error hidden from GUI"


def test_backend_top_level_exports_transaction_api(
    db_path: Path, seeded_categories: dict[tuple[str, str], int]
) -> None:
    food_id = seeded_categories[("Food", "expense")]
    created = backend.add_transaction(
        "Exported Tx", "125.00", "expense", food_id, "2026-03-15", db_path=db_path
    )
    assert backend.get_transaction_by_id(created["id"], db_path=db_path) == created
    assert backend.get_recent_transactions(limit=5, db_path=db_path) == [created]
    assert backend.get_transactions(search="Exported", db_path=db_path) == [created]
    updated = backend.update_transaction(created["id"], title="Renamed Tx", db_path=db_path)
    assert updated["title"] == "Renamed Tx"
    backend.delete_transaction(created["id"], db_path=db_path)
    assert backend.get_transactions(db_path=db_path) == []
