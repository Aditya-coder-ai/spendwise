"""Deterministic tests for dashboard and monthly summary services."""

from __future__ import annotations

from datetime import date, datetime
from pathlib import Path
import sqlite3

import pytest

import backend
from backend.budget_service import set_monthly_budget
from backend.dashboard_service import get_dashboard_summary, get_monthly_summary
from backend.exceptions import DatabaseError, ValidationError
from backend.transaction_service import add_transaction
from repositories import transaction_repository


def test_dashboard_and_monthly_summary_on_empty_db(
    db_path: Path, fixed_today: date
) -> None:
    monthly = get_monthly_summary("2026-03", db_path=db_path)
    assert monthly == {
        "month": "2026-03",
        "income_paise": 0,
        "income_formatted": "₹0.00",
        "expense_paise": 0,
        "expense_formatted": "₹0.00",
        "net_paise": 0,
        "net_formatted": "₹0.00",
        "income_count": 0,
        "expense_count": 0,
        "transaction_count": 0,
    }

    dash = get_dashboard_summary(today=fixed_today, db_path=db_path)
    assert dash["month"] == "2026-03"
    assert dash["total_income_paise"] == 0
    assert dash["total_income_formatted"] == "₹0.00"
    assert dash["total_expense_paise"] == 0
    assert dash["total_expense_formatted"] == "₹0.00"
    assert dash["available_balance_paise"] == 0
    assert dash["available_balance_formatted"] == "₹0.00"
    assert dash["monthly_income_paise"] == 0
    assert dash["monthly_expense_paise"] == 0
    assert dash["monthly_net_paise"] == 0
    assert dash["monthly_budget_paise"] is None
    assert dash["monthly_budget_formatted"] is None
    assert dash["remaining_budget_paise"] is None
    assert dash["remaining_budget_formatted"] is None
    assert dash["budget_status"]["has_budget"] is False
    assert dash["recent_transactions"] == []


def test_dashboard_and_monthly_summary_hand_calculated_multi_month(
    db_path: Path,
    seeded_categories: dict[tuple[str, str], int],
    fixed_today: date,
) -> None:
    salary_id = seeded_categories[("Salary", "income")]
    freelance_id = seeded_categories[("Freelance", "income")]
    food_id = seeded_categories[("Food", "expense")]
    rent_id = seeded_categories[("Rent", "expense")]

    # Feb 2026 (prior month): Income ₹40,000.00, Expense ₹12,000.00
    add_transaction("Feb Salary", "40000.00", "income", salary_id, "2026-02-01", db_path=db_path)
    add_transaction("Feb Rent", "12000.00", "expense", rent_id, "2026-02-28", db_path=db_path)

    # Mar 2026 (target month): Income ₹50,000 + ₹10,500.50 = ₹60,500.50; Expense ₹15,000 + ₹3,250.25 = ₹18,250.25
    add_transaction("Mar Salary", "50000.00", "income", salary_id, "2026-03-01", db_path=db_path)
    add_transaction("Mar Freelance", "10500.50", "income", freelance_id, "2026-03-10", db_path=db_path)
    add_transaction("Mar Rent", "15000.00", "expense", rent_id, "2026-03-05", db_path=db_path)
    tx_latest = add_transaction("Mar Groceries", "3250.25", "expense", food_id, "2026-03-31", db_path=db_path)

    # Budget for Mar 2026: ₹20,000.00 (spent ₹18,250.25 -> 91.25% -> alerts [80], remaining ₹1,749.75)
    set_monthly_budget("2026-03", "20000.00", db_path=db_path)

    # Hand-calculated monthly summary for 2026-03
    mar = get_monthly_summary("2026-03", db_path=db_path)
    assert mar == {
        "month": "2026-03",
        "income_paise": 6_050_050,
        "income_formatted": "₹60,500.50",
        "expense_paise": 1_825_025,
        "expense_formatted": "₹18,250.25",
        "net_paise": 4_225_025,
        "net_formatted": "₹42,250.25",
        "income_count": 2,
        "expense_count": 2,
        "transaction_count": 4,
    }

    # Verify both explicit month and injectable today produce identical snapshots
    dash_by_today = get_dashboard_summary(today=fixed_today, recent_limit=2, db_path=db_path)
    dash_by_month = get_dashboard_summary(month="2026-03", recent_limit=2, db_path=db_path)
    assert dash_by_today == dash_by_month

    # All-time totals:
    # Total Income  = 40,000 + 60,500.50 = ₹1,00,500.50 (10,050,050 paise)
    # Total Expense = 12,000 + 18,250.25 = ₹30,250.25   (3,025,025 paise)
    # Available     = ₹70,250.25 (7,025,025 paise)
    assert dash_by_today["total_income_paise"] == 10_050_050
    assert dash_by_today["total_income_formatted"] == "₹1,00,500.50"
    assert dash_by_today["total_expense_paise"] == 3_025_025
    assert dash_by_today["total_expense_formatted"] == "₹30,250.25"
    assert dash_by_today["available_balance_paise"] == 7_025_025
    assert dash_by_today["available_balance_formatted"] == "₹70,250.25"

    assert dash_by_today["monthly_income_paise"] == 6_050_050
    assert dash_by_today["monthly_expense_paise"] == 1_825_025
    assert dash_by_today["monthly_net_paise"] == 4_225_025
    assert dash_by_today["monthly_budget_paise"] == 2_000_000
    assert dash_by_today["monthly_budget_formatted"] == "₹20,000.00"
    assert dash_by_today["remaining_budget_paise"] == 174_975
    assert dash_by_today["remaining_budget_formatted"] == "₹1,749.75"
    assert dash_by_today["budget_status"]["utilization_pct"] == 91.25
    assert dash_by_today["budget_status"]["alerts"] == [80]
    assert len(dash_by_today["recent_transactions"]) == 2
    assert dash_by_today["recent_transactions"][0] == tx_latest


def test_dashboard_negative_balance_and_overspent_budget(
    db_path: Path, seeded_categories: dict[tuple[str, str], int]
) -> None:
    salary_id = seeded_categories[("Salary", "income")]
    food_id = seeded_categories[("Food", "expense")]

    add_transaction("Small Income", "1000.00", "income", salary_id, "2026-03-02", db_path=db_path)
    add_transaction("Big Expense", "2500.00", "expense", food_id, "2026-03-05", db_path=db_path)
    set_monthly_budget("2026-03", "2000.00", db_path=db_path)

    dash = get_dashboard_summary(month="2026-03", db_path=db_path)
    assert dash["available_balance_paise"] == -150_000
    assert dash["available_balance_formatted"] == "-₹1,500.00"
    assert dash["monthly_net_paise"] == -150_000
    assert dash["monthly_net_formatted"] == "-₹1,500.00"
    assert dash["remaining_budget_paise"] == -50_000
    assert dash["remaining_budget_formatted"] == "-₹500.00"
    assert dash["budget_status"]["is_overspent"] is True
    assert dash["budget_status"]["alerts"] == [80, 100]


def test_dashboard_validation_and_error_translation(
    db_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with pytest.raises(ValidationError):
        get_monthly_summary("2026-13", db_path=db_path)
    with pytest.raises(ValidationError):
        get_dashboard_summary(month="bad", db_path=db_path)
    with pytest.raises(ValidationError):
        get_dashboard_summary(today=datetime(2026, 3, 15, 10, 0), db_path=db_path)  # type: ignore[arg-type]
    with pytest.raises(ValidationError):
        get_dashboard_summary(today=date(1899, 12, 31), db_path=db_path)
    with pytest.raises(ValidationError):
        get_dashboard_summary(month="2026-03", recent_limit=0, db_path=db_path)
    with pytest.raises(ValidationError):
        get_dashboard_summary(month="2026-03", recent_limit=None, db_path=db_path)  # type: ignore[arg-type]

    def boom(*args: object, **kwargs: object) -> object:
        raise sqlite3.OperationalError("raw sqlite error in dashboard")

    monkeypatch.setattr(transaction_repository, "get_overall_totals", boom)
    with pytest.raises(DatabaseError) as exc_info:
        get_dashboard_summary(month="2026-03", db_path=db_path)
    assert "raw sqlite error in dashboard" not in str(exc_info.value)


def test_backend_top_level_exports_dashboard_api(sample_data: dict[str, object]) -> None:
    path = sample_data["db_path"]
    assert isinstance(path, Path)
    monthly = backend.get_monthly_summary("2026-03", db_path=path)
    dash = backend.get_dashboard_summary("2026-03", db_path=path)
    assert monthly["income_paise"] == 5_000_000
    assert monthly["expense_paise"] == 1_750_000
    assert dash["available_balance_paise"] == 3_250_000
    assert dash["remaining_budget_paise"] == 750_000
    assert len(dash["recent_transactions"]) == 3
