"""Tests for monthly budget repository and budget service."""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
import sqlite3

import pytest

import backend
import backend.budget_service as budget_service_mod
from backend.budget_service import (
    calculate_budget_status,
    get_monthly_budget,
    set_monthly_budget,
)
from backend.exceptions import DatabaseError, ValidationError
from backend.transaction_service import add_transaction
from database.connection import get_connection
from repositories import budget_repository


# ---------------------------------------------------------------------------
# Creating, Upserting & Retrieving Monthly Budgets
# ---------------------------------------------------------------------------


def test_set_and_get_monthly_budget_upsert_semantics(
    db_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    timestamps = iter(
        [
            datetime(2026, 3, 1, 9, 0, 0, tzinfo=timezone.utc),
            datetime(2026, 3, 10, 14, 30, 0, tzinfo=timezone.utc),
        ]
    )

    class FakeDateTime(datetime):
        @classmethod
        def now(cls, tz=None):  # type: ignore[override]
            return next(timestamps)

    monkeypatch.setattr(budget_service_mod, "datetime", FakeDateTime)

    created = set_monthly_budget("2026-03", "25000.00", db_path=db_path)
    assert created["id"] > 0
    assert created["month"] == "2026-03"
    assert created["budget_limit_paise"] == 2_500_000
    assert created["budget_limit_formatted"] == "₹25,000.00"
    assert created["created_at"] == "2026-03-01T09:00:00+00:00"
    assert created["updated_at"] == created["created_at"]

    # Upsert on the same month updates limit & updated_at without duplicating or changing created_at
    updated = set_monthly_budget("2026-03", Decimal("30000.50"), db_path=db_path)
    assert updated["id"] == created["id"]
    assert updated["budget_limit_paise"] == 3_000_050
    assert updated["budget_limit_formatted"] == "₹30,000.50"
    assert updated["created_at"] == created["created_at"]
    assert updated["updated_at"] == "2026-03-10T14:30:00+00:00"

    assert get_monthly_budget("2026-03", db_path=db_path) == updated
    assert get_monthly_budget("2026-04", db_path=db_path) is None

    with get_connection(db_path) as conn:
        row_count = conn.execute("SELECT COUNT(*) FROM budgets;").fetchone()[0]
    assert row_count == 1


def test_set_monthly_budget_rounding_and_validation(db_path: Path) -> None:
    rounded = set_monthly_budget("2026-01", "10.999", db_path=db_path)
    assert rounded["budget_limit_paise"] == 1100
    assert rounded["budget_limit_formatted"] == "₹11.00"

    min_budget = set_monthly_budget("2026-02", "0.005", db_path=db_path)
    assert min_budget["budget_limit_paise"] == 1

    for bad_month in ("2026-00", "2026-13", "2026-3", "2026-03-01", "", None):
        with pytest.raises(ValidationError):
            set_monthly_budget(bad_month, "1000", db_path=db_path)  # type: ignore[arg-type]
        with pytest.raises(ValidationError):
            get_monthly_budget(bad_month, db_path=db_path)  # type: ignore[arg-type]

    for bad_amt in (0, "-100", 100.5, "NaN", "Infinity", "0.004", "1000000000.00"):
        with pytest.raises(ValidationError):
            set_monthly_budget("2026-05", bad_amt, db_path=db_path)  # type: ignore[arg-type]


# ---------------------------------------------------------------------------
# Budget Status, Thresholds & Overspend Calculations
# ---------------------------------------------------------------------------


def test_calculate_budget_status_without_budget(
    db_path: Path, seeded_categories: dict[tuple[str, str], int]
) -> None:
    # Empty DB without budget
    empty_status = calculate_budget_status("2026-03", db_path=db_path)
    assert empty_status == {
        "month": "2026-03",
        "has_budget": False,
        "budget_paise": None,
        "budget_formatted": None,
        "spent_paise": 0,
        "spent_formatted": "₹0.00",
        "remaining_paise": None,
        "remaining_formatted": None,
        "utilization_pct": None,
        "alerts": [],
        "is_overspent": False,
    }

    # Expenses still reported even when has_budget=False
    food_id = seeded_categories[("Food", "expense")]
    add_transaction("Dinner", "450.00", "expense", food_id, "2026-03-10", db_path=db_path)

    no_budget_spent = calculate_budget_status("2026-03", db_path=db_path)
    assert no_budget_spent["has_budget"] is False
    assert no_budget_spent["spent_paise"] == 45_000
    assert no_budget_spent["spent_formatted"] == "₹450.00"
    assert no_budget_spent["alerts"] == []
    assert no_budget_spent["is_overspent"] is False


def test_calculate_budget_status_thresholds_month_isolation_and_overspend(
    db_path: Path, seeded_categories: dict[tuple[str, str], int]
) -> None:
    food_id = seeded_categories[("Food", "expense")]
    salary_id = seeded_categories[("Salary", "income")]

    set_monthly_budget("2026-03", "1000.00", db_path=db_path)  # 100,000 paise

    # Zero expenses
    s0 = calculate_budget_status("2026-03", db_path=db_path)
    assert s0["has_budget"] is True
    assert s0["budget_paise"] == 100_000
    assert s0["spent_paise"] == 0
    assert s0["remaining_paise"] == 100_000
    assert s0["remaining_formatted"] == "₹1,000.00"
    assert s0["utilization_pct"] == 0.0
    assert s0["alerts"] == []
    assert s0["is_overspent"] is False

    # Income in same month and expenses in adjacent months must NOT count toward 2026-03
    add_transaction("Salary", "50000.00", "income", salary_id, "2026-03-01", db_path=db_path)
    add_transaction("Feb Expense", "900.00", "expense", food_id, "2026-02-28", db_path=db_path)
    add_transaction("Apr Expense", "900.00", "expense", food_id, "2026-04-01", db_path=db_path)
    assert calculate_budget_status("2026-03", db_path=db_path)["spent_paise"] == 0

    # Display rounds 79.996% -> 80.00%, yet exact utilization is below 80% -> NO alert!
    add_transaction("Near 80%", "799.96", "expense", food_id, "2026-03-05", db_path=db_path)
    s_near_80 = calculate_budget_status("2026-03", db_path=db_path)
    assert s_near_80["spent_paise"] == 79_996
    assert s_near_80["utilization_pct"] == 80.0
    assert s_near_80["alerts"] == []

    # Reaching exact 80.00% triggers [80]
    add_transaction("Hit 80%", "0.04", "expense", food_id, "2026-03-06", db_path=db_path)
    s_at_80 = calculate_budget_status("2026-03", db_path=db_path)
    assert s_at_80["spent_paise"] == 80_000
    assert s_at_80["remaining_paise"] == 20_000
    assert s_at_80["utilization_pct"] == 80.0
    assert s_at_80["alerts"] == [80]
    assert s_at_80["is_overspent"] is False

    # Reaching exact 100.00% triggers [80, 100], remaining=0, not overspent yet
    add_transaction("Hit 100%", "200.00", "expense", food_id, "2026-03-10", db_path=db_path)
    s_at_100 = calculate_budget_status("2026-03", db_path=db_path)
    assert s_at_100["spent_paise"] == 100_000
    assert s_at_100["remaining_paise"] == 0
    assert s_at_100["remaining_formatted"] == "₹0.00"
    assert s_at_100["utilization_pct"] == 100.0
    assert s_at_100["alerts"] == [80, 100]
    assert s_at_100["is_overspent"] is False

    # Overspending to 125.00% produces negative remaining balance
    add_transaction("Overspend", "250.00", "expense", food_id, "2026-03-31", db_path=db_path)
    s_over = calculate_budget_status("2026-03", db_path=db_path)
    assert s_over["spent_paise"] == 125_000
    assert s_over["remaining_paise"] == -25_000
    assert s_over["remaining_formatted"] == "-₹250.00"
    assert s_over["utilization_pct"] == 125.0
    assert s_over["alerts"] == [80, 100]
    assert s_over["is_overspent"] is True

    # Custom thresholds (unsorted, duplicated, Decimal)
    s_custom = calculate_budget_status(
        "2026-03",
        thresholds=[150, 50, Decimal("125.0"), 50],
        db_path=db_path,
    )
    assert s_custom["alerts"] == [50, Decimal("125.0")]


def test_calculate_budget_status_invalid_thresholds(db_path: Path) -> None:
    for bad in ((), [], (0,), (-10,), (True,), (1001,), (80.0,)):
        with pytest.raises(ValidationError):
            calculate_budget_status("2026-03", thresholds=bad, db_path=db_path)  # type: ignore[arg-type]


def test_budget_sqlite_errors_translated_safely(
    db_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def boom(*args: object, **kwargs: object) -> object:
        raise sqlite3.OperationalError("secret budget table path leak")

    monkeypatch.setattr(budget_repository, "get_budget_by_month", boom)
    with pytest.raises(DatabaseError) as exc_info:
        get_monthly_budget("2026-03", db_path=db_path)
    assert "secret budget table path leak" not in str(exc_info.value)
    assert exc_info.value.details == "secret budget table path leak"


def test_backend_top_level_exports_budget_api(db_path: Path) -> None:
    b = backend.set_monthly_budget("2026-03", "1500.00", db_path=db_path)
    assert backend.get_monthly_budget("2026-03", db_path=db_path) == b
    status = backend.calculate_budget_status("2026-03", db_path=db_path)
    assert status["has_budget"] is True
    assert status["budget_paise"] == 150_000
