"""Domain exception hierarchy for SpendWise.

Services translate low-level sqlite3 and validation failures into these
user-presentable exceptions so raw database errors never reach the UI.
"""

from __future__ import annotations


class SpendWiseError(Exception):
    """Base exception for all SpendWise errors.

    Attributes:
        message: Safe, user-presentable message for UI display.
        details: Optional technical context for server-side logging only.
    """

    def __init__(self, message: str, *, details: str | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.details = details

    def __str__(self) -> str:
        return self.message


class ValidationError(SpendWiseError):
    """Raised when caller input fails validation rules."""


class NotFoundError(SpendWiseError):
    """Raised when a requested record does not exist."""


class DuplicateError(SpendWiseError):
    """Raised when an operation violates a uniqueness constraint."""


class IntegrityError(SpendWiseError):
    """Raised when a referential or business integrity rule is violated."""


class DatabaseError(SpendWiseError):
    """Raised on unexpected persistence or SQLite infrastructure failures."""
