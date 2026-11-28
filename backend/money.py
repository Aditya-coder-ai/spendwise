"""Money conversion and Indian Rupee formatting utilities.

All monetary values are stored internally as integer paise (1 INR = 100 paise)
and converted using ``decimal.Decimal`` with ``ROUND_HALF_UP`` to avoid
binary floating-point rounding drift.
"""

from __future__ import annotations

from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import TypeAlias

from backend.config import (
    CURRENCY_SYMBOL,
    MAX_AMOUNT_PAISE,
    MAX_AMOUNT_RUPEES,
    MIN_AMOUNT_PAISE,
    PAISE_PER_RUPEE,
)
from backend.exceptions import ValidationError

AmountInput: TypeAlias = Decimal | int | str

_TWO_PLACES = Decimal("0.01")


def rupees_to_paise(amount: AmountInput) -> int:
    """Convert a positive rupee amount into integer paise.

    Accepts ``Decimal``, ``int``, or numeric ``str`` inputs. Rejects ``bool``,
    ``float``, non-finite values (``NaN``, ``Infinity``), zero, negative
    amounts, and amounts exceeding ``MAX_AMOUNT_RUPEES`` (₹99,99,99,999.99).
    Inputs with more than two decimal places are rounded using
    ``ROUND_HALF_UP``; amounts that round to zero (e.g., ``0.004``) are
    rejected.

    Args:
        amount: Rupee amount as ``Decimal``, ``int``, or ``str``.

    Returns:
        Positive integer amount in paise.

    Raises:
        ValidationError: If the amount is missing, wrong type, non-finite,
            non-positive, unparseable, or exceeds the allowed maximum.
    """
    if amount is None:
        raise ValidationError("Amount is required.")
    if isinstance(amount, bool):
        raise ValidationError("Amount cannot be a boolean.")
    if isinstance(amount, float):
        raise ValidationError(
            "Amount must not be a float; provide a Decimal, integer, or numeric string."
        )

    if isinstance(amount, Decimal):
        dec = amount
    elif isinstance(amount, int):
        dec = Decimal(amount)
    elif isinstance(amount, str):
        raw = amount.strip()
        if not raw:
            raise ValidationError("Amount cannot be empty.")
        if "_" in raw:
            raise ValidationError("Amount contains invalid underscore characters.")
        try:
            dec = Decimal(raw)
        except (InvalidOperation, ArithmeticError, ValueError) as exc:
            raise ValidationError(
                f"Invalid amount '{amount}'. Enter a valid positive number."
            ) from exc
    else:
        raise ValidationError(
            "Amount must be a Decimal, integer, or numeric string."
        )

    if not dec.is_finite():
        raise ValidationError("Amount must be a finite number.")
    if dec <= 0:
        raise ValidationError("Amount must be greater than zero.")

    try:
        rounded = dec.quantize(_TWO_PLACES, rounding=ROUND_HALF_UP)
    except (InvalidOperation, ArithmeticError) as exc:
        raise ValidationError("Amount precision is out of supported range.") from exc

    if rounded <= 0:
        raise ValidationError("Amount must be at least ₹0.01.")
    if rounded > MAX_AMOUNT_RUPEES:
        raise ValidationError(
            f"Amount cannot exceed {format_inr(MAX_AMOUNT_PAISE)}."
        )

    paise = int((rounded * PAISE_PER_RUPEE).to_integral_value())
    if not (MIN_AMOUNT_PAISE <= paise <= MAX_AMOUNT_PAISE):
        raise ValidationError("Amount is outside the allowed range.")
    return paise


def paise_to_rupees(paise: int) -> Decimal:
    """Convert integer paise to a two-decimal-place ``Decimal`` rupee value.

    Accepts positive, zero, or negative integer paise (for example, negative
    balances or overspent budget remainders).

    Args:
        paise: Monetary value in integer paise.

    Returns:
        ``Decimal`` quantized to two decimal places (e.g., ``Decimal('123.45')``).

    Raises:
        ValidationError: If ``paise`` is not an ``int`` (or is a ``bool``).
    """
    if isinstance(paise, bool) or not isinstance(paise, int):
        raise ValidationError("Paise amount must be an integer.")
    return (Decimal(paise) / Decimal(PAISE_PER_RUPEE)).quantize(_TWO_PLACES)


def format_inr(paise: int, *, include_symbol: bool = True) -> str:
    """Format integer paise as an Indian Rupee string with Indian digit grouping.

    Examples:
        - ``12345678`` -> ``'₹1,23,456.78'``
        - ``-5000`` -> ``'-₹50.00'``
        - ``0`` -> ``'₹0.00'``

    Args:
        paise: Monetary value in integer paise (may be negative or zero).
        include_symbol: Whether to prefix with ``₹`` (default ``True``).

    Returns:
        Formatted currency string.

    Raises:
        ValidationError: If ``paise`` is not an ``int`` (or is a ``bool``).
    """
    if isinstance(paise, bool) or not isinstance(paise, int):
        raise ValidationError("Paise amount must be an integer.")

    sign = "-" if paise < 0 else ""
    abs_paise = abs(paise)
    rupees_part, paise_part = divmod(abs_paise, PAISE_PER_RUPEE)

    digits = str(rupees_part)
    if len(digits) > 3:
        last_three = digits[-3:]
        rest = digits[:-3]
        groups: list[str] = []
        while len(rest) > 2:
            groups.append(rest[-2:])
            rest = rest[:-2]
        if rest:
            groups.append(rest)
        grouped = f"{','.join(reversed(groups))},{last_three}"
    else:
        grouped = digits

    symbol = CURRENCY_SYMBOL if include_symbol else ""
    return f"{sign}{symbol}{grouped}.{paise_part:02d}"
