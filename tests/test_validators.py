"""Tests for backend.validators pure input validation functions."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

import pytest

from backend.exceptions import ValidationError
from backend.validators import (
    validate_budget_month,
    validate_date_range,
    validate_non_empty_text,
    validate_optional_notes,
    validate_pagination,
    validate_positive_id,
    validate_search_query,
    validate_sort_order,
    validate_thresholds,
    validate_transaction_date,
    validate_transaction_type,
)


def test_validate_non_empty_text_valid_and_sql_like() -> None:
    assert validate_non_empty_text("  Groceries  ", "Title", max_length=20) == "Groceries"
    assert validate_non_empty_text("a" * 20, "Title", max_length=20) == "a" * 20
    sqli = "'; DROP TABLE transactions; --"
    assert validate_non_empty_text(sqli, "Title", max_length=60) == sqli
    assert validate_non_empty_text("O'Reilly Books", "Title", max_length=60) == "O'Reilly Books"


@pytest.mark.parametrize("bad_text", ["", "   ", "\t\n", None, 123, ["hi"], "a" * 21])
def test_validate_non_empty_text_invalid(bad_text: object) -> None:
    with pytest.raises(ValidationError):
        validate_non_empty_text(bad_text, "Title", max_length=20)


def test_validate_optional_notes() -> None:
    assert validate_optional_notes(None) is None
    assert validate_optional_notes("") is None
    assert validate_optional_notes("   \n ") is None
    assert validate_optional_notes("  Paid via UPI  ") == "Paid via UPI"
    assert validate_optional_notes("x" * 10, max_length=10) == "x" * 10

    with pytest.raises(ValidationError):
        validate_optional_notes("x" * 11, max_length=10)
    with pytest.raises(ValidationError):
        validate_optional_notes(123)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("income", "income"),
        ("expense", "expense"),
        ("  INCOME ", "income"),
        ("Expense", "expense"),
    ],
)
def test_validate_transaction_type_valid(raw: str, expected: str) -> None:
    assert validate_transaction_type(raw) == expected


@pytest.mark.parametrize("bad_type", ["transfer", "credit", "", "  ", None, 1, True])
def test_validate_transaction_type_invalid(bad_type: object) -> None:
    with pytest.raises(ValidationError):
        validate_transaction_type(bad_type)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("2026-01-31", "2026-01-31"),
        (" 2026-12-31 ", "2026-12-31"),
        ("2024-02-29", "2024-02-29"),
        ("2000-02-29", "2000-02-29"),
        (date(2026, 2, 28), "2026-02-28"),
    ],
)
def test_validate_transaction_date_valid(raw: str | date, expected: str) -> None:
    assert validate_transaction_date(raw) == expected


@pytest.mark.parametrize(
    "bad_date",
    [
        "2023-02-29",  # non-leap year
        "2100-02-29",  # century non-leap year
        "2026-02-30",
        "2026-04-31",
        "2026-13-01",
        "2026-00-10",
        "2026-01-00",
        "2026/01/15",
        "15-01-2026",
        "2026-1-5",
        "1899-12-31",
        "",
        None,
        12345,
        datetime(2026, 3, 15, 10, 30),
        date(1899, 12, 31),
    ],
)
def test_validate_transaction_date_invalid(bad_date: object) -> None:
    with pytest.raises(ValidationError):
        validate_transaction_date(bad_date)


def test_validate_transaction_date_future_policy(fixed_today: date) -> None:
    future_str = "2026-03-16"
    assert (
        validate_transaction_date(future_str, today=fixed_today, allow_future=True)
        == future_str
    )
    assert (
        validate_transaction_date(
            fixed_today.isoformat(), today=fixed_today, allow_future=False
        )
        == "2026-03-15"
    )
    with pytest.raises(ValidationError, match="future"):
        validate_transaction_date(future_str, today=fixed_today, allow_future=False)

    with pytest.raises(ValidationError):
        validate_transaction_date(
            "2026-03-15",
            today=datetime(2026, 3, 15),  # type: ignore[arg-type]
            allow_future=False,
        )


@pytest.mark.parametrize("valid_month", ["2026-01", "2026-12", " 2024-02 ", "1900-01"])
def test_validate_budget_month_valid(valid_month: str) -> None:
    assert validate_budget_month(valid_month) == valid_month.strip()


@pytest.mark.parametrize(
    "bad_month",
    ["2026-00", "2026-13", "26-01", "2026-1", "2026-01-01", "1899-12", "", None, 202603],
)
def test_validate_budget_month_invalid(bad_month: object) -> None:
    with pytest.raises(ValidationError):
        validate_budget_month(bad_month)


def test_validate_date_range() -> None:
    assert validate_date_range(None, None) == (None, None)
    assert validate_date_range("2026-01-01", None) == ("2026-01-01", None)
    assert validate_date_range(None, "2026-01-31") == (None, "2026-01-31")
    assert validate_date_range("2026-01-15", "2026-01-15") == (
        "2026-01-15",
        "2026-01-15",
    )
    assert validate_date_range("2026-01-01", "2026-01-31") == (
        "2026-01-01",
        "2026-01-31",
    )
    with pytest.raises(ValidationError, match="start_date"):
        validate_date_range("2026-02-01", "2026-01-31")


def test_validate_positive_id() -> None:
    assert validate_positive_id(1, "category_id") == 1
    assert validate_positive_id(99999) == 99999
    for bad in (0, -1, True, False, "1", 1.5, None):
        with pytest.raises(ValidationError):
            validate_positive_id(bad, "category_id")


def test_validate_pagination() -> None:
    assert validate_pagination(None, 0) == (None, 0)
    assert validate_pagination(10, 5) == (10, 5)
    assert validate_pagination(1000, 0) == (1000, 0)

    for bad_limit, bad_offset in [
        (0, 0),
        (-5, 0),
        (True, 0),
        ("10", 0),
        (1001, 0),
        (10, -1),
        (10, False),
        (10, "0"),
    ]:
        with pytest.raises(ValidationError):
            validate_pagination(bad_limit, bad_offset)


def test_validate_thresholds() -> None:
    assert validate_thresholds((80, 100)) == (80, 100)
    assert validate_thresholds([100, 80, 80, 50]) == (50, 80, 100)
    assert validate_thresholds([Decimal("75.5"), 100]) == (Decimal("75.5"), 100)

    for bad in (
        (),
        [],
        "80",
        80,
        (True,),
        (0,),
        (-10,),
        (1001,),
        (80.0,),
        (Decimal("0"),),
        (Decimal("NaN"),),
        (Decimal("1000.01"),),
    ):
        with pytest.raises(ValidationError):
            validate_thresholds(bad)


def test_validate_search_query() -> None:
    assert validate_search_query(None) is None
    assert validate_search_query("") is None
    assert validate_search_query("   ") is None
    assert validate_search_query("  coffee  ") == "coffee"
    sqli = "' OR 1=1; --"
    assert validate_search_query(sqli) == sqli

    with pytest.raises(ValidationError):
        validate_search_query(123)
    with pytest.raises(ValidationError):
        validate_search_query("a" * 121)


def test_validate_sort_order() -> None:
    assert validate_sort_order("asc") == "ASC"
    assert validate_sort_order(" DESC ") == "DESC"
    for bad in ("UP", "", None, 1):
        with pytest.raises(ValidationError):
            validate_sort_order(bad)
