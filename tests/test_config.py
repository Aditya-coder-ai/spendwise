"""Tests for backend.config path resolution and constants."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import pytest

from backend.config import (
    DB_ENV_VAR,
    DEFAULT_DB_PATH,
    MAX_AMOUNT_PAISE,
    MAX_AMOUNT_RUPEES,
    resolve_db_path,
)
from backend.exceptions import ValidationError


def test_money_constants_align() -> None:
    assert MAX_AMOUNT_RUPEES == Decimal("999999999.99")
    assert MAX_AMOUNT_PAISE == 99_999_999_999


def test_resolve_db_path_uses_explicit_path(tmp_path: Path) -> None:
    explicit = tmp_path / "custom.db"
    assert resolve_db_path(explicit) == explicit
    assert resolve_db_path(str(explicit)) == explicit


def test_resolve_db_path_uses_env_var(tmp_db_path: Path) -> None:
    assert resolve_db_path() == tmp_db_path


def test_resolve_db_path_falls_back_to_default(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv(DB_ENV_VAR, raising=False)
    assert resolve_db_path() == DEFAULT_DB_PATH

    monkeypatch.setenv(DB_ENV_VAR, "   ")
    assert resolve_db_path() == DEFAULT_DB_PATH


@pytest.mark.parametrize("bad_path", ["", "   ", ":memory:", 123])
def test_resolve_db_path_rejects_invalid_values(bad_path: object) -> None:
    with pytest.raises(ValidationError):
        resolve_db_path(bad_path)  # type: ignore[arg-type]


def test_resolve_db_path_rejects_memory_in_env(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv(DB_ENV_VAR, ":memory:")
    with pytest.raises(ValidationError):
        resolve_db_path()
