"""Tests for backend.money rupee/paise conversions and INR formatting."""

from __future__ import annotations

from decimal import Decimal

import pytest

from backend.exceptions import ValidationError
from backend.money import format_inr, paise_to_rupees, rupees_to_paise


@pytest.mark.parametrize(
    ("raw", "expected_paise"),
    [
        (1, 100),
        (500, 50000),
        ("0.01", 1),
        ("100", 10000),
        ("100.5", 10050),
        ("100.50", 10050),
        ("  1234.56  ", 123456),
        (".50", 50),
        ("100.", 10000),
        (Decimal("0.01"), 1),
        (Decimal("1234.56"), 123456),
        (Decimal("999999999.99"), 99_999_999_999),
        ("999999999.99", 99_999_999_999),
    ],
)
def test_rupees_to_paise_valid(raw: Decimal | int | str, expected_paise: int) -> None:
    assert rupees_to_paise(raw) == expected_paise


@pytest.mark.parametrize(
    ("raw", "expected_paise"),
    [
        ("0.005", 1),
        (Decimal("0.005"), 1),
        ("10.999", 1100),
        (Decimal("10.999"), 1100),
        ("10.125", 1013),
        ("10.135", 1014),
        ("10.004", 1000),
    ],
)
def test_rupees_to_paise_rounding_half_up(
    raw: Decimal | str, expected_paise: int
) -> None:
    assert rupees_to_paise(raw) == expected_paise


@pytest.mark.parametrize(
    "invalid",
    [
        None,
        True,
        False,
        10.5,
        0.01,
        [],
        {},
        0,
        "0",
        "0.00",
        "0.004",
        Decimal("0.004"),
        -1,
        "-1",
        "-0.01",
        Decimal("-5.00"),
        "",
        "   ",
        "abc",
        "₹100",
        "1,000",
        "1_000",
        "NaN",
        "sNaN",
        "Infinity",
        "-Infinity",
        "inf",
        Decimal("NaN"),
        Decimal("Infinity"),
        Decimal("-Infinity"),
        "1e1000000",
        "999999999.995",
        "1000000000.00",
        Decimal("1000000000.00"),
    ],
)
def test_rupees_to_paise_invalid(invalid: object) -> None:
    with pytest.raises(ValidationError):
        rupees_to_paise(invalid)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("paise", "expected_decimal"),
    [
        (0, Decimal("0.00")),
        (1, Decimal("0.01")),
        (100, Decimal("1.00")),
        (123456, Decimal("1234.56")),
        (-5050, Decimal("-50.50")),
    ],
)
def test_paise_to_rupees_valid(paise: int, expected_decimal: Decimal) -> None:
    result = paise_to_rupees(paise)
    assert isinstance(result, Decimal)
    assert result == expected_decimal


def test_round_trip_rupees_paise() -> None:
    for sample in ("0.01", "99.95", "123456.78", "999999999.99"):
        paise = rupees_to_paise(sample)
        assert str(paise_to_rupees(paise)) == sample


@pytest.mark.parametrize("bad_paise", [True, False, 10.5, "100", None])
def test_paise_to_rupees_invalid(bad_paise: object) -> None:
    with pytest.raises(ValidationError):
        paise_to_rupees(bad_paise)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("paise", "include_symbol", "expected"),
    [
        (0, True, "₹0.00"),
        (1, True, "₹0.01"),
        (50, True, "₹0.50"),
        (100, True, "₹1.00"),
        (99900, True, "₹999.00"),
        (100000, True, "₹1,000.00"),
        (1234567, True, "₹12,345.67"),
        (12345678, True, "₹1,23,456.78"),
        (1234567890, True, "₹1,23,45,678.90"),
        (99_999_999_999, True, "₹99,99,99,999.99"),
        (-1, True, "-₹0.01"),
        (-12345678, True, "-₹1,23,456.78"),
        (12345678, False, "1,23,456.78"),
        (-5000, False, "-50.00"),
    ],
)
def test_format_inr_valid(
    paise: int, include_symbol: bool, expected: str
) -> None:
    assert format_inr(paise, include_symbol=include_symbol) == expected


@pytest.mark.parametrize("bad_paise", [True, False, 12.34, "100", None])
def test_format_inr_invalid(bad_paise: object) -> None:
    with pytest.raises(ValidationError):
        format_inr(bad_paise)  # type: ignore[arg-type]
