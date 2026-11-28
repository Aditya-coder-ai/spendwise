"""Pure input validation helpers for SpendWise backend services."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
import re
from typing import Literal, TypeAlias

from backend.config import (
    ALLOW_FUTURE_TRANSACTIONS,
    MAX_BUDGET_THRESHOLD,
    MAX_PAGINATION_LIMIT,
    MAX_SEARCH_LENGTH,
    MAX_YEAR,
    MIN_YEAR,
    MAX_NOTES_LENGTH,
)
from backend.exceptions import ValidationError

TransactionType: TypeAlias = Literal["income", "expense"]
SortOrder: TypeAlias = Literal["ASC", "DESC"]
ThresholdValue: TypeAlias = int | Decimal

_ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_BUDGET_MONTH_RE = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")


def validate_non_empty_text(
    value: object,
    field_name: str,
    *,
    max_length: int,
) -> str:
    """Validate and trim a required text field.

    Args:
        value: Input value expected to be a non-empty string.
        field_name: Human-readable field label for error messages.
        max_length: Maximum allowed length after trimming whitespace.

    Returns:
        Trimmed non-empty string.

    Raises:
        ValidationError: If the value is not a string, blank, or too long.
    """
    if not isinstance(value, str):
        raise ValidationError(f"{field_name} must be a text string.")
    cleaned = value.strip()
    if not cleaned:
        raise ValidationError(f"{field_name} cannot be empty.")
    if len(cleaned) > max_length:
        raise ValidationError(
            f"{field_name} cannot exceed {max_length} characters."
        )
    return cleaned


def validate_optional_notes(
    value: object,
    *,
    max_length: int = MAX_NOTES_LENGTH,
) -> str | None:
    """Validate and normalize optional transaction notes.

    Blank or whitespace-only strings are normalized to ``None``.

    Args:
        value: Optional note string or ``None``.
        max_length: Maximum allowed character length after trimming.

    Returns:
        Trimmed note string, or ``None`` if empty/omitted.

    Raises:
        ValidationError: If non-None input is not a string or exceeds ``max_length``.
    """
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValidationError("Notes must be a text string or None.")
    cleaned = value.strip()
    if not cleaned:
        return None
    if len(cleaned) > max_length:
        raise ValidationError(f"Notes cannot exceed {max_length} characters.")
    return cleaned


def validate_transaction_type(value: object) -> TransactionType:
    """Validate a transaction type string as ``'income'`` or ``'expense'``.

    Trims whitespace and normalizes case before checking against allowed types.

    Args:
        value: Input transaction type.

    Returns:
        Normalized ``'income'`` or ``'expense'`` literal.

    Raises:
        ValidationError: If ``value`` is not a valid transaction type.
    """
    if not isinstance(value, str):
        raise ValidationError("Transaction type must be 'income' or 'expense'.")
    normalized = value.strip().lower()
    if normalized == "income":
        return "income"
    if normalized == "expense":
        return "expense"
    raise ValidationError(
        "Transaction type must be 'income' or 'expense'."
    )


def validate_transaction_date(
    value: object,
    *,
    today: date | None = None,
    allow_future: bool = ALLOW_FUTURE_TRANSACTIONS,
) -> str:
    """Validate a transaction date as a real calendar date in ``YYYY-MM-DD`` format.

    Args:
        value: Date string (``YYYY-MM-DD``) or ``datetime.date`` instance.
            ``datetime.datetime`` instances are rejected to avoid implicit time truncation.
        today: Reference date used when ``allow_future`` is ``False``. Defaults to
            ``date.today()`` when omitted.
        allow_future: Whether dates strictly after ``today`` are permitted.

    Returns:
        Normalized ISO date string in ``YYYY-MM-DD`` format.

    Raises:
        ValidationError: If the date format, calendar validity (including leap years),
            year bounds, or future-date policy fails.
    """
    if isinstance(value, datetime):
        raise ValidationError(
            "Transaction date must be a YYYY-MM-DD string or date object, not datetime."
        )

    if isinstance(value, date):
        parsed = value
    elif isinstance(value, str):
        raw = value.strip()
        if not _ISO_DATE_RE.fullmatch(raw):
            raise ValidationError(
                "Transaction date must be in YYYY-MM-DD format."
            )
        try:
            parsed = date.fromisoformat(raw)
        except ValueError as exc:
            raise ValidationError(
                f"'{raw}' is not a valid calendar date."
            ) from exc
    else:
        raise ValidationError(
            "Transaction date must be a YYYY-MM-DD string or date object."
        )

    if not (MIN_YEAR <= parsed.year <= MAX_YEAR):
        raise ValidationError(
            f"Transaction year must be between {MIN_YEAR} and {MAX_YEAR}."
        )

    if not allow_future:
        if today is not None and (
            isinstance(today, datetime) or not isinstance(today, date)
        ):
            raise ValidationError("Reference 'today' must be a date object.")
        ref_today = today if today is not None else date.today()
        if parsed > ref_today:
            raise ValidationError(
                f"Transaction date cannot be in the future (after {ref_today.isoformat()})."
            )

    return parsed.isoformat()


def validate_budget_month(value: object) -> str:
    """Validate a budget month string in strict ``YYYY-MM`` format.

    Args:
        value: Month string expected to match ``YYYY-MM``.

    Returns:
        Normalized ``YYYY-MM`` string.

    Raises:
        ValidationError: If not a string, malformed, or year outside supported range.
    """
    if not isinstance(value, str):
        raise ValidationError("Budget month must be a string in YYYY-MM format.")
    raw = value.strip()
    if not _BUDGET_MONTH_RE.fullmatch(raw):
        raise ValidationError("Budget month must be in YYYY-MM format.")
    year = int(raw[:4])
    if not (MIN_YEAR <= year <= MAX_YEAR):
        raise ValidationError(
            f"Budget year must be between {MIN_YEAR} and {MAX_YEAR}."
        )
    return raw


def validate_date_range(
    start_date: object = None,
    end_date: object = None,
    *,
    today: date | None = None,
    allow_future: bool = True,
) -> tuple[str | None, str | None]:
    """Validate optional inclusive ``start_date`` and ``end_date`` filters.

    Args:
        start_date: Optional start date (``YYYY-MM-DD`` or ``date``).
        end_date: Optional end date (``YYYY-MM-DD`` or ``date``).
        today: Optional reference date if ``allow_future`` is ``False``.
        allow_future: Whether future dates are permitted in range filters.

    Returns:
        Tuple ``(normalized_start, normalized_end)``.

    Raises:
        ValidationError: If either date is invalid or ``start_date > end_date``.
    """
    norm_start = (
        validate_transaction_date(
            start_date, today=today, allow_future=allow_future
        )
        if start_date is not None
        else None
    )
    norm_end = (
        validate_transaction_date(
            end_date, today=today, allow_future=allow_future
        )
        if end_date is not None
        else None
    )
    if norm_start is not None and norm_end is not None and norm_start > norm_end:
        raise ValidationError("start_date cannot be after end_date.")
    return norm_start, norm_end


def validate_positive_id(value: object, field_name: str = "id") -> int:
    """Validate a positive integer database identifier.

    Args:
        value: Identifier value to validate.
        field_name: Human-readable field label for error messages.

    Returns:
        Validated positive integer ID.

    Raises:
        ValidationError: If ``value`` is a bool, not an int, or ``<= 0``.
    """
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ValidationError(f"{field_name} must be a positive integer.")
    return value


def validate_pagination(
    limit: object = None,
    offset: object = 0,
) -> tuple[int | None, int]:
    """Validate pagination parameters ``limit`` and ``offset``.

    Args:
        limit: Maximum rows to return (``None`` or integer in ``1..MAX_PAGINATION_LIMIT``).
        offset: Non-negative integer row offset (defaults to ``0``).

    Returns:
        Validated ``(limit, offset)`` tuple.

    Raises:
        ValidationError: If ``limit`` or ``offset`` is invalid or out of range.
    """
    if isinstance(offset, bool) or not isinstance(offset, int) or offset < 0:
        raise ValidationError("offset must be a non-negative integer.")

    if limit is None:
        return None, offset

    if isinstance(limit, bool) or not isinstance(limit, int) or limit <= 0:
        raise ValidationError("limit must be a positive integer or None.")
    if limit > MAX_PAGINATION_LIMIT:
        raise ValidationError(
            f"limit cannot exceed {MAX_PAGINATION_LIMIT}."
        )
    return limit, offset


def validate_thresholds(thresholds: object) -> tuple[ThresholdValue, ...]:
    """Validate budget utilization alert threshold percentages.

    Args:
        thresholds: Non-empty sequence (tuple or list) of positive ``int`` or
            finite ``Decimal`` percentage thresholds (e.g., ``(80, 100)``).

    Returns:
        Sorted, deduplicated tuple of validated thresholds.

    Raises:
        ValidationError: If empty, wrong container type, non-numeric, ``<= 0``,
            or greater than ``MAX_BUDGET_THRESHOLD``.
    """
    if not isinstance(thresholds, (tuple, list)) or not thresholds:
        raise ValidationError(
            "thresholds must be a non-empty tuple or list of positive percentages."
        )

    cleaned: list[ThresholdValue] = []
    for item in thresholds:
        if isinstance(item, bool):
            raise ValidationError("Threshold values cannot be booleans.")
        if isinstance(item, int):
            if item <= 0 or item > MAX_BUDGET_THRESHOLD:
                raise ValidationError(
                    f"Thresholds must be between 1 and {MAX_BUDGET_THRESHOLD}%."
                )
            cleaned.append(item)
        elif isinstance(item, Decimal):
            if not item.is_finite() or item <= 0 or item > MAX_BUDGET_THRESHOLD:
                raise ValidationError(
                    f"Thresholds must be finite numbers between 0 and {MAX_BUDGET_THRESHOLD}%."
                )
            cleaned.append(item)
        else:
            raise ValidationError(
                "Each threshold must be an integer or Decimal percentage."
            )

    return tuple(sorted(set(cleaned)))


def validate_search_query(search: object) -> str | None:
    """Validate and trim an optional text search query.

    Blank queries normalize to ``None``. SQL safety is guaranteed by
    parameterized queries in the repository layer rather than stripping
    punctuation.

    Args:
        search: Search string or ``None``.

    Returns:
        Trimmed search string, or ``None`` if empty/omitted.

    Raises:
        ValidationError: If non-None input is not a string or exceeds ``MAX_SEARCH_LENGTH``.
    """
    if search is None:
        return None
    if not isinstance(search, str):
        raise ValidationError("Search query must be a text string or None.")
    cleaned = search.strip()
    if not cleaned:
        return None
    if len(cleaned) > MAX_SEARCH_LENGTH:
        raise ValidationError(
            f"Search query cannot exceed {MAX_SEARCH_LENGTH} characters."
        )
    return cleaned


def validate_sort_order(sort_order: object) -> SortOrder:
    """Validate a sort direction as ``'ASC'`` or ``'DESC'``.

    Args:
        sort_order: Sort direction string.

    Returns:
        Normalized ``'ASC'`` or ``'DESC'`` literal.

    Raises:
        ValidationError: If ``sort_order`` is not ``'ASC'`` or ``'DESC'``.
    """
    if not isinstance(sort_order, str):
        raise ValidationError("sort_order must be 'ASC' or 'DESC'.")
    normalized = sort_order.strip().upper()
    if normalized == "ASC":
        return "ASC"
    if normalized == "DESC":
        return "DESC"
    raise ValidationError("sort_order must be 'ASC' or 'DESC'.")
