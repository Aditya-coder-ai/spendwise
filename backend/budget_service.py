"""Monthly budget management and utilization calculations for SpendWise.

Budgets represent an overall monthly spending limit (not per-category limits).
"""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
import sqlite3
from typing import Any, Sequence, TypedDict

from backend._db_errors import translate_db_error
from backend.config import DEFAULT_BUDGET_THRESHOLDS
from backend.money import AmountInput, format_inr, rupees_to_paise
from backend.validators import (
    ThresholdValue,
    validate_budget_month,
    validate_thresholds,
)
from repositories import budget_repository

_TWO_PLACES = Decimal("0.01")


class Budget(TypedDict):
    """Normalized monthly budget dictionary."""

    id: int
    month: str
    budget_limit_paise: int
    budget_limit_formatted: str
    created_at: str
    updated_at: str


class BudgetStatus(TypedDict):
    """Calculated monthly budget utilization and threshold alert status."""

    month: str
    has_budget: bool
    budget_paise: int | None
    budget_formatted: str | None
    spent_paise: int
    spent_formatted: str
    remaining_paise: int | None
    remaining_formatted: str | None
    utilization_pct: float | None
    alerts: list[ThresholdValue]
    is_overspent: bool


def _to_budget(row: dict[str, Any]) -> Budget:
    limit_paise = int(row["budget_limit_paise"])
    return {
        "id": int(row["id"]),
        "month": str(row["month"]),
        "budget_limit_paise": limit_paise,
        "budget_limit_formatted": format_inr(limit_paise),
        "created_at": str(row["created_at"]),
        "updated_at": str(row["updated_at"]),
    }


def set_monthly_budget(
    month: str,
    amount: AmountInput,
    *,
    db_path: str | Path | None = None,
) -> Budget:
    """Create or update the overall monthly spending budget for ``month``.

    Args:
        month: Target month in ``YYYY-MM`` format.
        amount: Positive rupee spending limit (``Decimal``, ``int``, or ``str``).
        db_path: Optional SQLite path override.

    Returns:
        Created or updated ``Budget`` dict.

    Raises:
        ValidationError: On invalid month, amount, or DB path.
        DatabaseError: On unexpected SQLite failures.
    """
    valid_month = validate_budget_month(month)
    limit_paise = rupees_to_paise(amount)
    now = datetime.now(timezone.utc).isoformat()

    try:
        row = budget_repository.upsert_budget(
            month=valid_month,
            budget_limit_paise=limit_paise,
            created_at=now,
            updated_at=now,
            db_path=db_path,
        )
    except (sqlite3.Error, ValueError) as exc:
        raise translate_db_error(
            exc,
            context="budgets",
            duplicate_message=f"A budget for '{valid_month}' already exists.",
            integrity_message="Budget violates database integrity rules.",
        ) from exc

    return _to_budget(row)


def get_monthly_budget(
    month: str,
    *,
    db_path: str | Path | None = None,
) -> Budget | None:
    """Return the monthly budget for ``month`` (``YYYY-MM``), or ``None`` if unset.

    Args:
        month: Month string in ``YYYY-MM`` format.
        db_path: Optional SQLite path override.

    Returns:
        ``Budget`` dict if configured, otherwise ``None``.

    Raises:
        ValidationError: If ``month`` or ``db_path`` is invalid.
        DatabaseError: On unexpected SQLite failures.
    """
    valid_month = validate_budget_month(month)
    try:
        row = budget_repository.get_budget_by_month(valid_month, db_path=db_path)
    except (sqlite3.Error, ValueError) as exc:
        raise translate_db_error(
            exc,
            context="budgets",
            duplicate_message="Budget uniqueness conflict.",
            integrity_message="Budget query violates integrity rules.",
        ) from exc
    return _to_budget(row) if row is not None else None


def calculate_budget_status(
    month: str,
    thresholds: Sequence[ThresholdValue] = DEFAULT_BUDGET_THRESHOLDS,
    *,
    db_path: str | Path | None = None,
) -> BudgetStatus:
    """Calculate spending, remaining balance, utilization %, and crossed alert thresholds.

    Threshold comparisons use exact integer/Decimal cross-multiplication
    (``spent * 100 >= threshold * budget``) before rounding ``utilization_pct``
    for display. When no budget is configured for ``month``, returns
    ``has_budget=False`` without raising.

    Args:
        month: Target month in ``YYYY-MM`` format.
        thresholds: Non-empty sequence of positive threshold percentages
            (defaults to ``(80, 100)``).
        db_path: Optional SQLite path override.

    Returns:
        ``BudgetStatus`` dict.

    Raises:
        ValidationError: If ``month``, ``thresholds``, or ``db_path`` is invalid.
        DatabaseError: On unexpected SQLite failures.
    """
    valid_month = validate_budget_month(month)
    valid_thresholds = validate_thresholds(thresholds)

    try:
        budget_row = budget_repository.get_budget_by_month(
            valid_month, db_path=db_path
        )
        spent_paise = budget_repository.get_monthly_expense_total(
            valid_month, db_path=db_path
        )
    except (sqlite3.Error, ValueError) as exc:
        raise translate_db_error(
            exc,
            context="budgets",
            duplicate_message="Budget uniqueness conflict.",
            integrity_message="Budget calculation violates integrity rules.",
        ) from exc

    spent_formatted = format_inr(spent_paise)

    if budget_row is None:
        return {
            "month": valid_month,
            "has_budget": False,
            "budget_paise": None,
            "budget_formatted": None,
            "spent_paise": spent_paise,
            "spent_formatted": spent_formatted,
            "remaining_paise": None,
            "remaining_formatted": None,
            "utilization_pct": None,
            "alerts": [],
            "is_overspent": False,
        }

    limit_paise = int(budget_row["budget_limit_paise"])
    remaining_paise = limit_paise - spent_paise
    utilization_dec = (
        (Decimal(spent_paise) * Decimal(100)) / Decimal(limit_paise)
    ).quantize(_TWO_PLACES, rounding=ROUND_HALF_UP)

    alerts = [
        threshold
        for threshold in valid_thresholds
        if Decimal(spent_paise) * Decimal(100)
        >= Decimal(threshold) * Decimal(limit_paise)
    ]

    return {
        "month": valid_month,
        "has_budget": True,
        "budget_paise": limit_paise,
        "budget_formatted": format_inr(limit_paise),
        "spent_paise": spent_paise,
        "spent_formatted": spent_formatted,
        "remaining_paise": remaining_paise,
        "remaining_formatted": format_inr(remaining_paise),
        "utilization_pct": float(utilization_dec),
        "alerts": alerts,
        "is_overspent": spent_paise > limit_paise,
    }
