"""Dashboard aggregation and summary services for SpendWise."""

from __future__ import annotations

from datetime import date, datetime
from pathlib import Path
import sqlite3
from typing import Sequence, TypedDict

from backend._db_errors import translate_db_error
from backend.budget_service import BudgetStatus, calculate_budget_status
from backend.config import (
    DEFAULT_BUDGET_THRESHOLDS,
    DEFAULT_RECENT_LIMIT,
    MAX_YEAR,
    MIN_YEAR,
)
from backend.exceptions import ValidationError
from backend.money import format_inr
from backend.transaction_service import (
    Transaction,
    get_recent_transactions,
)
from backend.validators import (
    ThresholdValue,
    validate_budget_month,
    validate_pagination,
    validate_thresholds,
)
from repositories import transaction_repository


class MonthlySummary(TypedDict):
    """Per-month income, expense, net cashflow, and transaction counts."""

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


class DashboardSummary(TypedDict):
    """Comprehensive dashboard snapshot combining all-time, monthly, budget, and recent data."""

    month: str
    total_income_paise: int
    total_income_formatted: str
    total_expense_paise: int
    total_expense_formatted: str
    available_balance_paise: int
    available_balance_formatted: str
    monthly_income_paise: int
    monthly_income_formatted: str
    monthly_expense_paise: int
    monthly_expense_formatted: str
    monthly_net_paise: int
    monthly_net_formatted: str
    monthly_budget_paise: int | None
    monthly_budget_formatted: str | None
    remaining_budget_paise: int | None
    remaining_budget_formatted: str | None
    budget_status: BudgetStatus
    recent_transactions: list[Transaction]


def _resolve_target_month(month: str | None, today: date | None) -> str:
    if month is not None:
        return validate_budget_month(month)
    if today is not None:
        if isinstance(today, datetime) or not isinstance(today, date):
            raise ValidationError("Reference 'today' must be a date object.")
        if not (MIN_YEAR <= today.year <= MAX_YEAR):
            raise ValidationError(
                f"Reference year must be between {MIN_YEAR} and {MAX_YEAR}."
            )
        return today.strftime("%Y-%m")
    return date.today().strftime("%Y-%m")


def get_monthly_summary(
    month: str,
    *,
    db_path: str | Path | None = None,
) -> MonthlySummary:
    """Return income, expense, net balance, and counts for a single ``YYYY-MM`` month.

    Args:
        month: Target month in ``YYYY-MM`` format.
        db_path: Optional SQLite path override.

    Returns:
        ``MonthlySummary`` dict with integer paise and formatted INR strings.

    Raises:
        ValidationError: If ``month`` or ``db_path`` is invalid.
        DatabaseError: On unexpected SQLite failures.
    """
    valid_month = validate_budget_month(month)
    try:
        totals = transaction_repository.get_monthly_totals(
            valid_month, db_path=db_path
        )
    except (sqlite3.Error, ValueError) as exc:
        raise translate_db_error(
            exc,
            context="dashboard",
            duplicate_message="Dashboard query conflict.",
            integrity_message="Dashboard query violates integrity rules.",
        ) from exc

    income_paise = totals["income_paise"]
    expense_paise = totals["expense_paise"]
    net_paise = income_paise - expense_paise

    return {
        "month": valid_month,
        "income_paise": income_paise,
        "income_formatted": format_inr(income_paise),
        "expense_paise": expense_paise,
        "expense_formatted": format_inr(expense_paise),
        "net_paise": net_paise,
        "net_formatted": format_inr(net_paise),
        "income_count": totals["income_count"],
        "expense_count": totals["expense_count"],
        "transaction_count": totals["transaction_count"],
    }


def get_dashboard_summary(
    month: str | None = None,
    *,
    today: date | None = None,
    recent_limit: int = DEFAULT_RECENT_LIMIT,
    thresholds: Sequence[ThresholdValue] = DEFAULT_BUDGET_THRESHOLDS,
    db_path: str | Path | None = None,
) -> DashboardSummary:
    """Return all-time totals, target-month metrics, budget status, and recent transactions.

    Args:
        month: Optional target month (``YYYY-MM``). Overrides ``today`` when provided.
        today: Optional injectable ``date`` used to derive the current month when
            ``month`` is ``None`` (for deterministic tests).
        recent_limit: Positive count of recent transactions to include (defaults to ``10``).
        thresholds: Alert threshold percentages forwarded to ``calculate_budget_status``.
        db_path: Optional SQLite path override.

    Returns:
        ``DashboardSummary`` dict.

    Raises:
        ValidationError: If ``month``, ``today``, ``recent_limit``, ``thresholds``,
            or ``db_path`` is invalid.
        DatabaseError: On unexpected SQLite failures.
    """
    target_month = _resolve_target_month(month, today)
    if recent_limit is None:
        raise ValidationError("recent_limit must be a positive integer.")
    valid_recent_limit, _ = validate_pagination(recent_limit, 0)
    assert valid_recent_limit is not None
    valid_thresholds = validate_thresholds(thresholds)

    try:
        overall = transaction_repository.get_overall_totals(db_path=db_path)
    except (sqlite3.Error, ValueError) as exc:
        raise translate_db_error(
            exc,
            context="dashboard",
            duplicate_message="Dashboard query conflict.",
            integrity_message="Dashboard query violates integrity rules.",
        ) from exc

    monthly = get_monthly_summary(target_month, db_path=db_path)
    budget_status = calculate_budget_status(
        target_month, thresholds=valid_thresholds, db_path=db_path
    )
    recent = get_recent_transactions(limit=valid_recent_limit, db_path=db_path)

    total_income = overall["total_income_paise"]
    total_expense = overall["total_expense_paise"]
    available_balance = total_income - total_expense

    return {
        "month": target_month,
        "total_income_paise": total_income,
        "total_income_formatted": format_inr(total_income),
        "total_expense_paise": total_expense,
        "total_expense_formatted": format_inr(total_expense),
        "available_balance_paise": available_balance,
        "available_balance_formatted": format_inr(available_balance),
        "monthly_income_paise": monthly["income_paise"],
        "monthly_income_formatted": monthly["income_formatted"],
        "monthly_expense_paise": monthly["expense_paise"],
        "monthly_expense_formatted": monthly["expense_formatted"],
        "monthly_net_paise": monthly["net_paise"],
        "monthly_net_formatted": monthly["net_formatted"],
        "monthly_budget_paise": budget_status["budget_paise"],
        "monthly_budget_formatted": budget_status["budget_formatted"],
        "remaining_budget_paise": budget_status["remaining_paise"],
        "remaining_budget_formatted": budget_status["remaining_formatted"],
        "budget_status": budget_status,
        "recent_transactions": recent,
    }


__all__ = [
    "DashboardSummary",
    "MonthlySummary",
    "get_dashboard_summary",
    "get_monthly_summary",
    "get_recent_transactions",
]
