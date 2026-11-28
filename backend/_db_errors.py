"""Shared SQLite and database configuration exception translation helpers."""

from __future__ import annotations

import logging
import sqlite3

from backend.exceptions import (
    DatabaseError,
    DuplicateError,
    IntegrityError,
    SpendWiseError,
    ValidationError,
)

logger = logging.getLogger(__name__)


def translate_db_error(
    exc: Exception,
    *,
    context: str,
    duplicate_message: str,
    integrity_message: str,
) -> SpendWiseError:
    """Translate a low-level SQLite or path configuration error into a ``SpendWiseError``.

    Logs technical failure details server-side while returning a user-safe message.
    """
    if isinstance(exc, ValueError):
        logger.warning("Invalid database configuration in %s: %s", context, exc)
        return ValidationError(str(exc), details=repr(exc))
    if isinstance(exc, sqlite3.IntegrityError):
        msg = str(exc).lower()
        logger.warning("SQLite integrity error in %s: %s", context, exc)
        if "unique" in msg:
            return DuplicateError(duplicate_message, details=str(exc))
        return IntegrityError(integrity_message, details=str(exc))
    if isinstance(exc, sqlite3.Error):
        logger.exception("Unexpected SQLite error in %s", context)
        return DatabaseError(
            f"Unable to access {context} right now. Please try again.",
            details=str(exc),
        )
    raise exc
