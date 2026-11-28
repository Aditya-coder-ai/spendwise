"""Financial reporting and Pandas DataFrame helpers for SpendWise.

All monetary calculations use integer paise and ``decimal.Decimal`` with
``ROUND_HALF_UP`` (no floating-point financial arithmetic). Pandas is imported
and used exclusively in this module for optional DataFrame formatting.
"""

from __future__ import annotations

import calendar
from datetime import date, datetime
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
import sqlite3
from typing import Any, TypedDict

import pandas as pd

from backend._db_errors import translate_db_error
from backend.budget_service import BudgetStatus, calculate_budget_status
from backend.config import DEFAULT_TREND_MONTHS, MAX_YEAR, MIN_YEAR
from backend.dashboard_service import get_monthly_summary
from backend.exceptions import ValidationError
from backend.money import format_inr, paise_to_rupees
from backend.validators import (
    TransactionType,
    validate_budget_month,
    validate_date_range,
    validate_transaction_type,
)
from repositories import transaction_repository

_TWO_PLACES = Decimal("0.01")
_HUNDRED = Decimal("100")
_ZERO_PCT = Decimal("0.00")
_MAX_TREND_MONTHS = 120

_TRENDS_DF_COLUMNS: tuple[str, ...] = (
    "month",
    "income_paise",
    "expense_paise",
    "net_paise",
    "income_rupees",
    "expense_rupees",
    "net_rupees",
    "income_formatted",
    "expense_formatted",
    "net_formatted",
    "income_count",
    "expense_count",
    "transaction_count",
)

_CATEGORY_DF_COLUMNS: tuple[str, ...] = (
    "category_id",
    "category_name",
    "amount_paise",
    "amount_rupees",
    "amount_formatted",
    "percentage",
    "percentage_formatted",
    "transaction_count",
)


class CategoryBreakdownItem(TypedDict):
    """Per-category spending or income breakdown item."""

    category_id: int
    category_name: str
    transaction_type: TransactionType
    amount_paise: int
    amount_formatted: str
    percentage: Decimal
    percentage_formatted: str
    transaction_count: int


class CategoryExpenseSummary(TypedDict):
    """Category-wise expense breakdown across an inclusive date range."""

    start_date: str
    end_date: str
    total_expense_paise: int
    total_expense_formatted: str
    categories: list[CategoryBreakdownItem]


class MonthlyReport(TypedDict):
    """Comprehensive monthly financial report with income, expenses, budget, and breakdowns."""

    month: str
    start_date: str
    end_date: str
    income_paise: int
    income_formatted: str
    expense_paise: int
    expense_formatted: str
    net_paise: int
    net_formatted: str
    savings_rate_pct: Decimal | None
    savings_rate_formatted: str | None
    income_count: int
    expense_count: int
    transaction_count: int
    budget_status: BudgetStatus
    expense_breakdown: list[CategoryBreakdownItem]
    income_breakdown: list[CategoryBreakdownItem]


class MonthlyTrendPoint(TypedDict):
    """Single month entry in a chronological multi-month trend series."""

    month: str
    income_paise: int
    income_formatted: str
    expense_paise: int
    expense_formatted: str
    net_paise: int
    net_formatted: str
    income_count: int
    expense_count: int
    transaction_count: int


class DateRangeSummary(TypedDict):
    """Custom inclusive date-range financial summary with category breakdowns."""

    start_date: str
    end_date: str
    income_paise: int
    income_formatted: str
    expense_paise: int
    expense_formatted: str
    net_paise: int
    net_formatted: str
    income_count: int
    expense_count: int
    transaction_count: int
    expense_breakdown: list[CategoryBreakdownItem]
    income_breakdown: list[CategoryBreakdownItem]


def _month_inclusive_bounds(month: str) -> tuple[str, str]:
    year_str, mon_str = month.split("-")
    year, mon = int(year_str), int(mon_str)
    last_day = calendar.monthrange(year, mon)[1]
    return f"{month}-01", f"{year:04d}-{mon:02d}-{last_day:02d}"


def _compute_percentage(part_paise: int, total_paise: int) -> Decimal:
    if total_paise <= 0:
        return _ZERO_PCT
    return ((Decimal(part_paise) * _HUNDRED) / Decimal(total_paise)).quantize(
        _TWO_PLACES, rounding=ROUND_HALF_UP
    )


def _build_category_breakdown(
    rows: list[dict[str, Any]],
    total_paise: int,
) -> list[CategoryBreakdownItem]:
    if total_paise <= 0 or not rows:
        return []
    items: list[CategoryBreakdownItem] = []
    for row in rows:
        amount_paise = int(row["total_paise"])
        pct = _compute_percentage(amount_paise, total_paise)
        items.append(
            {
                "category_id": int(row["category_id"]),
                "category_name": str(row["category_name"]),
                "transaction_type": validate_transaction_type(row["transaction_type"]),
                "amount_paise": amount_paise,
                "amount_formatted": format_inr(amount_paise),
                "percentage": pct,
                "percentage_formatted": f"{pct}%",
                "transaction_count": int(row["transaction_count"]),
            }
        )
    return items


def _resolve_end_month(end_month: str | None, today: date | None) -> str:
    if end_month is not None:
        return validate_budget_month(end_month)
    if today is not None:
        if isinstance(today, datetime) or not isinstance(today, date):
            raise ValidationError("Reference 'today' must be a date object.")
        if not (MIN_YEAR <= today.year <= MAX_YEAR):
            raise ValidationError(
                f"Reference year must be between {MIN_YEAR} and {MAX_YEAR}."
            )
        return today.strftime("%Y-%m")
    return date.today().strftime("%Y-%m")


def _month_sequence(end_month: str, count: int) -> list[str]:
    year_str, mon_str = end_month.split("-")
    end_index = int(year_str) * 12 + (int(mon_str) - 1)
    start_index = end_index - (count - 1)
    if start_index < MIN_YEAR * 12:
        raise ValidationError(
            f"Requested trend span extends before {MIN_YEAR}-01."
        )
    return [
        f"{idx // 12:04d}-{(idx % 12) + 1:02d}"
        for idx in range(start_index, end_index + 1)
    ]


def _translate_report_error(exc: Exception) -> Exception:
    return translate_db_error(
        exc,
        context="reports",
        duplicate_message="Report query conflict.",
        integrity_message="Report query violates integrity rules.",
    )


def get_monthly_report(
    month: str,
    *,
    db_path: str | Path | None = None,
) -> MonthlyReport:
    """Return a monthly income vs. expense report, budget status, and category breakdowns.

    Reuses ``get_monthly_summary`` and ``calculate_budget_status`` and computes
    exact calendar bounds (including leap-year February) for breakdowns.

    Args:
        month: Target month in ``YYYY-MM`` format.
        db_path: Optional SQLite path override.

    Returns:
        ``MonthlyReport`` dict.

    Raises:
        ValidationError: If ``month`` or ``db_path`` is invalid.
        DatabaseError: On unexpected SQLite failures.
    """
    valid_month = validate_budget_month(month)
    start_date, end_date = _month_inclusive_bounds(valid_month)

    summary = get_monthly_summary(valid_month, db_path=db_path)
    budget_status = calculate_budget_status(valid_month, db_path=db_path)

    try:
        expense_rows = transaction_repository.get_category_totals_in_range(
            start_date, end_date, transaction_type="expense", db_path=db_path
        )
        income_rows = transaction_repository.get_category_totals_in_range(
            start_date, end_date, transaction_type="income", db_path=db_path
        )
    except (sqlite3.Error, ValueError) as exc:
        raise _translate_report_error(exc) from exc

    income_paise = summary["income_paise"]
    expense_paise = summary["expense_paise"]
    net_paise = summary["net_paise"]

    if income_paise > 0:
        savings_rate_pct: Decimal | None = (
            (Decimal(net_paise) * _HUNDRED) / Decimal(income_paise)
        ).quantize(_TWO_PLACES, rounding=ROUND_HALF_UP)
        savings_rate_formatted: str | None = f"{savings_rate_pct}%"
    else:
        savings_rate_pct = None
        savings_rate_formatted = None

    return {
        "month": valid_month,
        "start_date": start_date,
        "end_date": end_date,
        "income_paise": income_paise,
        "income_formatted": summary["income_formatted"],
        "expense_paise": expense_paise,
        "expense_formatted": summary["expense_formatted"],
        "net_paise": net_paise,
        "net_formatted": summary["net_formatted"],
        "savings_rate_pct": savings_rate_pct,
        "savings_rate_formatted": savings_rate_formatted,
        "income_count": summary["income_count"],
        "expense_count": summary["expense_count"],
        "transaction_count": summary["transaction_count"],
        "budget_status": budget_status,
        "expense_breakdown": _build_category_breakdown(expense_rows, expense_paise),
        "income_breakdown": _build_category_breakdown(income_rows, income_paise),
    }


def get_category_expense_summary(
    start_date: str | date,
    end_date: str | date,
    *,
    db_path: str | Path | None = None,
) -> CategoryExpenseSummary:
    """Return expense amounts and percentage shares per category over an inclusive date range.

    Args:
        start_date: Inclusive start date (``YYYY-MM-DD`` or ``date``).
        end_date: Inclusive end date (``YYYY-MM-DD`` or ``date``).
        db_path: Optional SQLite path override.

    Returns:
        ``CategoryExpenseSummary`` dict with ``Decimal`` percentages (``ROUND_HALF_UP``).

    Raises:
        ValidationError: If dates are missing, invalid, or ``start_date > end_date``.
        DatabaseError: On unexpected SQLite failures.
    """
    if start_date is None or end_date is None:
        raise ValidationError("Both start_date and end_date are required.")
    norm_start, norm_end = validate_date_range(
        start_date, end_date, allow_future=True
    )
    assert norm_start is not None and norm_end is not None

    try:
        rows = transaction_repository.get_category_totals_in_range(
            norm_start, norm_end, transaction_type="expense", db_path=db_path
        )
    except (sqlite3.Error, ValueError) as exc:
        raise _translate_report_error(exc) from exc

    total_expense_paise = sum(int(row["total_paise"]) for row in rows)
    return {
        "start_date": norm_start,
        "end_date": norm_end,
        "total_expense_paise": total_expense_paise,
        "total_expense_formatted": format_inr(total_expense_paise),
        "categories": _build_category_breakdown(rows, total_expense_paise),
    }


def get_spending_trends(
    months: int = DEFAULT_TREND_MONTHS,
    *,
    end_month: str | None = None,
    today: date | None = None,
    db_path: str | Path | None = None,
) -> list[MonthlyTrendPoint]:
    """Return chronological monthly income, expense, and net totals over the last ``months`` months.

    Missing months are zero-filled so frontend charts have no timeline gaps.

    Args:
        months: Positive number of months to include (``1..120``, defaults to ``6``).
        end_month: Optional inclusive ending month (``YYYY-MM``). Overrides ``today``.
        today: Optional injectable ``date`` to derive ``end_month`` deterministically.
        db_path: Optional SQLite path override.

    Returns:
        List of ``MonthlyTrendPoint`` dicts ordered oldest-to-newest.

    Raises:
        ValidationError: If ``months``, ``end_month``, ``today``, or ``db_path`` is invalid.
        DatabaseError: On unexpected SQLite failures.
    """
    if isinstance(months, bool) or not isinstance(months, int) or months <= 0:
        raise ValidationError("months must be a positive integer.")
    if months > _MAX_TREND_MONTHS:
        raise ValidationError(f"months cannot exceed {_MAX_TREND_MONTHS}.")

    resolved_end = _resolve_end_month(end_month, today)
    month_list = _month_sequence(resolved_end, months)
    start_month = month_list[0]

    try:
        rows = transaction_repository.get_monthly_series_totals(
            start_month, resolved_end, db_path=db_path
        )
    except (sqlite3.Error, ValueError) as exc:
        raise _translate_report_error(exc) from exc

    by_month: dict[str, dict[str, Any]] = {
        str(row["month"]): row for row in rows
    }

    series: list[MonthlyTrendPoint] = []
    for month_key in month_list:
        row = by_month.get(month_key)
        income_paise = int(row["income_paise"]) if row is not None else 0
        expense_paise = int(row["expense_paise"]) if row is not None else 0
        net_paise = income_paise - expense_paise
        series.append(
            {
                "month": month_key,
                "income_paise": income_paise,
                "income_formatted": format_inr(income_paise),
                "expense_paise": expense_paise,
                "expense_formatted": format_inr(expense_paise),
                "net_paise": net_paise,
                "net_formatted": format_inr(net_paise),
                "income_count": int(row["income_count"]) if row is not None else 0,
                "expense_count": int(row["expense_count"]) if row is not None else 0,
                "transaction_count": (
                    int(row["transaction_count"]) if row is not None else 0
                ),
            }
        )
    return series


def get_date_range_summary(
    start_date: str | date,
    end_date: str | date,
    *,
    db_path: str | Path | None = None,
) -> DateRangeSummary:
    """Return income, expense, net cashflow, and category breakdowns for an inclusive date range.

    Args:
        start_date: Inclusive start date (``YYYY-MM-DD`` or ``date``).
        end_date: Inclusive end date (``YYYY-MM-DD`` or ``date``).
        db_path: Optional SQLite path override.

    Returns:
        ``DateRangeSummary`` dict.

    Raises:
        ValidationError: If dates are missing, invalid, or ``start_date > end_date``.
        DatabaseError: On unexpected SQLite failures.
    """
    if start_date is None or end_date is None:
        raise ValidationError("Both start_date and end_date are required.")
    norm_start, norm_end = validate_date_range(
        start_date, end_date, allow_future=True
    )
    assert norm_start is not None and norm_end is not None

    try:
        totals = transaction_repository.get_date_range_totals(
            norm_start, norm_end, db_path=db_path
        )
        expense_rows = transaction_repository.get_category_totals_in_range(
            norm_start, norm_end, transaction_type="expense", db_path=db_path
        )
        income_rows = transaction_repository.get_category_totals_in_range(
            norm_start, norm_end, transaction_type="income", db_path=db_path
        )
    except (sqlite3.Error, ValueError) as exc:
        raise _translate_report_error(exc) from exc

    income_paise = totals["income_paise"]
    expense_paise = totals["expense_paise"]
    net_paise = income_paise - expense_paise

    return {
        "start_date": norm_start,
        "end_date": norm_end,
        "income_paise": income_paise,
        "income_formatted": format_inr(income_paise),
        "expense_paise": expense_paise,
        "expense_formatted": format_inr(expense_paise),
        "net_paise": net_paise,
        "net_formatted": format_inr(net_paise),
        "income_count": totals["income_count"],
        "expense_count": totals["expense_count"],
        "transaction_count": totals["transaction_count"],
        "expense_breakdown": _build_category_breakdown(expense_rows, expense_paise),
        "income_breakdown": _build_category_breakdown(income_rows, income_paise),
    }


def get_spending_trends_dataframe(
    months: int = DEFAULT_TREND_MONTHS,
    *,
    end_month: str | None = None,
    today: date | None = None,
    db_path: str | Path | None = None,
) -> pd.DataFrame:
    """Return monthly spending trends formatted as a ``pandas.DataFrame``.

    Columns:
        ``month``, ``income_paise``, ``expense_paise``, ``net_paise``,
        ``income_rupees`` (``Decimal``), ``expense_rupees`` (``Decimal``),
        ``net_rupees`` (``Decimal``), ``income_formatted``, ``expense_formatted``,
        ``net_formatted``, ``income_count``, ``expense_count``, ``transaction_count``.
    """
    points = get_spending_trends(
        months=months,
        end_month=end_month,
        today=today,
        db_path=db_path,
    )
    records = [
        {
            "month": p["month"],
            "income_paise": p["income_paise"],
            "expense_paise": p["expense_paise"],
            "net_paise": p["net_paise"],
            "income_rupees": paise_to_rupees(p["income_paise"]),
            "expense_rupees": paise_to_rupees(p["expense_paise"]),
            "net_rupees": paise_to_rupees(p["net_paise"]),
            "income_formatted": p["income_formatted"],
            "expense_formatted": p["expense_formatted"],
            "net_formatted": p["net_formatted"],
            "income_count": p["income_count"],
            "expense_count": p["expense_count"],
            "transaction_count": p["transaction_count"],
        }
        for p in points
    ]
    return pd.DataFrame(records, columns=list(_TRENDS_DF_COLUMNS))


def get_category_expense_dataframe(
    start_date: str | date,
    end_date: str | date,
    *,
    db_path: str | Path | None = None,
) -> pd.DataFrame:
    """Return category-wise expense breakdown formatted as a ``pandas.DataFrame``.

    Columns:
        ``category_id``, ``category_name``, ``amount_paise``, ``amount_rupees``
        (``Decimal``), ``amount_formatted``, ``percentage`` (``Decimal``),
        ``percentage_formatted``, ``transaction_count``.
        Returns an empty DataFrame with these columns when no expenses exist.
    """
    summary = get_category_expense_summary(
        start_date, end_date, db_path=db_path
    )
    records = [
        {
            "category_id": item["category_id"],
            "category_name": item["category_name"],
            "amount_paise": item["amount_paise"],
            "amount_rupees": paise_to_rupees(item["amount_paise"]),
            "amount_formatted": item["amount_formatted"],
            "percentage": item["percentage"],
            "percentage_formatted": item["percentage_formatted"],
            "transaction_count": item["transaction_count"],
        }
        for item in summary["categories"]
    ]
    return pd.DataFrame(records, columns=list(_CATEGORY_DF_COLUMNS))
