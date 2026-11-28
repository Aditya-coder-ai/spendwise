"""Transaction business logic, validation, and idempotency handling for SpendWise."""

from __future__ import annotations

from datetime import date, datetime, timezone
from pathlib import Path
import sqlite3
from typing import Any, TypedDict

from backend._db_errors import translate_db_error
from backend.config import (
    ALLOW_FUTURE_TRANSACTIONS,
    DEFAULT_RECENT_LIMIT,
    MAX_TITLE_LENGTH,
)
from backend.exceptions import (
    DuplicateError,
    IntegrityError,
    NotFoundError,
    ValidationError,
)
from backend.money import AmountInput, format_inr, rupees_to_paise
from backend.validators import (
    TransactionType,
    validate_date_range,
    validate_non_empty_text,
    validate_optional_notes,
    validate_pagination,
    validate_positive_id,
    validate_search_query,
    validate_sort_order,
    validate_transaction_date,
    validate_transaction_type,
)
from repositories import category_repository, transaction_repository

_SORT_FIELDS: frozenset[str] = frozenset(
    {"transaction_date", "amount_paise", "created_at", "id", "title"}
)
_UPDATABLE_FIELDS: frozenset[str] = frozenset(
    {"title", "amount", "transaction_type", "category_id", "transaction_date", "notes"}
)
_MAX_IDEMPOTENCY_KEY_LENGTH: int = 120


class Transaction(TypedDict):
    """Normalized transaction dictionary returned by transaction service APIs."""

    id: int
    title: str
    amount_paise: int
    amount_formatted: str
    transaction_type: TransactionType
    category_id: int
    category_name: str
    transaction_date: str
    notes: str | None
    idempotency_key: str | None
    created_at: str
    updated_at: str


def _to_transaction(row: dict[str, Any]) -> Transaction:
    amount_paise = int(row["amount_paise"])
    tx_type = validate_transaction_type(row["transaction_type"])
    return {
        "id": int(row["id"]),
        "title": str(row["title"]),
        "amount_paise": amount_paise,
        "amount_formatted": format_inr(amount_paise),
        "transaction_type": tx_type,
        "category_id": int(row["category_id"]),
        "category_name": str(row["category_name"]),
        "transaction_date": str(row["transaction_date"]),
        "notes": str(row["notes"]) if row["notes"] is not None else None,
        "idempotency_key": (
            str(row["idempotency_key"])
            if row["idempotency_key"] is not None
            else None
        ),
        "created_at": str(row["created_at"]),
        "updated_at": str(row["updated_at"]),
    }


def _validate_idempotency_key(value: object) -> str | None:
    if value is None:
        return None
    return validate_non_empty_text(
        value,
        "Idempotency key",
        max_length=_MAX_IDEMPOTENCY_KEY_LENGTH,
    )


def _payload_matches(
    existing: dict[str, Any],
    *,
    title: str,
    amount_paise: int,
    transaction_type: str,
    category_id: int,
    transaction_date: str,
    notes: str | None,
) -> bool:
    existing_notes = (
        str(existing["notes"]) if existing["notes"] is not None else None
    )
    return (
        str(existing["title"]) == title
        and int(existing["amount_paise"]) == amount_paise
        and str(existing["transaction_type"]) == transaction_type
        and int(existing["category_id"]) == category_id
        and str(existing["transaction_date"]) == transaction_date
        and existing_notes == notes
    )


def _handle_idempotency_collision(
    existing: dict[str, Any],
    *,
    idempotency_key: str,
    title: str,
    amount_paise: int,
    transaction_type: str,
    category_id: int,
    transaction_date: str,
    notes: str | None,
) -> Transaction:
    if _payload_matches(
        existing,
        title=title,
        amount_paise=amount_paise,
        transaction_type=transaction_type,
        category_id=category_id,
        transaction_date=transaction_date,
        notes=notes,
    ):
        return _to_transaction(existing)
    raise DuplicateError(
        f"Idempotency key '{idempotency_key}' was already used for a different transaction."
    )


def _verify_category_compatibility(
    category_id: int,
    transaction_type: TransactionType,
    *,
    db_path: str | Path | None = None,
) -> None:
    category = category_repository.get_category_by_id(category_id, db_path=db_path)
    if category is None:
        raise NotFoundError(f"Category with ID {category_id} was not found.")
    if str(category["transaction_type"]) != transaction_type:
        raise IntegrityError(
            f"Category '{category['name']}' is an {category['transaction_type']} category "
            f"and cannot be used for an {transaction_type} transaction."
        )


def add_transaction(
    title: str,
    amount: AmountInput,
    transaction_type: str,
    category_id: int,
    transaction_date: str | date,
    notes: str | None = None,
    *,
    idempotency_key: str | None = None,
    today: date | None = None,
    allow_future: bool = ALLOW_FUTURE_TRANSACTIONS,
    db_path: str | Path | None = None,
) -> Transaction:
    """Validate and record a new income or expense transaction.

    Idempotency semantics:
        - ``idempotency_key is None``: always creates a new transaction (identical
          manual transactions are never auto-deduped).
        - Non-empty ``idempotency_key`` + matching existing payload: returns the
          existing transaction without inserting a duplicate.
        - Non-empty ``idempotency_key`` + differing payload: raises ``DuplicateError``.

    Args:
        title: Non-empty transaction title (1..120 chars).
        amount: Positive rupee amount as ``Decimal``, ``int``, or numeric ``str``.
        transaction_type: ``'income'`` or ``'expense'``.
        category_id: Positive category ID matching ``transaction_type``.
        transaction_date: Calendar date in ``YYYY-MM-DD`` format or ``date``.
        notes: Optional notes string (blank normalizes to ``None``).
        idempotency_key: Optional client deduplication key.
        today: Optional reference date when ``allow_future=False``.
        allow_future: Whether dates after ``today`` are allowed.
        db_path: Optional SQLite path override.

    Returns:
        Created (or replayed) ``Transaction`` dict including ``id`` and formatted amount.

    Raises:
        ValidationError: On invalid fields, amounts, dates, or DB path.
        NotFoundError: If ``category_id`` does not exist.
        IntegrityError: If category type does not match ``transaction_type``.
        DuplicateError: If ``idempotency_key`` is reused with a different payload.
        DatabaseError: On unexpected SQLite failures.
    """
    cleaned_title = validate_non_empty_text(
        title, "Transaction title", max_length=MAX_TITLE_LENGTH
    )
    amount_paise = rupees_to_paise(amount)
    tx_type = validate_transaction_type(transaction_type)
    valid_category_id = validate_positive_id(category_id, "category_id")
    norm_date = validate_transaction_date(
        transaction_date, today=today, allow_future=allow_future
    )
    cleaned_notes = validate_optional_notes(notes)
    cleaned_key = _validate_idempotency_key(idempotency_key)

    try:
        if cleaned_key is not None:
            existing = transaction_repository.get_transaction_by_idempotency_key(
                cleaned_key, db_path=db_path
            )
            if existing is not None:
                return _handle_idempotency_collision(
                    existing,
                    idempotency_key=cleaned_key,
                    title=cleaned_title,
                    amount_paise=amount_paise,
                    transaction_type=tx_type,
                    category_id=valid_category_id,
                    transaction_date=norm_date,
                    notes=cleaned_notes,
                )

        _verify_category_compatibility(
            valid_category_id, tx_type, db_path=db_path
        )

        now = datetime.now(timezone.utc).isoformat()
        try:
            created = transaction_repository.create_transaction(
                title=cleaned_title,
                amount_paise=amount_paise,
                transaction_type=tx_type,
                category_id=valid_category_id,
                transaction_date=norm_date,
                notes=cleaned_notes,
                idempotency_key=cleaned_key,
                created_at=now,
                updated_at=now,
                db_path=db_path,
            )
        except sqlite3.IntegrityError as exc:
            if cleaned_key is not None and "idempotency_key" in str(exc).lower():
                raced = transaction_repository.get_transaction_by_idempotency_key(
                    cleaned_key, db_path=db_path
                )
                if raced is not None:
                    return _handle_idempotency_collision(
                        raced,
                        idempotency_key=cleaned_key,
                        title=cleaned_title,
                        amount_paise=amount_paise,
                        transaction_type=tx_type,
                        category_id=valid_category_id,
                        transaction_date=norm_date,
                        notes=cleaned_notes,
                    )
            raise
    except (sqlite3.Error, ValueError) as exc:
        raise translate_db_error(
            exc,
            context="transactions",
            duplicate_message="This transaction conflicts with an existing idempotency key.",
            integrity_message="Transaction violates category or data integrity constraints.",
        ) from exc

    return _to_transaction(created)


def get_transactions(
    search: str | None = None,
    category_id: int | None = None,
    transaction_type: str | None = None,
    start_date: str | date | None = None,
    end_date: str | date | None = None,
    limit: int | None = None,
    offset: int = 0,
    *,
    sort_by: str = "transaction_date",
    sort_order: str = "DESC",
    db_path: str | Path | None = None,
) -> list[Transaction]:
    """Query transactions with optional search, filters, sorting, and pagination.

    Args:
        search: Optional case-insensitive text search across title and notes.
        category_id: Optional positive category ID filter.
        transaction_type: Optional ``'income'`` or ``'expense'`` filter.
        start_date: Optional inclusive start date (``YYYY-MM-DD`` or ``date``).
        end_date: Optional inclusive end date (``YYYY-MM-DD`` or ``date``).
        limit: Optional positive row limit.
        offset: Non-negative row offset (defaults to ``0``).
        sort_by: Whitelisted column (``'transaction_date'``, ``'amount_paise'``,
            ``'created_at'``, ``'id'``, or ``'title'``).
        sort_order: ``'ASC'`` or ``'DESC'`` (defaults to ``'DESC'``).
        db_path: Optional SQLite path override.

    Returns:
        List of matching ``Transaction`` dicts.

    Raises:
        ValidationError: On invalid filter, sort, pagination, or DB path values.
        DatabaseError: On unexpected SQLite failures.
    """
    cleaned_search = validate_search_query(search)
    valid_category_id = (
        validate_positive_id(category_id, "category_id")
        if category_id is not None
        else None
    )
    valid_type = (
        validate_transaction_type(transaction_type)
        if transaction_type is not None
        else None
    )
    norm_start, norm_end = validate_date_range(
        start_date, end_date, allow_future=True
    )
    valid_limit, valid_offset = validate_pagination(limit, offset)

    if not isinstance(sort_by, str) or sort_by.strip() not in _SORT_FIELDS:
        allowed = ", ".join(sorted(_SORT_FIELDS))
        raise ValidationError(f"sort_by must be one of: {allowed}.")
    clean_sort_by = sort_by.strip()
    clean_sort_order = validate_sort_order(sort_order)

    try:
        rows = transaction_repository.list_transactions(
            search=cleaned_search,
            category_id=valid_category_id,
            transaction_type=valid_type,
            start_date=norm_start,
            end_date=norm_end,
            sort_by=clean_sort_by,
            sort_order=clean_sort_order,
            limit=valid_limit,
            offset=valid_offset,
            db_path=db_path,
        )
    except (sqlite3.Error, ValueError) as exc:
        raise translate_db_error(
            exc,
            context="transactions",
            duplicate_message="Duplicate transaction conflict.",
            integrity_message="Transaction query violates integrity rules.",
        ) from exc
    return [_to_transaction(row) for row in rows]


def get_transaction_by_id(
    transaction_id: int,
    *,
    db_path: str | Path | None = None,
) -> Transaction:
    """Return a single transaction by ID.

    Raises:
        ValidationError: If ``transaction_id`` or ``db_path`` is invalid.
        NotFoundError: If no transaction exists with ``transaction_id``.
        DatabaseError: On unexpected SQLite failures.
    """
    valid_id = validate_positive_id(transaction_id, "transaction_id")
    try:
        row = transaction_repository.get_transaction_by_id(
            valid_id, db_path=db_path
        )
    except (sqlite3.Error, ValueError) as exc:
        raise translate_db_error(
            exc,
            context="transactions",
            duplicate_message="Duplicate transaction conflict.",
            integrity_message="Transaction lookup violates integrity rules.",
        ) from exc
    if row is None:
        raise NotFoundError(f"Transaction with ID {valid_id} was not found.")
    return _to_transaction(row)


def get_recent_transactions(
    limit: int = DEFAULT_RECENT_LIMIT,
    *,
    db_path: str | Path | None = None,
) -> list[Transaction]:
    """Return the most recent transactions ordered newest-first.

    Args:
        limit: Positive maximum number of rows (defaults to ``10``).
        db_path: Optional SQLite path override.

    Returns:
        List of recent ``Transaction`` dicts.

    Raises:
        ValidationError: If ``limit`` is ``None`` or not a valid positive int.
        DatabaseError: On unexpected SQLite failures.
    """
    if limit is None:
        raise ValidationError("limit must be a positive integer.")
    valid_limit, _ = validate_pagination(limit, 0)
    assert valid_limit is not None
    try:
        rows = transaction_repository.get_recent_transactions(
            limit=valid_limit, db_path=db_path
        )
    except (sqlite3.Error, ValueError) as exc:
        raise translate_db_error(
            exc,
            context="transactions",
            duplicate_message="Duplicate transaction conflict.",
            integrity_message="Transaction query violates integrity rules.",
        ) from exc
    return [_to_transaction(row) for row in rows]


def update_transaction(
    transaction_id: int,
    *,
    today: date | None = None,
    allow_future: bool = ALLOW_FUTURE_TRANSACTIONS,
    db_path: str | Path | None = None,
    **fields: Any,
) -> Transaction:
    """Partially update an existing transaction.

    Supported fields in ``**fields``:
        ``title``, ``amount``, ``transaction_type``, ``category_id``,
        ``transaction_date``, ``notes``.

    Args:
        transaction_id: Positive ID of the transaction to update.
        today: Optional reference date when ``allow_future=False``.
        allow_future: Whether future dates are permitted.
        db_path: Optional SQLite path override.
        **fields: One or more supported fields to update.

    Returns:
        Updated ``Transaction`` dict with refreshed ``updated_at``.

    Raises:
        ValidationError: If ID, field names, or field values are invalid.
        NotFoundError: If the transaction or target category does not exist.
        IntegrityError: If updated type and category are incompatible.
        DatabaseError: On unexpected SQLite failures.
    """
    valid_id = validate_positive_id(transaction_id, "transaction_id")
    if not fields:
        raise ValidationError("At least one field must be provided to update.")

    unknown_fields = sorted(set(fields) - _UPDATABLE_FIELDS)
    if unknown_fields:
        raise ValidationError(
            f"Unsupported update field(s): {', '.join(unknown_fields)}."
        )

    updates: dict[str, Any] = {}
    if "title" in fields:
        updates["title"] = validate_non_empty_text(
            fields["title"], "Transaction title", max_length=MAX_TITLE_LENGTH
        )
    if "amount" in fields:
        updates["amount_paise"] = rupees_to_paise(fields["amount"])
    if "transaction_type" in fields:
        updates["transaction_type"] = validate_transaction_type(
            fields["transaction_type"]
        )
    if "category_id" in fields:
        updates["category_id"] = validate_positive_id(
            fields["category_id"], "category_id"
        )
    if "transaction_date" in fields:
        updates["transaction_date"] = validate_transaction_date(
            fields["transaction_date"],
            today=today,
            allow_future=allow_future,
        )
    if "notes" in fields:
        updates["notes"] = validate_optional_notes(fields["notes"])

    try:
        existing = transaction_repository.get_transaction_by_id(
            valid_id, db_path=db_path
        )
        if existing is None:
            raise NotFoundError(f"Transaction with ID {valid_id} was not found.")

        effective_type = validate_transaction_type(
            updates.get("transaction_type", existing["transaction_type"])
        )
        effective_category_id = int(
            updates.get("category_id", existing["category_id"])
        )
        _verify_category_compatibility(
            effective_category_id, effective_type, db_path=db_path
        )

        updates["updated_at"] = datetime.now(timezone.utc).isoformat()
        updated = transaction_repository.update_transaction(
            valid_id, updates, db_path=db_path
        )
    except (sqlite3.Error, ValueError) as exc:
        raise translate_db_error(
            exc,
            context="transactions",
            duplicate_message="Transaction update conflicts with a unique constraint.",
            integrity_message="Updated transaction violates category or data integrity constraints.",
        ) from exc

    if updated is None:
        raise NotFoundError(f"Transaction with ID {valid_id} was not found.")
    return _to_transaction(updated)


def delete_transaction(
    transaction_id: int,
    *,
    db_path: str | Path | None = None,
) -> None:
    """Delete a transaction by ID.

    Raises:
        ValidationError: If ``transaction_id`` or ``db_path`` is invalid.
        NotFoundError: If no transaction exists with ``transaction_id``.
        DatabaseError: On unexpected SQLite failures.
    """
    valid_id = validate_positive_id(transaction_id, "transaction_id")
    try:
        deleted = transaction_repository.delete_transaction(
            valid_id, db_path=db_path
        )
    except (sqlite3.Error, ValueError) as exc:
        raise translate_db_error(
            exc,
            context="transactions",
            duplicate_message="Duplicate transaction conflict.",
            integrity_message="Cannot delete transaction due to integrity rules.",
        ) from exc
    if not deleted:
        raise NotFoundError(f"Transaction with ID {valid_id} was not found.")
