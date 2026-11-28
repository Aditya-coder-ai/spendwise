"""Tests for backend.exceptions hierarchy and message safety."""

from __future__ import annotations

import pytest

from backend.exceptions import (
    DatabaseError,
    DuplicateError,
    IntegrityError,
    NotFoundError,
    SpendWiseError,
    ValidationError,
)


@pytest.mark.parametrize(
    "exc_cls",
    [
        ValidationError,
        NotFoundError,
        DuplicateError,
        IntegrityError,
        DatabaseError,
    ],
)
def test_exception_hierarchy(exc_cls: type[SpendWiseError]) -> None:
    err = exc_cls("Friendly error message", details="sqlite3.OperationalError: locked")
    assert isinstance(err, SpendWiseError)
    assert isinstance(err, Exception)
    assert err.message == "Friendly error message"
    assert err.details == "sqlite3.OperationalError: locked"
    assert str(err) == "Friendly error message"
    assert "sqlite3" not in str(err)


def test_default_details_is_none() -> None:
    err = SpendWiseError("Something went wrong")
    assert err.details is None
    assert str(err) == "Something went wrong"
