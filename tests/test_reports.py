"""Tests for reporting repository aggregations, report services, Pandas DataFrames, and E2E consistency."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
import sqlite3

import pandas as pd
import pytest

import backend
from backend.budget_service import set_monthly_budget
from backend.category_service import add_category
from backend.dashboard_service import get_dashboard_summary
from backend.exceptions import DatabaseError, ValidationError
from backend.report_service import (
    get_category_expense_dataframe,
    get_category_expense_summary,
    get_date_range_summary,
    get_monthly_report,
    get_spending_trends,
    get_spending_trends_dataframe,
)
from backend.transaction_service import add_transaction
from repositories import transaction_repository


# ---------------------------------------------------------------------------
# Repository Reporting Aggregations (Task 7 Action 1)
# ---------------------------------------------------------------------------


def test_repository_reporting_queries_on_empty_db(db_path: Path) -> None:
    assert transaction_repository.get_monthly_totals("2026-03", db_path=db_path) == {
        "income_paise": 0,
        "expense_paise": 0,
        "income_count": 0,
        "expense_count": 0,
        "transaction_count": 0,
    }
    assert transaction_repository.get_date_range_totals(
        "2026-01-01", "2026-03-31", db_path=db_path
    ) == {
        "income_paise": 0,
        "expense_paise": 0,
        "income_count": 0,
        "expense_count": 0,
        "transaction_count": 0,
    }
    assert (
        transaction_repository.get_category_totals_in_range(
            "2026-01-01", "2026-03-31", db_path=db_path
        )
        == []
    )
    assert (
        transaction_repository.get_monthly_series_totals(
            "2025-10", "2026-03", db_path=db_path
        )
        == []
    )


def test_repository_monthly_boundaries_leap_feb_and_dec_to_jan(
    db_path: Path, seeded_categories: dict[tuple[str, str], int]
) -> None:
    salary_id = seeded_categories[("Salary", "income")]
    food_id = seeded_categories[("Food", "expense")]
    rent_id = seeded_categories[("Rent", "expense")]

    # Leap-year February 2024 including Feb 29, plus Mar 1 boundary
    add_transaction("Leap Income", "5000.00", "income", salary_id, "2024-02-01", db_path=db_path)
    add_transaction("Leap Expense", "1200.00", "expense", food_id, "2024-02-29", db_path=db_path)
    add_transaction("Mar 1 Expense", "300.00", "expense", food_id, "2024-03-01", db_path=db_path)

    # Dec 2025 -> Jan 2026 boundary
    add_transaction("Dec Rent", "10000.00", "expense", rent_id, "2025-12-31", db_path=db_path)
    add_transaction("Jan Salary", "25000.00", "income", salary_id, "2026-01-01", db_path=db_path)
    add_transaction("Feb Coffee", "200.00", "expense", food_id, "2026-02-14", db_path=db_path)

    feb_2024 = transaction_repository.get_monthly_totals("2024-02", db_path=db_path)
    assert feb_2024 == {
        "income_paise": 500_000,
        "expense_paise": 120_000,
        "income_count": 1,
        "expense_count": 1,
        "transaction_count": 2,
    }

    dec_2025 = transaction_repository.get_monthly_totals("2025-12", db_path=db_path)
    assert dec_2025["expense_paise"] == 1_000_000
    assert dec_2025["income_paise"] == 0

    series = transaction_repository.get_monthly_series_totals(
        "2025-11", "2026-02", db_path=db_path
    )
    assert series == [
        {
            "month": "2025-12",
            "income_paise": 0,
            "expense_paise": 1_000_000,
            "income_count": 0,
            "expense_count": 1,
            "transaction_count": 1,
        },
        {
            "month": "2026-01",
            "income_paise": 2_500_000,
            "expense_paise": 0,
            "income_count": 1,
            "expense_count": 0,
            "transaction_count": 1,
        },
        {
            "month": "2026-02",
            "income_paise": 0,
            "expense_paise": 20_000,
            "income_count": 0,
            "expense_count": 1,
            "transaction_count": 1,
        },
    ]


def test_repository_date_range_and_category_totals(
    db_path: Path, seeded_categories: dict[tuple[str, str], int]
) -> None:
    salary_id = seeded_categories[("Salary", "income")]
    food_id = seeded_categories[("Food", "expense")]
    rent_id = seeded_categories[("Rent", "expense")]

    add_transaction("Before", "100.00", "expense", food_id, "2026-02-28", db_path=db_path)
    add_transaction("Start Inc", "5000.00", "income", salary_id, "2026-03-01", db_path=db_path)
    add_transaction("Rent", "1500.00", "expense", rent_id, "2026-03-05", db_path=db_path)
    add_transaction("Food A", "200.00", "expense", food_id, "2026-03-10", db_path=db_path)
    add_transaction("Food B", "300.00", "expense", food_id, "2026-03-31", db_path=db_path)
    add_transaction("After", "999.00", "expense", food_id, "2026-04-01", db_path=db_path)

    totals = transaction_repository.get_date_range_totals(
        "2026-03-01", "2026-03-31", db_path=db_path
    )
    assert totals == {
        "income_paise": 500_000,
        "expense_paise": 200_000,
        "income_count": 1,
        "expense_count": 3,
        "transaction_count": 4,
    }

    exp_cats = transaction_repository.get_category_totals_in_range(
        "2026-03-01", "2026-03-31", transaction_type="expense", db_path=db_path
    )
    assert exp_cats == [
        {
            "category_id": rent_id,
            "category_name": "Rent",
            "transaction_type": "expense",
            "total_paise": 150_000,
            "transaction_count": 1,
        },
        {
            "category_id": food_id,
            "category_name": "Food",
            "transaction_type": "expense",
            "total_paise": 50_000,
            "transaction_count": 2,
        },
    ]

    all_cats = transaction_repository.get_category_totals_in_range(
        "2026-03-01", "2026-03-31", transaction_type=None, db_path=db_path
    )
    assert [c["category_name"] for c in all_cats] == ["Salary", "Rent", "Food"]

    with pytest.raises(ValueError):
        transaction_repository.get_category_totals_in_range(
            "2026-03-01", "2026-03-31", transaction_type="transfer", db_path=db_path
        )


# ---------------------------------------------------------------------------
# Report Service Tests (Task 7 Action 2)
# ---------------------------------------------------------------------------


def test_reports_on_empty_database(db_path: Path, fixed_today: date) -> None:
    report = get_monthly_report("2026-03", db_path=db_path)
    assert report["month"] == "2026-03"
    assert report["start_date"] == "2026-03-01"
    assert report["end_date"] == "2026-03-31"
    assert report["income_paise"] == 0
    assert report["expense_paise"] == 0
    assert report["net_paise"] == 0
    assert report["savings_rate_pct"] is None
    assert report["savings_rate_formatted"] is None
    assert report["budget_status"]["has_budget"] is False
    assert report["expense_breakdown"] == []
    assert report["income_breakdown"] == []

    cat_summary = get_category_expense_summary("2026-03-01", "2026-03-31", db_path=db_path)
    assert cat_summary == {
        "start_date": "2026-03-01",
        "end_date": "2026-03-31",
        "total_expense_paise": 0,
        "total_expense_formatted": "₹0.00",
        "categories": [],
    }

    range_summary = get_date_range_summary("2026-03-01", "2026-03-31", db_path=db_path)
    assert range_summary["income_paise"] == 0
    assert range_summary["expense_paise"] == 0
    assert range_summary["net_paise"] == 0
    assert range_summary["expense_breakdown"] == []
    assert range_summary["income_breakdown"] == []

    trends = get_spending_trends(months=6, today=fixed_today, db_path=db_path)
    assert [t["month"] for t in trends] == [
        "2025-10",
        "2025-11",
        "2025-12",
        "2026-01",
        "2026-02",
        "2026-03",
    ]
    assert all(
        t["income_paise"] == 0
        and t["expense_paise"] == 0
        and t["net_paise"] == 0
        and t["transaction_count"] == 0
        for t in trends
    )


def test_monthly_report_positive_negative_zero_income_zero_expense_and_leap_feb(
    db_path: Path, seeded_categories: dict[tuple[str, str], int]
) -> None:
    salary_id = seeded_categories[("Salary", "income")]
    freelance_id = seeded_categories[("Freelance", "income")]
    food_id = seeded_categories[("Food", "expense")]
    rent_id = seeded_categories[("Rent", "expense")]

    # 1. Leap-year Feb 2024: positive net savings + budget integration
    add_transaction("Feb Salary", "8000.00", "income", salary_id, "2024-02-01", db_path=db_path)
    add_transaction("Feb Side", "2000.00", "income", freelance_id, "2024-02-15", db_path=db_path)
    add_transaction("Feb Rent", "3000.00", "expense", rent_id, "2024-02-10", db_path=db_path)
    add_transaction("Feb Leap Food", "1000.00", "expense", food_id, "2024-02-29", db_path=db_path)
    add_transaction("Mar 1 Spill", "500.00", "expense", food_id, "2024-03-01", db_path=db_path)
    set_monthly_budget("2024-02", "5000.00", db_path=db_path)  # spent 4000 -> 80% alert

    leap_rep = get_monthly_report("2024-02", db_path=db_path)
    assert leap_rep["start_date"] == "2024-02-01"
    assert leap_rep["end_date"] == "2024-02-29"
    assert leap_rep["income_paise"] == 1_000_000
    assert leap_rep["expense_paise"] == 400_000
    assert leap_rep["net_paise"] == 600_000
    assert leap_rep["net_formatted"] == "₹6,000.00"
    assert leap_rep["savings_rate_pct"] == Decimal("60.00")
    assert leap_rep["savings_rate_formatted"] == "60.00%"
    assert leap_rep["budget_status"]["has_budget"] is True
    assert leap_rep["budget_status"]["alerts"] == [80]
    assert [(i["category_name"], i["percentage"]) for i in leap_rep["expense_breakdown"]] == [
        ("Rent", Decimal("75.00")),
        ("Food", Decimal("25.00")),
    ]
    assert [(i["category_name"], i["percentage"]) for i in leap_rep["income_breakdown"]] == [
        ("Salary", Decimal("80.00")),
        ("Freelance", Decimal("20.00")),
    ]

    # 2. Non-leap Feb 2023 bounds + negative net savings (overspend)
    add_transaction("2023 Income", "1000.00", "income", salary_id, "2023-02-05", db_path=db_path)
    add_transaction("2023 Expense", "1500.00", "expense", food_id, "2023-02-28", db_path=db_path)
    neg_rep = get_monthly_report("2023-02", db_path=db_path)
    assert neg_rep["end_date"] == "2023-02-28"
    assert neg_rep["net_paise"] == -50_000
    assert neg_rep["net_formatted"] == "-₹500.00"
    assert neg_rep["savings_rate_pct"] == Decimal("-50.00")
    assert neg_rep["savings_rate_formatted"] == "-50.00%"

    # 3. Zero income month (expenses only) -> savings_rate_pct is None
    add_transaction("Only Expense", "250.00", "expense", food_id, "2025-05-10", db_path=db_path)
    zero_inc = get_monthly_report("2025-05", db_path=db_path)
    assert zero_inc["income_paise"] == 0
    assert zero_inc["expense_paise"] == 25_000
    assert zero_inc["net_paise"] == -25_000
    assert zero_inc["savings_rate_pct"] is None
    assert zero_inc["savings_rate_formatted"] is None
    assert zero_inc["income_breakdown"] == []
    assert zero_inc["expense_breakdown"][0]["percentage"] == Decimal("100.00")

    # 4. Zero expense month (income only) -> savings_rate_pct is 100.00
    add_transaction("Only Income", "3000.00", "income", salary_id, "2025-06-10", db_path=db_path)
    zero_exp = get_monthly_report("2025-06", db_path=db_path)
    assert zero_exp["expense_paise"] == 0
    assert zero_exp["savings_rate_pct"] == Decimal("100.00")
    assert zero_exp["expense_breakdown"] == []
    assert zero_exp["income_breakdown"][0]["percentage"] == Decimal("100.00")


def test_category_expense_summary_exact_decimal_round_half_up_and_inclusive_bounds(
    db_path: Path, seeded_categories: dict[tuple[str, str], int]
) -> None:
    food_id = seeded_categories[("Food", "expense")]
    rent_id = seeded_categories[("Rent", "expense")]
    bills_id = seeded_categories[("Bills", "expense")]
    salary_id = seeded_categories[("Salary", "income")]

    # Outside range and income (must be ignored)
    add_transaction("Before", "999.00", "expense", food_id, "2026-02-28", db_path=db_path)
    add_transaction("After", "999.00", "expense", food_id, "2026-04-01", db_path=db_path)
    add_transaction("Income", "5000.00", "income", salary_id, "2026-03-15", db_path=db_path)

    # Exact 1/2, 1/3, 1/6 split: 300.00, 200.00, 100.00 -> total 600.00
    add_transaction("Rent", "300.00", "expense", rent_id, "2026-03-01", db_path=db_path)
    add_transaction("Food", "200.00", "expense", food_id, "2026-03-15", db_path=db_path)
    add_transaction("Bills", "100.00", "expense", bills_id, "2026-03-31", db_path=db_path)

    summary = get_category_expense_summary(
        date(2026, 3, 1), date(2026, 3, 31), db_path=db_path
    )
    assert summary["start_date"] == "2026-03-01"
    assert summary["end_date"] == "2026-03-31"
    assert summary["total_expense_paise"] == 60_000
    assert summary["total_expense_formatted"] == "₹600.00"
    assert [
        (c["category_name"], c["amount_paise"], c["percentage"], c["percentage_formatted"])
        for c in summary["categories"]
    ] == [
        ("Rent", 30_000, Decimal("50.00"), "50.00%"),
        ("Food", 20_000, Decimal("33.33"), "33.33%"),
        ("Bills", 10_000, Decimal("16.67"), "16.67%"),
    ]
    assert all(isinstance(c["percentage"], Decimal) for c in summary["categories"])

    # Dedicated ROUND_HALF_UP tie test: 10.05 / 200.00 = 5.025% -> 5.03% (not 5.02% half-even)
    add_transaction("Tie Food", "10.05", "expense", food_id, "2026-04-10", db_path=db_path)
    add_transaction("Tie Rent", "189.95", "expense", rent_id, "2026-04-11", db_path=db_path)
    tie_summary = get_category_expense_summary("2026-04-10", "2026-04-11", db_path=db_path)
    by_name = {c["category_name"]: c["percentage"] for c in tie_summary["categories"]}
    assert by_name["Food"] == Decimal("5.03")
    assert by_name["Rent"] == Decimal("94.98")


def test_spending_trends_dec_to_jan_and_missing_months_zero_filled(
    db_path: Path, seeded_categories: dict[tuple[str, str], int], fixed_today: date
) -> None:
    salary_id = seeded_categories[("Salary", "income")]
    food_id = seeded_categories[("Food", "expense")]

    # Populate Oct 2025, Dec 2025, Feb 2026; leave Nov 2025, Jan 2026, Mar 2026 empty
    add_transaction("Oct Inc", "1000.00", "income", salary_id, "2025-10-15", db_path=db_path)
    add_transaction("Dec Exp", "400.00", "expense", food_id, "2025-12-31", db_path=db_path)
    add_transaction("Feb Inc", "2000.00", "income", salary_id, "2026-02-01", db_path=db_path)
    add_transaction("Feb Exp", "500.00", "expense", food_id, "2026-02-28", db_path=db_path)

    trends_today = get_spending_trends(months=6, today=fixed_today, db_path=db_path)
    trends_end = get_spending_trends(months=6, end_month="2026-03", db_path=db_path)
    assert trends_today == trends_end

    assert [(t["month"], t["income_paise"], t["expense_paise"], t["net_paise"]) for t in trends_today] == [
        ("2025-10", 100_000, 0, 100_000),
        ("2025-11", 0, 0, 0),
        ("2025-12", 0, 40_000, -40_000),
        ("2026-01", 0, 0, 0),
        ("2026-02", 200_000, 50_000, 150_000),
        ("2026-03", 0, 0, 0),
    ]
    assert trends_today[2]["net_formatted"] == "-₹400.00"

    # Single month trend
    single = get_spending_trends(months=1, end_month="2026-02", db_path=db_path)
    assert len(single) == 1
    assert single[0]["month"] == "2026-02"


def test_pandas_dataframes_empty_and_populated(
    db_path: Path, seeded_categories: dict[tuple[str, str], int]
) -> None:
    # Empty category DataFrame retains exact schema
    empty_cat_df = get_category_expense_dataframe(
        "2026-03-01", "2026-03-31", db_path=db_path
    )
    assert isinstance(empty_cat_df, pd.DataFrame)
    assert empty_cat_df.empty
    assert list(empty_cat_df.columns) == [
        "category_id",
        "category_name",
        "amount_paise",
        "amount_rupees",
        "amount_formatted",
        "percentage",
        "percentage_formatted",
        "transaction_count",
    ]

    # Empty trends DataFrame still has N zero-filled rows and exact columns
    empty_trends_df = get_spending_trends_dataframe(
        months=3, end_month="2026-03", db_path=db_path
    )
    assert isinstance(empty_trends_df, pd.DataFrame)
    assert len(empty_trends_df) == 3
    assert list(empty_trends_df["month"]) == ["2026-01", "2026-02", "2026-03"]
    assert list(empty_trends_df["expense_paise"]) == [0, 0, 0]

    # Populated DataFrames
    food_id = seeded_categories[("Food", "expense")]
    add_transaction("Dinner", "250.50", "expense", food_id, "2026-03-10", db_path=db_path)

    cat_df = get_category_expense_dataframe("2026-03-01", "2026-03-31", db_path=db_path)
    assert len(cat_df) == 1
    assert cat_df.loc[0, "category_name"] == "Food"
    assert cat_df.loc[0, "amount_paise"] == 25_050
    assert cat_df.loc[0, "amount_rupees"] == Decimal("250.50")
    assert cat_df.loc[0, "percentage"] == Decimal("100.00")

    trends_df = get_spending_trends_dataframe(
        months=2, end_month="2026-03", db_path=db_path
    )
    assert list(trends_df["expense_rupees"]) == [Decimal("0.00"), Decimal("250.50")]


def test_report_validation_and_error_translation(
    db_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for bad_start, bad_end in [
        ("2026-03-31", "2026-03-01"),
        ("2026-02-29", "2026-03-01"),
        (None, "2026-03-01"),
        ("2026-03-01", None),
    ]:
        with pytest.raises(ValidationError):
            get_category_expense_summary(bad_start, bad_end, db_path=db_path)  # type: ignore[arg-type]
        with pytest.raises(ValidationError):
            get_date_range_summary(bad_start, bad_end, db_path=db_path)  # type: ignore[arg-type]

    for bad_months in (0, -2, True, 121, "6"):
        with pytest.raises(ValidationError):
            get_spending_trends(months=bad_months, end_month="2026-03", db_path=db_path)  # type: ignore[arg-type]

    with pytest.raises(ValidationError):
        get_spending_trends(months=3, end_month="1900-02", db_path=db_path)
    with pytest.raises(ValidationError):
        get_spending_trends(
            months=3,
            today=datetime(2026, 3, 15, 10, 0),  # type: ignore[arg-type]
            db_path=db_path,
        )
    with pytest.raises(ValidationError):
        get_spending_trends(months=3, today=date(1899, 12, 31), db_path=db_path)
    with pytest.raises(ValidationError):
        get_monthly_report("2026-13", db_path=db_path)

    def boom(*args: object, **kwargs: object) -> object:
        raise sqlite3.OperationalError("secret report sql leak")

    monkeypatch.setattr(transaction_repository, "get_monthly_series_totals", boom)
    with pytest.raises(DatabaseError) as exc_info:
        get_spending_trends(months=3, end_month="2026-03", db_path=db_path)
    assert "secret report sql leak" not in str(exc_info.value)


def test_end_to_end_backend_workflow_and_report_consistency(db_path: Path) -> None:
    """E2E integration test: categories -> transactions -> budget -> dashboard & reports."""
    # 1. Create custom categories
    bonus_cat = add_category("Performance Bonus", "income", db_path=db_path)
    coffee_cat = add_category("Specialty Coffee", "expense", db_path=db_path)
    default_cats = {
        (c["name"], c["transaction_type"]): c["id"]
        for c in backend.get_categories(db_path=db_path)
    }
    salary_id = default_cats[("Salary", "income")]
    rent_id = default_cats[("Rent", "expense")]

    # 2. Record transactions across Jan -> Mar 2026
    add_transaction("Jan Salary", "50000.00", "income", salary_id, "2026-01-01", db_path=db_path)
    add_transaction("Jan Rent", "15000.00", "expense", rent_id, "2026-01-05", db_path=db_path)

    add_transaction("Mar Salary", "60000.00", "income", salary_id, "2026-03-01", db_path=db_path)
    add_transaction("Mar Bonus", "10000.00", "income", bonus_cat["id"], "2026-03-10", db_path=db_path)
    add_transaction("Mar Rent", "18000.00", "expense", rent_id, "2026-03-05", db_path=db_path)
    add_transaction("Mar Espresso", "2000.00", "expense", coffee_cat["id"], "2026-03-15", db_path=db_path)

    # 3. Set monthly budget for 2026-03: ₹20,000.00 (spent ₹20,000.00 -> 100%, alerts [80, 100])
    set_monthly_budget("2026-03", "20000.00", db_path=db_path)

    # 4. Cross-check dashboard, monthly report, category summary, date range, and trends
    dash = get_dashboard_summary(today=date(2026, 3, 15), db_path=db_path)
    report = backend.get_monthly_report("2026-03", db_path=db_path)
    cat_summary = backend.get_category_expense_summary("2026-03-01", "2026-03-31", db_path=db_path)
    range_summary = backend.get_date_range_summary("2026-01-01", "2026-03-31", db_path=db_path)
    trends = backend.get_spending_trends(months=3, end_month="2026-03", db_path=db_path)

    # Dashboard vs Monthly Report consistency for 2026-03
    assert dash["monthly_income_paise"] == report["income_paise"] == 7_000_000
    assert dash["monthly_expense_paise"] == report["expense_paise"] == 2_000_000
    assert dash["monthly_net_paise"] == report["net_paise"] == 5_000_000
    assert dash["remaining_budget_paise"] == 0
    assert report["budget_status"] == dash["budget_status"]
    assert report["budget_status"]["alerts"] == [80, 100]

    # Category summary matches monthly expense breakdown
    assert cat_summary["total_expense_paise"] == report["expense_paise"]
    assert cat_summary["categories"] == report["expense_breakdown"]
    assert [(c["category_name"], c["percentage"]) for c in cat_summary["categories"]] == [
        ("Rent", Decimal("90.00")),
        ("Specialty Coffee", Decimal("10.00")),
    ]

    # All-time Q1 range summary matches dashboard all-time totals
    assert range_summary["income_paise"] == dash["total_income_paise"] == 12_000_000
    assert range_summary["expense_paise"] == dash["total_expense_paise"] == 3_500_000
    assert range_summary["net_paise"] == dash["available_balance_paise"] == 8_500_000

    # Trends match Jan, Feb (zero-filled), Mar
    assert [(t["month"], t["income_paise"], t["expense_paise"]) for t in trends] == [
        ("2026-01", 5_000_000, 1_500_000),
        ("2026-02", 0, 0),
        ("2026-03", 7_000_000, 2_000_000),
    ]
