"""Centralized configuration constants and path resolution for SpendWise."""

from __future__ import annotations

from decimal import Decimal
import os
from pathlib import Path

from backend.exceptions import ValidationError

# Database settings
DB_ENV_VAR: str = "SPENDWISE_DB_PATH"
DEFAULT_DB_FILENAME: str = "spendwise.db"
PROJECT_ROOT: Path = Path(__file__).resolve().parent.parent
DEFAULT_DB_PATH: Path = PROJECT_ROOT / DEFAULT_DB_FILENAME
DB_BUSY_TIMEOUT_MS: int = 5000

# Money constraints (stored internally as integer paise)
CURRENCY_SYMBOL: str = "₹"
PAISE_PER_RUPEE: int = 100
MAX_AMOUNT_RUPEES: Decimal = Decimal("999999999.99")
MAX_AMOUNT_PAISE: int = 99_999_999_999
MIN_AMOUNT_PAISE: int = 1

# Input length & numeric bounds
MAX_TITLE_LENGTH: int = 120
MAX_CATEGORY_NAME_LENGTH: int = 60
MAX_NOTES_LENGTH: int = 500
MAX_SEARCH_LENGTH: int = 120
MAX_PAGINATION_LIMIT: int = 1000
MIN_YEAR: int = 1900
MAX_YEAR: int = 9999

# Domain policy defaults
VALID_TRANSACTION_TYPES: tuple[str, str] = ("income", "expense")
ALLOW_FUTURE_TRANSACTIONS: bool = True
DEFAULT_BUDGET_THRESHOLDS: tuple[int, ...] = (80, 100)
MAX_BUDGET_THRESHOLD: int = 1000
DEFAULT_RECENT_LIMIT: int = 10
DEFAULT_TREND_MONTHS: int = 6


def resolve_db_path(db_path: str | Path | None = None) -> Path:
    """Resolve the SQLite database file path from an argument, env var, or default.

    Args:
        db_path: Optional explicit database file path. If omitted, reads
            ``SPENDWISE_DB_PATH`` from the environment, falling back to
            ``DEFAULT_DB_PATH``.

    Returns:
        Resolved ``Path`` pointing to the SQLite database file.

    Raises:
        ValidationError: If an empty path or ``:memory:`` is explicitly passed.
    """
    if db_path is not None:
        if not isinstance(db_path, (str, Path)):
            raise ValidationError("Database path must be a string or Path.")
        raw = str(db_path).strip()
        if not raw:
            raise ValidationError("Database path cannot be empty.")
        if raw == ":memory:":
            raise ValidationError(
                "In-memory ':memory:' databases are not supported across per-operation connections; use a file path."
            )
        return Path(raw)

    env_path = os.environ.get(DB_ENV_VAR, "").strip()
    if env_path:
        if env_path == ":memory:":
            raise ValidationError(
                "In-memory ':memory:' databases are not supported across per-operation connections; use a file path."
            )
        return Path(env_path)

    return DEFAULT_DB_PATH
