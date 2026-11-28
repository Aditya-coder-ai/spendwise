"""Category business logic, validation, and exception translation for SpendWise."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
import sqlite3
from typing import Any, TypedDict

from backend._db_errors import translate_db_error
from backend.config import MAX_CATEGORY_NAME_LENGTH
from backend.exceptions import (
    DuplicateError,
    IntegrityError,
    NotFoundError,
    SpendWiseError,
    ValidationError,
)
from backend.validators import (
    TransactionType,
    validate_non_empty_text,
    validate_positive_id,
    validate_transaction_type,
)
from repositories import category_repository


class Category(TypedDict):
    """Normalized category dictionary returned by category service APIs."""

    id: int
    name: str
    transaction_type: TransactionType
    is_default: bool
    created_at: str


def _to_category(row: dict[str, Any]) -> Category:
    tx_type = validate_transaction_type(row["transaction_type"])
    return {
        "id": int(row["id"]),
        "name": str(row["name"]),
        "transaction_type": tx_type,
        "is_default": bool(row["is_default"]),
        "created_at": str(row["created_at"]),
    }


def _translate_db_error(
    exc: Exception,
    *,
    duplicate_message: str = "A category with this name and type already exists.",
    integrity_message: str = "Category operation violates database integrity rules.",
) -> SpendWiseError:
    return translate_db_error(
        exc,
        context="categories",
        duplicate_message=duplicate_message,
        integrity_message=integrity_message,
    )


def get_categories(
    transaction_type: str | None = None,
    *,
    db_path: str | Path | None = None,
) -> list[Category]:
    """Return all categories, optionally filtered by ``'income'`` or ``'expense'``.

    Args:
        transaction_type: Optional filter (``'income'`` or ``'expense'``).
        db_path: Optional SQLite path override.

    Returns:
        List of ``Category`` dicts ordered with defaults first, then by name.

    Raises:
        ValidationError: If ``transaction_type`` or ``db_path`` is invalid.
        DatabaseError: If querying SQLite fails.
    """
    validated_type = (
        validate_transaction_type(transaction_type)
        if transaction_type is not None
        else None
    )
    try:
        rows = category_repository.list_categories(
            transaction_type=validated_type,
            db_path=db_path,
        )
    except (sqlite3.Error, ValueError) as exc:
        raise _translate_db_error(exc) from exc
    return [_to_category(row) for row in rows]


def get_income_categories(
    *,
    db_path: str | Path | None = None,
) -> list[Category]:
    """Return all income categories."""
    return get_categories(transaction_type="income", db_path=db_path)


def get_expense_categories(
    *,
    db_path: str | Path | None = None,
) -> list[Category]:
    """Return all expense categories."""
    return get_categories(transaction_type="expense", db_path=db_path)


def get_category_by_id(
    category_id: int,
    *,
    db_path: str | Path | None = None,
) -> Category:
    """Return a single category by ID.

    Args:
        category_id: Positive category ID.
        db_path: Optional SQLite path override.

    Returns:
        Matching ``Category`` dict.

    Raises:
        ValidationError: If ``category_id`` or ``db_path`` is invalid.
        NotFoundError: If no category exists with ``category_id``.
        DatabaseError: If querying SQLite fails.
    """
    valid_id = validate_positive_id(category_id, "category_id")
    try:
        row = category_repository.get_category_by_id(valid_id, db_path=db_path)
    except (sqlite3.Error, ValueError) as exc:
        raise _translate_db_error(exc) from exc
    if row is None:
        raise NotFoundError(f"Category with ID {valid_id} was not found.")
    return _to_category(row)


def add_category(
    name: str,
    transaction_type: str,
    *,
    db_path: str | Path | None = None,
) -> Category:
    """Create a new custom category after validating uniqueness within its type.

    Args:
        name: Category display name (trimmed, 1..60 chars).
        transaction_type: Either ``'income'`` or ``'expense'``.
        db_path: Optional SQLite path override.

    Returns:
        Created ``Category`` dict including assigned ``id``.

    Raises:
        ValidationError: If ``name`` or ``transaction_type`` is invalid.
        DuplicateError: If a category with the same name (case-insensitive)
            already exists for ``transaction_type``.
        DatabaseError: If persisting to SQLite fails.
    """
    cleaned_name = validate_non_empty_text(
        name,
        "Category name",
        max_length=MAX_CATEGORY_NAME_LENGTH,
    )
    tx_type = validate_transaction_type(transaction_type)

    try:
        existing = category_repository.get_category_by_name(
            cleaned_name, tx_type, db_path=db_path
        )
        if existing is not None:
            raise DuplicateError(
                f"A {tx_type} category named '{existing['name']}' already exists."
            )
        created_at = datetime.now(timezone.utc).isoformat()
        created = category_repository.create_category(
            cleaned_name, tx_type, created_at, db_path=db_path
        )
    except (sqlite3.Error, ValueError) as exc:
        raise _translate_db_error(
            exc,
            duplicate_message=f"A {tx_type} category named '{cleaned_name}' already exists.",
        ) from exc

    return _to_category(created)


def rename_category(
    category_id: int,
    new_name: str,
    *,
    db_path: str | Path | None = None,
) -> Category:
    """Rename an existing custom category.

    Default categories cannot be renamed. Renaming a custom category to a name
    already used (case-insensitively) by a different category of the same type
    raises ``DuplicateError``.

    Args:
        category_id: Positive ID of the category to rename.
        new_name: New non-empty category name (1..60 chars).
        db_path: Optional SQLite path override.

    Returns:
        Updated ``Category`` dict.

    Raises:
        ValidationError: If inputs are invalid.
        NotFoundError: If ``category_id`` does not exist.
        IntegrityError: If attempting to rename a default category.
        DuplicateError: If another category in the same type already has ``new_name``.
        DatabaseError: If updating SQLite fails.
    """
    valid_id = validate_positive_id(category_id, "category_id")
    cleaned_name = validate_non_empty_text(
        new_name,
        "Category name",
        max_length=MAX_CATEGORY_NAME_LENGTH,
    )

    try:
        existing = category_repository.get_category_by_id(valid_id, db_path=db_path)
        if existing is None:
            raise NotFoundError(f"Category with ID {valid_id} was not found.")
        if bool(existing["is_default"]):
            raise IntegrityError("Default categories cannot be renamed.")

        tx_type = str(existing["transaction_type"])
        conflict = category_repository.get_category_by_name(
            cleaned_name, tx_type, db_path=db_path
        )
        if conflict is not None and int(conflict["id"]) != valid_id:
            raise DuplicateError(
                f"A {tx_type} category named '{conflict['name']}' already exists."
            )

        updated = category_repository.rename_category(
            valid_id, cleaned_name, db_path=db_path
        )
    except (sqlite3.Error, ValueError) as exc:
        raise _translate_db_error(
            exc,
            duplicate_message=f"A category named '{cleaned_name}' already exists.",
        ) from exc

    if updated is None:
        raise NotFoundError(f"Category with ID {valid_id} was not found.")
    return _to_category(updated)


def delete_category(
    category_id: int,
    *,
    db_path: str | Path | None = None,
) -> None:
    """Delete an unused custom category.

    Default categories and categories referenced by existing transactions cannot
    be deleted directly (use ``reassign_and_delete_category`` for the latter).

    Args:
        category_id: Positive ID of the category to delete.
        db_path: Optional SQLite path override.

    Raises:
        ValidationError: If ``category_id`` or ``db_path`` is invalid.
        NotFoundError: If ``category_id`` does not exist.
        IntegrityError: If the category is a default category or is in use.
        DatabaseError: If deleting from SQLite fails.
    """
    valid_id = validate_positive_id(category_id, "category_id")

    try:
        existing = category_repository.get_category_by_id(valid_id, db_path=db_path)
        if existing is None:
            raise NotFoundError(f"Category with ID {valid_id} was not found.")
        if bool(existing["is_default"]):
            raise IntegrityError("Default categories cannot be deleted.")

        tx_count = category_repository.count_transactions_for_category(
            valid_id, db_path=db_path
        )
        if tx_count > 0:
            raise IntegrityError(
                f"Cannot delete category '{existing['name']}' because it is used by {tx_count} transaction(s)."
            )

        deleted = category_repository.delete_category(valid_id, db_path=db_path)
    except (sqlite3.Error, ValueError) as exc:
        raise _translate_db_error(
            exc,
            integrity_message="Cannot delete category because it is protected or still referenced by transactions.",
        ) from exc

    if not deleted:
        raise NotFoundError(f"Category with ID {valid_id} was not found.")


def reassign_and_delete_category(
    category_id: int,
    target_category_id: int,
    *,
    db_path: str | Path | None = None,
) -> int:
    """Atomically move transactions from a custom category to another of the same type, then delete it.

    Args:
        category_id: Custom category ID to delete.
        target_category_id: Destination category ID (must match transaction type).
        db_path: Optional SQLite path override.

    Returns:
        Count of reassigned transactions.

    Raises:
        ValidationError: If IDs are invalid or equal.
        NotFoundError: If either category does not exist.
        IntegrityError: If source is a default category or transaction types differ.
        DatabaseError: If updating SQLite fails.
    """
    source_id = validate_positive_id(category_id, "category_id")
    target_id = validate_positive_id(target_category_id, "target_category_id")
    if source_id == target_id:
        raise ValidationError(
            "Source and target categories must be different."
        )

    try:
        source = category_repository.get_category_by_id(source_id, db_path=db_path)
        if source is None:
            raise NotFoundError(f"Category with ID {source_id} was not found.")
        if bool(source["is_default"]):
            raise IntegrityError("Default categories cannot be deleted.")

        target = category_repository.get_category_by_id(target_id, db_path=db_path)
        if target is None:
            raise NotFoundError(f"Target category with ID {target_id} was not found.")

        if source["transaction_type"] != target["transaction_type"]:
            raise IntegrityError(
                "Target category must have the same transaction type as the source category."
            )

        updated_at = datetime.now(timezone.utc).isoformat()
        return category_repository.reassign_and_delete_category(
            source_id,
            target_id,
            updated_at,
            db_path=db_path,
        )
    except LookupError as exc:
        raise NotFoundError(str(exc)) from exc
    except (sqlite3.Error, ValueError) as exc:
        raise _translate_db_error(
            exc,
            integrity_message="Unable to reassign and delete category due to integrity constraints.",
        ) from exc
