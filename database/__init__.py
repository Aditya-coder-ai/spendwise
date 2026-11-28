"""SpendWise SQLite database package."""

from database.connection import (
    DB_BUSY_TIMEOUT_MS,
    DB_ENV_VAR,
    DEFAULT_DB_FILENAME,
    DEFAULT_DB_PATH,
    database_transaction,
    get_connection,
    get_database_path,
)
from database.migrations import MIGRATIONS, Migration, apply_migrations, get_schema_version
from database.schema import (
    CURRENT_SCHEMA_VERSION,
    DEFAULT_CATEGORIES,
    DEFAULT_EXPENSE_CATEGORIES,
    DEFAULT_INCOME_CATEGORIES,
    get_current_schema_version,
    initialize_database,
    seed_default_categories,
)

__all__ = [
    "CURRENT_SCHEMA_VERSION",
    "DB_BUSY_TIMEOUT_MS",
    "DB_ENV_VAR",
    "DEFAULT_CATEGORIES",
    "DEFAULT_DB_FILENAME",
    "DEFAULT_DB_PATH",
    "DEFAULT_EXPENSE_CATEGORIES",
    "DEFAULT_INCOME_CATEGORIES",
    "MIGRATIONS",
    "Migration",
    "apply_migrations",
    "database_transaction",
    "get_connection",
    "get_current_schema_version",
    "get_database_path",
    "get_schema_version",
    "initialize_database",
    "seed_default_categories",
]
