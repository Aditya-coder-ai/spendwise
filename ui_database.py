"""Integration adapter and auxiliary UI persistence layer for SpendWise.

Core financial operations (categories, transactions, overall monthly budgets,
dashboard summaries, and reports) delegate directly to Adi's ``backend`` and
``database`` packages. Auxiliary UI features (bills, investments, savings goals,
safe card metadata, per-category limits, and display preferences) share the
same SQLite connection factory in ``database.connection``.
"""

from __future__ import annotations

import calendar
from datetime import date, datetime, timedelta
from decimal import Decimal
import math
from pathlib import Path
import re
from typing import Any

import backend
from backend.exceptions import SpendWiseError, ValidationError
from database.connection import database_transaction, get_connection, get_database_path
from database.schema import initialize_database

TRANSACTION_TYPES: tuple[str, ...] = ("Income", "Expense")
BILL_CYCLES: tuple[str, ...] = ("Weekly", "Monthly", "Quarterly", "Yearly")
BILL_STATUSES: tuple[str, ...] = ("Upcoming", "Paid", "Overdue")
INVESTMENT_TYPES: tuple[str, ...] = (
    "Mutual Fund",
    "Equity",
    "Fixed Deposit",
    "PPF / NPS",
    "Gold",
    "Bonds",
    "Other",
)
CARD_NETWORKS: tuple[str, ...] = ("Visa", "Mastercard", "RuPay", "Amex", "Other")
CARD_TYPES: tuple[str, ...] = ("Debit", "Credit")
SUPPORTED_CURRENCIES: tuple[str, ...] = ("INR", "USD", "EUR", "GBP")

# Backward-compatible category aliases mapped onto backend seeded default names
_LEGACY_CATEGORY_MAP: dict[tuple[str, str], str] = {
    ("Food & Grocery", "expense"): "Food",
    ("Travelling", "expense"): "Transportation",
    ("Bills & Subscription", "expense"): "Bills",
    ("Miscellaneous", "expense"): "Other Expense",
    ("Miscellaneous", "income"): "Other Income",
    ("Investment", "expense"): "Other Expense",
}

_CARD_NUMBER_PATTERN = re.compile(r"(?:\d[\s-]?){12,}")
_SENSITIVE_LABEL_PATTERN = re.compile(r"\b(?:cvv|cvc|pin)\b\s*[:#-]?\s*\d{3,6}", re.IGNORECASE)


def get_db_path() -> Path:
    """Return the active SQLite database path resolved by the backend DB layer."""
    return get_database_path()


# ---------------------------------------------------------------------------
# Validation helpers (for auxiliary UI tables & inputs)
# ---------------------------------------------------------------------------


def _validate_text(value: Any, field_name: str, max_length: int = 120, allow_empty: bool = False) -> str:
    if not isinstance(value, str):
        raise ValidationError(f"{field_name} must be text.")
    cleaned = " ".join(value.strip().split())
    if not allow_empty and not cleaned:
        raise ValidationError(f"{field_name} is required.")
    if len(cleaned) > max_length:
        raise ValidationError(f"{field_name} must be at most {max_length} characters.")
    return cleaned


def _validate_amount(value: Any, field_name: str = "Amount", allow_zero: bool = False) -> float:
    if isinstance(value, bool):
        raise ValidationError(f"{field_name} must be a numeric value.")
    try:
        numeric = float(value)
    except (TypeError, ValueError) as exc:
        raise ValidationError(f"{field_name} must be a valid number.") from exc
    if not math.isfinite(numeric):
        raise ValidationError(f"{field_name} must be finite.")
    if allow_zero:
        if numeric < 0:
            raise ValidationError(f"{field_name} cannot be negative.")
    elif numeric <= 0:
        raise ValidationError(f"{field_name} must be greater than zero.")
    return round(numeric, 2)


def _to_decimal_amount(value: Any, field_name: str = "Amount") -> Decimal:
    if isinstance(value, bool):
        raise ValidationError(f"{field_name} must be a numeric value.")
    if isinstance(value, Decimal):
        if not value.is_finite():
            raise ValidationError(f"{field_name} must be finite.")
        return value
    if isinstance(value, (int, float)):
        if not math.isfinite(float(value)):
            raise ValidationError(f"{field_name} must be finite.")
        return Decimal(f"{float(value):.2f}")
    if isinstance(value, str):
        return Decimal(value.strip())
    raise ValidationError(f"{field_name} must be a valid number.")


def _validate_choice(value: Any, allowed: tuple[str, ...], field_name: str) -> str:
    if not isinstance(value, str) or value not in allowed:
        opts = ", ".join(allowed)
        raise ValidationError(f"{field_name} must be one of: {opts}.")
    return value


def _validate_iso_date(value: Any, field_name: str = "Date") -> str:
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if not isinstance(value, str) or not value.strip():
        raise ValidationError(f"{field_name} must be an ISO date (YYYY-MM-DD).")
    raw = value.strip()
    if len(raw) != 10:
        raise ValidationError(f"{field_name} must use YYYY-MM-DD format.")
    try:
        parsed = date.fromisoformat(raw)
    except ValueError as exc:
        raise ValidationError(f"{field_name} is not a valid calendar date.") from exc
    return parsed.isoformat()


def _validate_id(record_id: Any, field_name: str = "ID") -> int:
    if isinstance(record_id, bool) or not isinstance(record_id, int) or record_id <= 0:
        raise ValidationError(f"{field_name} must be a positive integer.")
    return record_id


def _validate_year_month(year: Any, month: Any) -> tuple[int, int]:
    if isinstance(year, bool) or not isinstance(year, int) or not (1900 <= year <= 9999):
        raise ValidationError("Year must be an integer between 1900 and 9999.")
    if isinstance(month, bool) or not isinstance(month, int) or not (1 <= month <= 12):
        raise ValidationError("Month must be an integer between 1 and 12.")
    return year, month


def _assert_no_sensitive_card_data(text: str, field_name: str) -> None:
    if _CARD_NUMBER_PATTERN.search(text) or _SENSITIVE_LABEL_PATTERN.search(text):
        raise ValidationError(
            f"{field_name} must not contain full card numbers, CVVs, or PINs."
        )


def _month_bounds(year: int, month: int) -> tuple[str, str]:
    last_day = calendar.monthrange(year, month)[1]
    return f"{year:04d}-{month:02d}-01", f"{year:04d}-{month:02d}-{last_day:02d}"


def _shift_month(year: int, month: int, delta_months: int) -> tuple[int, int]:
    idx = year * 12 + (month - 1) + delta_months
    new_year, new_month_zero = divmod(idx, 12)
    return new_year, new_month_zero + 1


def _add_months(src_date: date, months: int) -> date:
    new_year, new_month = _shift_month(src_date.year, src_date.month, months)
    day = min(src_date.day, calendar.monthrange(new_year, new_month)[1])
    return date(new_year, new_month, day)


def _normalize_tx_type(tx_type: str) -> str:
    if not isinstance(tx_type, str):
        raise ValidationError("Transaction type must be 'Income' or 'Expense'.")
    lowered = tx_type.strip().lower()
    if lowered not in ("income", "expense"):
        raise ValidationError("Transaction type must be 'Income' or 'Expense'.")
    return lowered


def _resolve_category_id(category: int | str, tx_type_lower: str) -> int:
    """Resolve either an integer category ID or category name into a valid backend category ID."""
    if isinstance(category, int) and not isinstance(category, bool):
        return category
    if not isinstance(category, str) or not category.strip():
        raise ValidationError("Category is required.")
    raw_name = category.strip()
    mapped_name = _LEGACY_CATEGORY_MAP.get((raw_name, tx_type_lower), raw_name)
    cats = backend.get_categories(transaction_type=tx_type_lower)
    for cat in cats:
        if cat["name"].lower() == mapped_name.lower():
            return int(cat["id"])
    for cat in cats:
        if cat["name"].lower() == raw_name.lower():
            return int(cat["id"])
    raise ValidationError(f"Category '{raw_name}' is not available for {tx_type_lower}.")


def _adapt_transaction(tx: backend.Transaction) -> dict[str, Any]:
    """Return a transaction dict preserving all backend keys plus UI convenience aliases."""
    rupees = float(backend.paise_to_rupees(tx["amount_paise"]))
    adapted = dict(tx)
    adapted["amount"] = rupees
    adapted["category"] = tx["category_name"]
    adapted["date"] = tx["transaction_date"]
    adapted["transaction_type"] = "Income" if tx["transaction_type"] == "income" else "Expense"
    adapted["transaction_type_raw"] = tx["transaction_type"]
    return adapted


# ---------------------------------------------------------------------------
# Schema Initialization (Backend migrations + non-colliding auxiliary tables)
# ---------------------------------------------------------------------------


def _migrate_legacy_v0_tables_if_present() -> None:
    """Upgrade any pre-integration prototype tables (user_version == 0) safely before backend migrations."""
    legacy_rows: list[dict[str, Any]] = []
    has_legacy_tx = False
    has_legacy_budgets = False

    with get_connection() as conn:
        version = int(conn.execute("PRAGMA user_version;").fetchone()[0])
        if version != 0:
            return
        tx_exists = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='transactions';"
        ).fetchone()
        if tx_exists is not None:
            cols = {
                row["name"]
                for row in conn.execute("PRAGMA table_info(transactions);").fetchall()
            }
            if "amount_paise" not in cols:
                has_legacy_tx = True
                legacy_rows = [
                    dict(r)
                    for r in conn.execute(
                        "SELECT title, amount, category, transaction_type, date FROM transactions;"
                    ).fetchall()
                ]
        b_exists = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='budgets';"
        ).fetchone()
        if b_exists is not None:
            b_cols = {
                row["name"]
                for row in conn.execute("PRAGMA table_info(budgets);").fetchall()
            }
            if "budget_limit_paise" not in b_cols:
                has_legacy_budgets = True

    if not has_legacy_tx and not has_legacy_budgets:
        return

    with database_transaction() as conn:
        if has_legacy_tx:
            conn.execute("DROP TABLE IF EXISTS transactions;")
        if has_legacy_budgets:
            conn.execute("DROP TABLE IF EXISTS budgets;")

    initialize_database()
    for row in legacy_rows:
        try:
            add_transaction(
                row["title"],
                row["amount"],
                row["category"],
                row["transaction_type"],
                row["date"],
            )
        except SpendWiseError:
            continue


def create_tables() -> None:
    """Initialize backend schema/migrations/default categories and UI auxiliary tables."""
    _migrate_legacy_v0_tables_if_present()
    initialize_database()

    with database_transaction() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS category_budgets (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                category TEXT NOT NULL UNIQUE,
                monthly_limit REAL NOT NULL CHECK(monthly_limit > 0),
                updated_at TEXT NOT NULL
            );
            """
        )

        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS bills (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                amount REAL NOT NULL CHECK(amount > 0),
                billing_cycle TEXT NOT NULL CHECK(billing_cycle IN ('Weekly', 'Monthly', 'Quarterly', 'Yearly')),
                next_due_date TEXT NOT NULL,
                status TEXT NOT NULL CHECK(status IN ('Upcoming', 'Paid', 'Overdue'))
            );
            """
        )

        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS investments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                amount REAL NOT NULL CHECK(amount > 0),
                investment_type TEXT NOT NULL,
                date TEXT NOT NULL,
                notes TEXT NOT NULL DEFAULT ''
            );
            """
        )

        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS goals (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                target_amount REAL NOT NULL CHECK(target_amount > 0),
                current_amount REAL NOT NULL CHECK(current_amount >= 0),
                target_date TEXT NOT NULL,
                is_primary INTEGER NOT NULL DEFAULT 0 CHECK(is_primary IN (0, 1))
            );
            """
        )

        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS cards (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                nickname TEXT NOT NULL,
                issuer TEXT NOT NULL,
                network TEXT NOT NULL,
                card_type TEXT NOT NULL CHECK(card_type IN ('Debit', 'Credit')),
                last4 TEXT NOT NULL CHECK(length(last4) = 4),
                monthly_limit REAL NOT NULL DEFAULT 0 CHECK(monthly_limit >= 0)
            );
            """
        )

        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );
            """
        )
        conn.execute("INSERT OR IGNORE INTO settings (key, value) VALUES ('display_name', '');")
        conn.execute("INSERT OR IGNORE INTO settings (key, value) VALUES ('currency', 'INR');")
        conn.execute("INSERT OR IGNORE INTO settings (key, value) VALUES ('demo_loaded', '0');")


# ---------------------------------------------------------------------------
# Backend-Delegated Transactions, Categories, Summaries & Monthly Budgets
# ---------------------------------------------------------------------------


def add_transaction(
    title: str,
    amount: Any,
    category: int | str,
    transaction_type: str,
    date: str | date | datetime,
    notes: str | None = None,
    idempotency_key: str | None = None,
) -> int:
    """Create a transaction via ``backend.add_transaction`` and return its ID."""
    tx_type_lower = _normalize_tx_type(transaction_type)
    dec_amount = _to_decimal_amount(amount, "Amount")
    cat_id = _resolve_category_id(category, tx_type_lower)
    norm_date = _validate_iso_date(date, "Date")
    created = backend.add_transaction(
        title=title,
        amount=dec_amount,
        transaction_type=tx_type_lower,
        category_id=cat_id,
        transaction_date=norm_date,
        notes=notes,
        idempotency_key=idempotency_key,
    )
    return int(created["id"])


def get_transactions(
    search: str | None = None,
    category: int | str | None = None,
    transaction_type: str | None = None,
    start_date: str | date | datetime | None = None,
    end_date: str | date | datetime | None = None,
    limit: int | None = None,
    offset: int = 0,
) -> list[dict[str, Any]]:
    """Query transactions via ``backend.get_transactions`` newest first."""
    tx_type_lower: str | None = None
    if transaction_type is not None and transaction_type != "All":
        tx_type_lower = _normalize_tx_type(transaction_type)

    cat_id: int | None = None
    if category is not None and category != "All":
        if isinstance(category, int) and not isinstance(category, bool):
            cat_id = category
        elif isinstance(category, str) and category.strip():
            # Match category name (with optional type narrowing)
            candidates = backend.get_categories(transaction_type=tx_type_lower)
            raw = category.strip()
            mapped = _LEGACY_CATEGORY_MAP.get((raw, tx_type_lower or "expense"), raw)
            matched = [c for c in candidates if c["name"].lower() in (raw.lower(), mapped.lower())]
            if not matched:
                return []
            if len(matched) == 1:
                cat_id = int(matched[0]["id"])
            else:
                # Multiple types share same category name (e.g. Investment): filter after fetch
                cat_id = None

    clean_search = search.strip() if isinstance(search, str) and search.strip() else None
    clean_start = _validate_iso_date(start_date, "Start date") if start_date is not None else None
    clean_end = _validate_iso_date(end_date, "End date") if end_date is not None else None

    rows = backend.get_transactions(
        search=clean_search,
        category_id=cat_id,
        transaction_type=tx_type_lower,
        start_date=clean_start,
        end_date=clean_end,
        limit=limit if (category is None or category == "All" or cat_id is not None) else None,
        offset=offset,
    )
    adapted = [_adapt_transaction(r) for r in rows]
    if category is not None and category != "All" and cat_id is None and isinstance(category, str):
        raw_lower = category.strip().lower()
        adapted = [t for t in adapted if t["category_name"].lower() == raw_lower]
        if limit is not None:
            adapted = adapted[:limit]
    return adapted


def update_transaction(
    transaction_id: int,
    title: str | None = None,
    amount: Any = None,
    category: int | str | None = None,
    transaction_type: str | None = None,
    date: str | date | datetime | None = None,
    notes: str | None = None,
) -> bool:
    """Update an existing transaction via ``backend.update_transaction``."""
    clean_id = _validate_id(transaction_id, "Transaction ID")
    fields: dict[str, Any] = {}

    if title is not None:
        fields["title"] = title
    if amount is not None:
        fields["amount"] = _to_decimal_amount(amount, "Amount")
    if transaction_type is not None:
        tx_type_lower = _normalize_tx_type(transaction_type)
        fields["transaction_type"] = tx_type_lower
    else:
        existing = backend.get_transaction_by_id(clean_id)
        tx_type_lower = existing["transaction_type"]
    if category is not None:
        fields["category_id"] = _resolve_category_id(category, tx_type_lower)
    if date is not None:
        fields["transaction_date"] = _validate_iso_date(date, "Date")
    if notes is not None:
        fields["notes"] = notes

    backend.update_transaction(clean_id, **fields)
    return True


def delete_transaction(transaction_id: int) -> bool:
    """Delete a transaction by ID via ``backend.delete_transaction``."""
    clean_id = _validate_id(transaction_id, "Transaction ID")
    backend.delete_transaction(clean_id)
    return True


def get_monthly_summary(year: int, month: int) -> dict[str, Any]:
    """Return monthly income, expense, net savings, and MoM deltas via backend services."""
    clean_year, clean_month = _validate_year_month(year, month)
    cur_ym = f"{clean_year:04d}-{clean_month:02d}"
    prev_year, prev_month = _shift_month(clean_year, clean_month, -1)
    prev_ym = f"{prev_year:04d}-{prev_month:02d}"

    cur = backend.get_monthly_summary(cur_ym)
    prev = backend.get_monthly_summary(prev_ym)

    cur_income = float(backend.paise_to_rupees(cur["income_paise"]))
    cur_expense = float(backend.paise_to_rupees(cur["expense_paise"]))
    prev_income = float(backend.paise_to_rupees(prev["income_paise"]))
    prev_expense = float(backend.paise_to_rupees(prev["expense_paise"]))

    expense_change_pct = (
        round(((cur_expense - prev_expense) / prev_expense) * 100.0, 1)
        if prev_expense > 0
        else None
    )
    income_change_pct = (
        round(((cur_income - prev_income) / prev_income) * 100.0, 1)
        if prev_income > 0
        else None
    )

    return {
        "year": clean_year,
        "month": clean_month,
        "month_str": cur_ym,
        "total_income": cur_income,
        "total_expense": cur_expense,
        "net_savings": round(cur_income - cur_expense, 2),
        "income_paise": cur["income_paise"],
        "expense_paise": cur["expense_paise"],
        "net_paise": cur["net_paise"],
        "transaction_count": int(cur["transaction_count"]),
        "prev_income": prev_income,
        "prev_expense": prev_expense,
        "prev_net_savings": round(prev_income - prev_expense, 2),
        "expense_change_pct": expense_change_pct,
        "income_change_pct": income_change_pct,
    }


def get_category_totals(
    start_date: str | date | datetime | None,
    end_date: str | date | datetime | None,
    transaction_type: str = "Expense",
) -> list[dict[str, Any]]:
    """Return category totals sorted highest first using backend report services."""
    tx_type_lower = _normalize_tx_type(transaction_type)
    norm_start = _validate_iso_date(start_date, "Start date") if start_date is not None else "1900-01-01"
    norm_end = _validate_iso_date(end_date, "End date") if end_date is not None else "9999-12-31"

    if tx_type_lower == "expense":
        summary = backend.get_category_expense_summary(norm_start, norm_end)
        items = summary["categories"]
    else:
        dr = backend.get_date_range_summary(norm_start, norm_end)
        items = dr["income_breakdown"]

    return [
        {
            "category_id": item["category_id"],
            "category": item["category_name"],
            "total": float(backend.paise_to_rupees(item["amount_paise"])),
            "amount_paise": item["amount_paise"],
            "percentage": float(item["percentage"]),
            "count": item["transaction_count"],
        }
        for item in items
    ]


def get_account_summary(as_of_year: int | None = None, as_of_month: int | None = None) -> dict[str, Any]:
    """Compute overall balance and MoM balance delta via ``backend.get_dashboard_summary``."""
    today = date.today()
    ref_year, ref_month = _validate_year_month(
        as_of_year if as_of_year is not None else today.year,
        as_of_month if as_of_month is not None else today.month,
    )
    cur_ym = f"{ref_year:04d}-{ref_month:02d}"
    _, cur_end = _month_bounds(ref_year, ref_month)
    prev_year, prev_month = _shift_month(ref_year, ref_month, -1)
    _, prev_end = _month_bounds(prev_year, prev_month)

    dash = backend.get_dashboard_summary(month=cur_ym, recent_limit=1)
    cur_until = backend.get_date_range_summary("1900-01-01", cur_end)
    prev_until = backend.get_date_range_summary("1900-01-01", prev_end)

    total_income = float(backend.paise_to_rupees(dash["total_income_paise"]))
    total_expense = float(backend.paise_to_rupees(dash["total_expense_paise"]))
    balance = float(backend.paise_to_rupees(dash["available_balance_paise"]))
    cur_until_bal = float(backend.paise_to_rupees(cur_until["net_paise"]))
    prev_until_bal = float(backend.paise_to_rupees(prev_until["net_paise"]))

    balance_delta_pct = (
        round(((cur_until_bal - prev_until_bal) / abs(prev_until_bal)) * 100.0, 1)
        if prev_until_bal != 0
        else None
    )

    all_range = backend.get_date_range_summary("1900-01-01", "9999-12-31")

    return {
        "total_income": total_income,
        "total_expense": total_expense,
        "balance": balance,
        "balance_paise": dash["available_balance_paise"],
        "prev_balance": prev_until_bal,
        "balance_delta": round(cur_until_bal - prev_until_bal, 2),
        "balance_delta_pct": balance_delta_pct,
        "transaction_count": int(all_range["transaction_count"]),
        "budget_status": dash["budget_status"],
    }


def get_monthly_series(
    months: int = 6,
    end_year: int | None = None,
    end_month: int | None = None,
) -> list[dict[str, Any]]:
    """Return chronological monthly income/expense/net series via ``backend.get_spending_trends``."""
    clean_months = _validate_id(months, "Months")
    today = date.today()
    ref_year, ref_month = _validate_year_month(
        end_year if end_year is not None else today.year,
        end_month if end_month is not None else today.month,
    )
    end_ym = f"{ref_year:04d}-{ref_month:02d}"
    points = backend.get_spending_trends(months=clean_months, end_month=end_ym)

    series: list[dict[str, Any]] = []
    for pt in points:
        y_str, m_str = pt["month"].split("-")
        y, m = int(y_str), int(m_str)
        series.append(
            {
                "year": y,
                "month": m,
                "ym": pt["month"],
                "label": f"{calendar.month_abbr[m]} {y}",
                "short_label": calendar.month_abbr[m],
                "income": float(backend.paise_to_rupees(pt["income_paise"])),
                "expense": float(backend.paise_to_rupees(pt["expense_paise"])),
                "net": float(backend.paise_to_rupees(pt["net_paise"])),
                "income_paise": pt["income_paise"],
                "expense_paise": pt["expense_paise"],
                "net_paise": pt["net_paise"],
            }
        )
    return series


def get_year_monthly_series(year: int) -> list[dict[str, Any]]:
    """Return Jan-Dec monthly series for a single year via ``backend.get_spending_trends``."""
    clean_year, _ = _validate_year_month(year, 1)
    return get_monthly_series(months=12, end_year=clean_year, end_month=12)


def get_available_months() -> list[tuple[int, int]]:
    """Return distinct (year, month) tuples present in transactions plus current month."""
    today = date.today()
    months_set: set[tuple[int, int]] = {(today.year, today.month)}
    for tx in backend.get_transactions():
        ym = tx["transaction_date"][:7]
        y_str, m_str = ym.split("-")
        if y_str.isdigit() and m_str.isdigit():
            months_set.add((int(y_str), int(m_str)))
    return sorted(months_set, reverse=True)


# ---------------------------------------------------------------------------
# Per-Category Budgets (Auxiliary UI extension backed by backend expense totals)
# ---------------------------------------------------------------------------


def upsert_budget(category: str, monthly_limit: float) -> int:
    """Create or update a category's monthly budget limit."""
    clean_category = _validate_text(category, "Category", max_length=60)
    clean_limit = _validate_amount(monthly_limit, "Monthly limit")
    now_iso = datetime.now().isoformat(timespec="seconds")

    with database_transaction() as conn:
        conn.execute(
            """
            INSERT INTO category_budgets (category, monthly_limit, updated_at)
            VALUES (?, ?, ?)
            ON CONFLICT(category) DO UPDATE SET
                monthly_limit = excluded.monthly_limit,
                updated_at = excluded.updated_at;
            """,
            (clean_category, clean_limit, now_iso),
        )
        row = conn.execute(
            "SELECT id FROM category_budgets WHERE category = ?;",
            (clean_category,),
        ).fetchone()
        return int(row["id"])


def get_budgets() -> list[dict[str, Any]]:
    """Return all configured per-category budgets ordered by category."""
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT id, category, monthly_limit, updated_at FROM category_budgets ORDER BY category ASC;"
        ).fetchall()
    return [dict(row) for row in rows]


def delete_budget(budget_id: int) -> bool:
    """Delete a category budget entry by ID."""
    clean_id = _validate_id(budget_id, "Budget ID")
    with database_transaction() as conn:
        cursor = conn.execute("DELETE FROM category_budgets WHERE id = ?;", (clean_id,))
        if cursor.rowcount == 0:
            raise ValidationError(f"Budget #{clean_id} was not found.")
    return True


def get_budget_progress(year: int, month: int) -> list[dict[str, Any]]:
    """Combine configured category budgets with real expense totals from backend reports."""
    clean_year, clean_month = _validate_year_month(year, month)
    start_iso, end_iso = _month_bounds(clean_year, clean_month)
    budgets = get_budgets()
    cat_totals = {
        item["category"]: item["total"]
        for item in get_category_totals(start_iso, end_iso, "Expense")
    }

    progress: list[dict[str, Any]] = []
    for b in budgets:
        spent = round(float(cat_totals.get(b["category"], 0.0)), 2)
        limit = round(float(b["monthly_limit"]), 2)
        pct = round((spent / limit) * 100.0, 1) if limit > 0 else 0.0
        remaining = round(limit - spent, 2)
        if pct >= 100.0:
            status = "Over budget"
        elif pct >= 80.0:
            status = "Near limit"
        else:
            status = "On track"
        progress.append(
            {
                "id": b["id"],
                "category": b["category"],
                "monthly_limit": limit,
                "spent": spent,
                "remaining": remaining,
                "percent_used": pct,
                "status": status,
                "updated_at": b["updated_at"],
            }
        )
    return progress


# ---------------------------------------------------------------------------
# Bills & Subscriptions (Auxiliary UI table; payment logs via backend)
# ---------------------------------------------------------------------------


def add_bill(
    name: str,
    amount: float,
    billing_cycle: str,
    next_due_date: str | date | datetime,
    status: str = "Upcoming",
) -> int:
    """Create a recurring bill or subscription record."""
    clean_name = _validate_text(name, "Bill name")
    clean_amount = _validate_amount(amount, "Amount")
    clean_cycle = _validate_choice(billing_cycle, BILL_CYCLES, "Billing cycle")
    clean_due = _validate_iso_date(next_due_date, "Next due date")
    clean_status = _validate_choice(status, BILL_STATUSES, "Status")

    with database_transaction() as conn:
        cursor = conn.execute(
            """
            INSERT INTO bills (name, amount, billing_cycle, next_due_date, status)
            VALUES (?, ?, ?, ?, ?);
            """,
            (clean_name, clean_amount, clean_cycle, clean_due, clean_status),
        )
        return int(cursor.lastrowid)


def get_bills() -> list[dict[str, Any]]:
    """Return bills ordered by urgency and due date."""
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT id, name, amount, billing_cycle, next_due_date, status
            FROM bills
            ORDER BY
                CASE status WHEN 'Overdue' THEN 0 WHEN 'Upcoming' THEN 1 ELSE 2 END,
                next_due_date ASC,
                id DESC;
            """
        ).fetchall()
    return [dict(row) for row in rows]


def update_bill(
    bill_id: int,
    name: str,
    amount: float,
    billing_cycle: str,
    next_due_date: str | date | datetime,
    status: str,
) -> bool:
    """Update a bill record."""
    clean_id = _validate_id(bill_id, "Bill ID")
    clean_name = _validate_text(name, "Bill name")
    clean_amount = _validate_amount(amount, "Amount")
    clean_cycle = _validate_choice(billing_cycle, BILL_CYCLES, "Billing cycle")
    clean_due = _validate_iso_date(next_due_date, "Next due date")
    clean_status = _validate_choice(status, BILL_STATUSES, "Status")

    with database_transaction() as conn:
        cursor = conn.execute(
            """
            UPDATE bills
            SET name = ?, amount = ?, billing_cycle = ?, next_due_date = ?, status = ?
            WHERE id = ?;
            """,
            (clean_name, clean_amount, clean_cycle, clean_due, clean_status, clean_id),
        )
        if cursor.rowcount == 0:
            raise ValidationError(f"Bill #{clean_id} was not found.")
    return True


def mark_bill_paid(bill_id: int, record_transaction: bool = True, advance_cycle: bool = True) -> bool:
    """Mark a bill paid, advancing next_due_date and optionally logging via backend.add_transaction."""
    clean_id = _validate_id(bill_id, "Bill ID")
    with database_transaction() as conn:
        row = conn.execute(
            "SELECT id, name, amount, billing_cycle, next_due_date, status FROM bills WHERE id = ?;",
            (clean_id,),
        ).fetchone()
        if row is None:
            raise ValidationError(f"Bill #{clean_id} was not found.")

        bill_name = str(row["name"])
        bill_amount = float(row["amount"])
        due_date = date.fromisoformat(row["next_due_date"])
        cycle = row["billing_cycle"]

        if advance_cycle:
            if cycle == "Weekly":
                new_due = due_date + timedelta(days=7)
            elif cycle == "Monthly":
                new_due = _add_months(due_date, 1)
            elif cycle == "Quarterly":
                new_due = _add_months(due_date, 3)
            else:
                new_due = _add_months(due_date, 12)
            new_status = "Upcoming"
        else:
            new_due = due_date
            new_status = "Paid"

        conn.execute(
            "UPDATE bills SET next_due_date = ?, status = ? WHERE id = ?;",
            (new_due.isoformat(), new_status, clean_id),
        )

    if record_transaction:
        add_transaction(
            bill_name,
            bill_amount,
            "Bills",
            "Expense",
            date.today(),
            notes=f"Recurring {cycle.lower()} bill payment",
        )
    return True


def delete_bill(bill_id: int) -> bool:
    """Delete a bill record."""
    clean_id = _validate_id(bill_id, "Bill ID")
    with database_transaction() as conn:
        cursor = conn.execute("DELETE FROM bills WHERE id = ?;", (clean_id,))
        if cursor.rowcount == 0:
            raise ValidationError(f"Bill #{clean_id} was not found.")
    return True


# ---------------------------------------------------------------------------
# Investments (Auxiliary UI ledger; optional transaction logs via backend)
# ---------------------------------------------------------------------------


def add_investment(
    name: str,
    amount: float,
    investment_type: str,
    date: str | date | datetime,
    notes: str = "",
    record_expense: bool = False,
) -> int:
    """Record a manual investment holding, optionally logging an expense via backend."""
    clean_name = _validate_text(name, "Investment name")
    clean_amount = _validate_amount(amount, "Amount")
    clean_type = _validate_choice(investment_type, INVESTMENT_TYPES, "Investment type")
    clean_date = _validate_iso_date(date, "Date")
    clean_notes = _validate_text(notes or "", "Notes", max_length=240, allow_empty=True)

    with database_transaction() as conn:
        cursor = conn.execute(
            """
            INSERT INTO investments (name, amount, investment_type, date, notes)
            VALUES (?, ?, ?, ?, ?);
            """,
            (clean_name, clean_amount, clean_type, clean_date, clean_notes),
        )
        inv_id = int(cursor.lastrowid)

    if record_expense:
        add_transaction(
            clean_name,
            clean_amount,
            "Other Expense",
            "Expense",
            clean_date,
            notes=f"Investment allocation ({clean_type})",
        )
    return inv_id


def get_investments() -> list[dict[str, Any]]:
    """Return recorded investments newest first."""
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT id, name, amount, investment_type, date, notes
            FROM investments
            ORDER BY date DESC, id DESC;
            """
        ).fetchall()
    return [dict(row) for row in rows]


def update_investment(
    investment_id: int,
    name: str,
    amount: float,
    investment_type: str,
    date: str | date | datetime,
    notes: str = "",
) -> bool:
    """Update an existing investment entry."""
    clean_id = _validate_id(investment_id, "Investment ID")
    clean_name = _validate_text(name, "Investment name")
    clean_amount = _validate_amount(amount, "Amount")
    clean_type = _validate_choice(investment_type, INVESTMENT_TYPES, "Investment type")
    clean_date = _validate_iso_date(date, "Date")
    clean_notes = _validate_text(notes or "", "Notes", max_length=240, allow_empty=True)

    with database_transaction() as conn:
        cursor = conn.execute(
            """
            UPDATE investments
            SET name = ?, amount = ?, investment_type = ?, date = ?, notes = ?
            WHERE id = ?;
            """,
            (clean_name, clean_amount, clean_type, clean_date, clean_notes, clean_id),
        )
        if cursor.rowcount == 0:
            raise ValidationError(f"Investment #{clean_id} was not found.")
    return True


def delete_investment(investment_id: int) -> bool:
    """Delete an investment entry."""
    clean_id = _validate_id(investment_id, "Investment ID")
    with database_transaction() as conn:
        cursor = conn.execute("DELETE FROM investments WHERE id = ?;", (clean_id,))
        if cursor.rowcount == 0:
            raise ValidationError(f"Investment #{clean_id} was not found.")
    return True


def get_investments_summary() -> dict[str, Any]:
    """Return total invested amount, holding count, and type breakdown."""
    with get_connection() as conn:
        total_row = conn.execute(
            "SELECT COALESCE(SUM(amount), 0.0) AS total, COUNT(*) AS count FROM investments;"
        ).fetchone()
        breakdown_rows = conn.execute(
            """
            SELECT investment_type, ROUND(COALESCE(SUM(amount), 0.0), 2) AS total, COUNT(*) AS count
            FROM investments
            GROUP BY investment_type
            ORDER BY total DESC, investment_type ASC;
            """
        ).fetchall()
    return {
        "total": round(float(total_row["total"]), 2),
        "count": int(total_row["count"]),
        "by_type": [dict(r) for r in breakdown_rows],
    }


def get_investment_monthly_trend(months: int = 6) -> list[dict[str, Any]]:
    """Return cumulative/monthly recorded investment amounts for the last N months."""
    clean_months = _validate_id(months, "Months")
    today = date.today()
    month_keys = [_shift_month(today.year, today.month, -offset) for offset in range(clean_months - 1, -1, -1)]
    start_iso, _ = _month_bounds(*month_keys[0])
    _, end_iso = _month_bounds(*month_keys[-1])

    with get_connection() as conn:
        before_row = conn.execute(
            "SELECT COALESCE(SUM(amount), 0.0) AS total FROM investments WHERE date < ?;",
            (start_iso,),
        ).fetchone()
        rows = conn.execute(
            """
            SELECT substr(date, 1, 7) AS ym, COALESCE(SUM(amount), 0.0) AS total
            FROM investments
            WHERE date >= ? AND date <= ?
            GROUP BY ym;
            """,
            (start_iso, end_iso),
        ).fetchall()

    lookup = {r["ym"]: round(float(r["total"]), 2) for r in rows}
    running = round(float(before_row["total"]), 2)
    series: list[dict[str, Any]] = []
    for y, m in month_keys:
        ym = f"{y:04d}-{m:02d}"
        added = lookup.get(ym, 0.0)
        running = round(running + added, 2)
        series.append(
            {
                "ym": ym,
                "label": f"{calendar.month_abbr[m]} {y}",
                "added": added,
                "cumulative": running,
            }
        )
    return series


# ---------------------------------------------------------------------------
# Savings Goals
# ---------------------------------------------------------------------------


def add_goal(
    name: str,
    target_amount: float,
    current_amount: float,
    target_date: str | date | datetime,
    is_primary: bool = False,
) -> int:
    """Create a savings goal."""
    clean_name = _validate_text(name, "Goal name")
    clean_target = _validate_amount(target_amount, "Target amount")
    clean_current = _validate_amount(current_amount, "Current saved amount", allow_zero=True)
    clean_date = _validate_iso_date(target_date, "Target date")

    with database_transaction() as conn:
        existing_count = conn.execute("SELECT COUNT(*) AS cnt FROM goals;").fetchone()["cnt"]
        make_primary = 1 if (is_primary or existing_count == 0) else 0
        if make_primary:
            conn.execute("UPDATE goals SET is_primary = 0;")
        cursor = conn.execute(
            """
            INSERT INTO goals (name, target_amount, current_amount, target_date, is_primary)
            VALUES (?, ?, ?, ?, ?);
            """,
            (clean_name, clean_target, clean_current, clean_date, make_primary),
        )
        return int(cursor.lastrowid)


def get_goals() -> list[dict[str, Any]]:
    """Return all savings goals with primary goal first."""
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT id, name, target_amount, current_amount, target_date, is_primary
            FROM goals
            ORDER BY is_primary DESC, target_date ASC, id DESC;
            """
        ).fetchall()
    return [dict(row) for row in rows]


def update_goal(
    goal_id: int,
    name: str,
    target_amount: float,
    current_amount: float,
    target_date: str | date | datetime,
) -> bool:
    """Update a savings goal's details."""
    clean_id = _validate_id(goal_id, "Goal ID")
    clean_name = _validate_text(name, "Goal name")
    clean_target = _validate_amount(target_amount, "Target amount")
    clean_current = _validate_amount(current_amount, "Current saved amount", allow_zero=True)
    clean_date = _validate_iso_date(target_date, "Target date")

    with database_transaction() as conn:
        cursor = conn.execute(
            """
            UPDATE goals
            SET name = ?, target_amount = ?, current_amount = ?, target_date = ?
            WHERE id = ?;
            """,
            (clean_name, clean_target, clean_current, clean_date, clean_id),
        )
        if cursor.rowcount == 0:
            raise ValidationError(f"Goal #{clean_id} was not found.")
    return True


def contribute_to_goal(goal_id: int, delta_amount: float) -> bool:
    """Add a contribution to a savings goal's current amount."""
    clean_id = _validate_id(goal_id, "Goal ID")
    clean_delta = _validate_amount(delta_amount, "Contribution amount")
    with database_transaction() as conn:
        cursor = conn.execute(
            "UPDATE goals SET current_amount = ROUND(current_amount + ?, 2) WHERE id = ?;",
            (clean_delta, clean_id),
        )
        if cursor.rowcount == 0:
            raise ValidationError(f"Goal #{clean_id} was not found.")
    return True


def set_primary_goal(goal_id: int) -> bool:
    """Mark one goal as primary for the Dashboard summary card."""
    clean_id = _validate_id(goal_id, "Goal ID")
    with database_transaction() as conn:
        row = conn.execute("SELECT id FROM goals WHERE id = ?;", (clean_id,)).fetchone()
        if row is None:
            raise ValidationError(f"Goal #{clean_id} was not found.")
        conn.execute("UPDATE goals SET is_primary = 0;")
        conn.execute("UPDATE goals SET is_primary = 1 WHERE id = ?;", (clean_id,))
    return True


def delete_goal(goal_id: int) -> bool:
    """Delete a savings goal and promote the next goal if primary was removed."""
    clean_id = _validate_id(goal_id, "Goal ID")
    with database_transaction() as conn:
        row = conn.execute("SELECT is_primary FROM goals WHERE id = ?;", (clean_id,)).fetchone()
        if row is None:
            raise ValidationError(f"Goal #{clean_id} was not found.")
        was_primary = bool(row["is_primary"])
        conn.execute("DELETE FROM goals WHERE id = ?;", (clean_id,))
        if was_primary:
            next_row = conn.execute(
                "SELECT id FROM goals ORDER BY target_date ASC, id DESC LIMIT 1;"
            ).fetchone()
            if next_row is not None:
                conn.execute("UPDATE goals SET is_primary = 1 WHERE id = ?;", (next_row["id"],))
    return True


# ---------------------------------------------------------------------------
# Payment Cards (Metadata only — never full numbers, CVVs, or PINs)
# ---------------------------------------------------------------------------


def add_card(
    nickname: str,
    issuer: str,
    network: str,
    card_type: str,
    last4: str,
    monthly_limit: float = 0.0,
) -> int:
    """Store safe non-sensitive card metadata (last 4 digits only)."""
    clean_nick = _validate_text(nickname, "Card nickname", max_length=60)
    clean_issuer = _validate_text(issuer, "Bank / issuer", max_length=60)
    _assert_no_sensitive_card_data(clean_nick, "Card nickname")
    _assert_no_sensitive_card_data(clean_issuer, "Bank / issuer")
    clean_network = _validate_choice(network, CARD_NETWORKS, "Network")
    clean_type = _validate_choice(card_type, CARD_TYPES, "Card type")

    if not isinstance(last4, str) or not re.fullmatch(r"\d{4}", last4.strip()):
        raise ValidationError("Last 4 digits must be exactly 4 numeric digits (0-9).")
    clean_last4 = last4.strip()
    clean_limit = _validate_amount(monthly_limit, "Monthly limit", allow_zero=True)

    with database_transaction() as conn:
        cursor = conn.execute(
            """
            INSERT INTO cards (nickname, issuer, network, card_type, last4, monthly_limit)
            VALUES (?, ?, ?, ?, ?, ?);
            """,
            (clean_nick, clean_issuer, clean_network, clean_type, clean_last4, clean_limit),
        )
        return int(cursor.lastrowid)


def get_cards() -> list[dict[str, Any]]:
    """Return stored safe card metadata entries."""
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT id, nickname, issuer, network, card_type, last4, monthly_limit FROM cards ORDER BY id DESC;"
        ).fetchall()
    return [dict(row) for row in rows]


def update_card(
    card_id: int,
    nickname: str,
    issuer: str,
    network: str,
    card_type: str,
    last4: str,
    monthly_limit: float = 0.0,
) -> bool:
    """Update safe card metadata."""
    clean_id = _validate_id(card_id, "Card ID")
    clean_nick = _validate_text(nickname, "Card nickname", max_length=60)
    clean_issuer = _validate_text(issuer, "Bank / issuer", max_length=60)
    _assert_no_sensitive_card_data(clean_nick, "Card nickname")
    _assert_no_sensitive_card_data(clean_issuer, "Bank / issuer")
    clean_network = _validate_choice(network, CARD_NETWORKS, "Network")
    clean_type = _validate_choice(card_type, CARD_TYPES, "Card type")

    if not isinstance(last4, str) or not re.fullmatch(r"\d{4}", last4.strip()):
        raise ValidationError("Last 4 digits must be exactly 4 numeric digits (0-9).")
    clean_last4 = last4.strip()
    clean_limit = _validate_amount(monthly_limit, "Monthly limit", allow_zero=True)

    with database_transaction() as conn:
        cursor = conn.execute(
            """
            UPDATE cards
            SET nickname = ?, issuer = ?, network = ?, card_type = ?, last4 = ?, monthly_limit = ?
            WHERE id = ?;
            """,
            (clean_nick, clean_issuer, clean_network, clean_type, clean_last4, clean_limit, clean_id),
        )
        if cursor.rowcount == 0:
            raise ValidationError(f"Card #{clean_id} was not found.")
    return True


def delete_card(card_id: int) -> bool:
    """Delete a card entry."""
    clean_id = _validate_id(card_id, "Card ID")
    with database_transaction() as conn:
        cursor = conn.execute("DELETE FROM cards WHERE id = ?;", (clean_id,))
        if cursor.rowcount == 0:
            raise ValidationError(f"Card #{clean_id} was not found.")
    return True


# ---------------------------------------------------------------------------
# Settings & Demo Data Utilities
# ---------------------------------------------------------------------------


def get_setting(key: str, default: str = "") -> str:
    """Fetch a setting value by key."""
    with get_connection() as conn:
        row = conn.execute("SELECT value FROM settings WHERE key = ?;", (key,)).fetchone()
    return str(row["value"]) if row is not None else default


def set_setting(key: str, value: str) -> None:
    """Validate and save a setting value."""
    clean_key = _validate_text(key, "Setting key", max_length=60)
    if clean_key == "currency":
        clean_val = _validate_choice(value, SUPPORTED_CURRENCIES, "Currency")
    elif clean_key == "display_name":
        clean_val = _validate_text(value, "Display name", max_length=50, allow_empty=True)
    else:
        clean_val = _validate_text(str(value), clean_key, max_length=120, allow_empty=True)

    with database_transaction() as conn:
        conn.execute(
            """
            INSERT INTO settings (key, value) VALUES (?, ?)
            ON CONFLICT(key) DO UPDATE SET value = excluded.value;
            """,
            (clean_key, clean_val),
        )


def get_all_settings() -> dict[str, str]:
    """Return all user settings as a dictionary."""
    with get_connection() as conn:
        rows = conn.execute("SELECT key, value FROM settings;").fetchall()
    result = {"display_name": "", "currency": "INR", "demo_loaded": "0"}
    for row in rows:
        result[row["key"]] = row["value"]
    return result


def has_any_data() -> bool:
    """Return True if any user records exist across transactions, budgets, or auxiliary tables."""
    with get_connection() as conn:
        for table in ("transactions", "budgets", "category_budgets", "bills", "investments", "goals", "cards"):
            cnt = conn.execute(f"SELECT COUNT(*) AS cnt FROM {table};").fetchone()["cnt"]
            if cnt > 0:
                return True
    return False


def clear_all_data() -> None:
    """Clear all user financial records while keeping default categories and preferences."""
    with database_transaction() as conn:
        for table in ("transactions", "budgets", "category_budgets", "bills", "investments", "goals", "cards"):
            conn.execute(f"DELETE FROM {table};")
        conn.execute("DELETE FROM categories WHERE is_default = 0;")
        conn.execute("UPDATE settings SET value = '0' WHERE key = 'demo_loaded';")


def load_demo_data() -> None:
    """Populate realistic sample Indian personal finance records via backend services."""
    today = date.today()

    def month_day(months_back: int, day_num: int) -> str:
        y, m = _shift_month(today.year, today.month, -months_back)
        clamped_day = min(day_num, calendar.monthrange(y, m)[1])
        if y == today.year and m == today.month:
            clamped_day = min(clamped_day, today.day)
        return date(y, m, clamped_day).isoformat()

    clear_all_data()

    demo_transactions = [
        # Current month
        ("Monthly Salary Credit", "92000.00", "Salary", "Income", month_day(0, 1), "Primary employer"),
        ("Freelance UI Consultation", "18500.00", "Freelance", "Income", month_day(0, 12), "Design audit"),
        ("Apartment Rent & Maintenance", "18500.00", "Rent", "Expense", month_day(0, 2), "Monthly housing"),
        ("Nifty 50 Index SIP", "12000.00", "Other Expense", "Expense", month_day(0, 5), "Monthly SIP debit"),
        ("BigBasket Weekly Groceries", "4680.00", "Food", "Expense", month_day(0, 7), "Fresh produce & staples"),
        ("Electricity & Fiber Broadband", "2740.00", "Bills", "Expense", month_day(0, 9), "Monthly utilities"),
        ("Metro & Cab Commute", "2150.00", "Transportation", "Expense", month_day(0, 14), "Daily transit"),
        ("Winter Apparel & Sneakers", "5890.00", "Shopping", "Expense", month_day(0, 16), "Seasonal shopping"),
        ("Fresh Market & Cafe", "2433.00", "Food", "Expense", month_day(0, 20), "Coffee & pantry"),
        ("Cloud & Streaming Subscriptions", "1299.00", "Entertainment", "Expense", month_day(0, 22), "Digital subscriptions"),
        ("Pharmacy & Health Supplies", "1420.00", "Healthcare", "Expense", month_day(0, 25), "Routine medicines"),
        # Previous month
        ("Monthly Salary Credit", "92000.00", "Salary", "Income", month_day(1, 1), "Primary employer"),
        ("Apartment Rent & Maintenance", "18500.00", "Rent", "Expense", month_day(1, 2), "Monthly housing"),
        ("Nifty 50 Index SIP", "12000.00", "Other Expense", "Expense", month_day(1, 5), "Monthly SIP debit"),
        ("Supermarket Monthly Stockup", "6420.00", "Food", "Expense", month_day(1, 8), "Monthly groceries"),
        ("Weekend Jaipur Train & Stay", "8950.00", "Transportation", "Expense", month_day(1, 14), "Short trip"),
        ("Electricity & Mobile Postpaid", "2890.00", "Bills", "Expense", month_day(1, 18), "Monthly utilities"),
        ("Desk Lamp & Stationery", "2640.00", "Shopping", "Expense", month_day(1, 21), "Workspace"),
        ("Dinner with Friends", "2180.00", "Food", "Expense", month_day(1, 26), "Dining out"),
        # 2 months back
        ("Monthly Salary Credit", "88000.00", "Salary", "Income", month_day(2, 1), None),
        ("Dividend Payout", "3400.00", "Investment", "Income", month_day(2, 18), "Quarterly dividend"),
        ("Apartment Rent & Maintenance", "18500.00", "Rent", "Expense", month_day(2, 2), None),
        ("Nifty 50 Index SIP", "10000.00", "Other Expense", "Expense", month_day(2, 5), None),
        ("Groceries & Dairy", "5840.00", "Food", "Expense", month_day(2, 11), None),
        ("Running Shoes & Backpack", "7450.00", "Shopping", "Expense", month_day(2, 15), None),
        ("Intercity Cab & Fuel", "3220.00", "Transportation", "Expense", month_day(2, 22), None),
        ("Utility Bills Bundle", "2410.00", "Bills", "Expense", month_day(2, 24), None),
        # 3 months back
        ("Monthly Salary Credit", "88000.00", "Salary", "Income", month_day(3, 1), None),
        ("Apartment Rent & Maintenance", "18500.00", "Rent", "Expense", month_day(3, 2), None),
        ("Nifty 50 Index SIP", "10000.00", "Other Expense", "Expense", month_day(3, 5), None),
        ("Flight Booking - Bengaluru", "9800.00", "Transportation", "Expense", month_day(3, 10), None),
        ("Groceries & Organic Produce", "5310.00", "Food", "Expense", month_day(3, 13), None),
        ("Home Kitchen Appliances", "6900.00", "Shopping", "Expense", month_day(3, 19), None),
        ("Online Course Subscription", "2300.00", "Education", "Expense", month_day(3, 25), None),
        # 4 months back
        ("Monthly Salary Credit", "88000.00", "Salary", "Income", month_day(4, 1), None),
        ("Apartment Rent & Maintenance", "18500.00", "Rent", "Expense", month_day(4, 2), None),
        ("Nifty 50 Index SIP", "10000.00", "Other Expense", "Expense", month_day(4, 5), None),
        ("Groceries & Meals", "6120.00", "Food", "Expense", month_day(4, 12), None),
        ("Electricity & Internet", "2680.00", "Bills", "Expense", month_day(4, 17), None),
        ("Books & Electronics", "4350.00", "Shopping", "Expense", month_day(4, 23), None),
        ("Local Transit", "1890.00", "Transportation", "Expense", month_day(4, 27), None),
        # 5 months back
        ("Monthly Salary Credit", "85000.00", "Salary", "Income", month_day(5, 1), None),
        ("Apartment Rent & Maintenance", "18500.00", "Rent", "Expense", month_day(5, 2), None),
        ("PPF & Mutual Fund Contribution", "15000.00", "Other Expense", "Expense", month_day(5, 6), None),
        ("Groceries & Pantry", "5600.00", "Food", "Expense", month_day(5, 10), None),
        ("Monsoon Wardrobe Refresh", "5200.00", "Shopping", "Expense", month_day(5, 16), None),
        ("Cab & Train Pass", "2750.00", "Transportation", "Expense", month_day(5, 21), None),
        ("Health Checkup", "3100.00", "Healthcare", "Expense", month_day(5, 26), None),
    ]

    for title, amt, cat_name, tx_type, tx_date, notes in demo_transactions:
        add_transaction(title, amt, cat_name, tx_type, tx_date, notes=notes)

    # Overall monthly budget via backend budget_service
    cur_ym = f"{today.year:04d}-{today.month:02d}"
    backend.set_monthly_budget(cur_ym, Decimal("55000.00"))

    with database_transaction() as conn:
        now_iso = datetime.now().isoformat(timespec="seconds")
        demo_cat_budgets = [
            ("Food", 9000.00, now_iso),
            ("Rent", 19000.00, now_iso),
            ("Bills", 4000.00, now_iso),
            ("Shopping", 6500.00, now_iso),
            ("Transportation", 5000.00, now_iso),
            ("Entertainment", 2000.00, now_iso),
        ]
        conn.executemany(
            "INSERT INTO category_budgets (category, monthly_limit, updated_at) VALUES (?, ?, ?);",
            demo_cat_budgets,
        )

        demo_bills = [
            ("Apartment Rent", 18500.00, "Monthly", (today + timedelta(days=4)).isoformat(), "Upcoming"),
            ("Airtel Fiber Broadband", 999.00, "Monthly", (today + timedelta(days=9)).isoformat(), "Upcoming"),
            ("BESCOM Electricity", 1740.00, "Monthly", (today + timedelta(days=14)).isoformat(), "Upcoming"),
            ("Spotify & Cloud Storage", 649.00, "Monthly", (today - timedelta(days=2)).isoformat(), "Overdue"),
            ("Annual Term Insurance", 14200.00, "Yearly", (today + timedelta(days=45)).isoformat(), "Upcoming"),
        ]
        conn.executemany(
            "INSERT INTO bills (name, amount, billing_cycle, next_due_date, status) VALUES (?, ?, ?, ?, ?);",
            demo_bills,
        )

        demo_investments = [
            ("Nifty 50 Index Direct SIP", 72000.00, "Mutual Fund", month_day(0, 5), "Monthly automated SIP"),
            ("Public Provident Fund (PPF)", 48000.00, "PPF / NPS", month_day(2, 10), "Long-term tax saving"),
            ("Sovereign Gold Bond", 28500.00, "Gold", month_day(3, 18), "Tranche holding"),
            ("Bluechip Equity Portfolio", 36000.00, "Equity", month_day(1, 12), "Large-cap direct stocks"),
            ("Emergency Liquid FD", 50000.00, "Fixed Deposit", month_day(4, 3), "6-month sweep FD"),
        ]
        conn.executemany(
            "INSERT INTO investments (name, amount, investment_type, date, notes) VALUES (?, ?, ?, ?, ?);",
            demo_investments,
        )

        demo_goals = [
            ("Emergency Reserve Fund", 250000.00, 175000.00, (today + timedelta(days=180)).isoformat(), 1),
            ("Kerala Monsoon Trip", 45000.00, 28500.00, (today + timedelta(days=95)).isoformat(), 0),
            ("Laptop Upgrade Fund", 110000.00, 42000.00, (today + timedelta(days=240)).isoformat(), 0),
        ]
        conn.executemany(
            "INSERT INTO goals (name, target_amount, current_amount, target_date, is_primary) VALUES (?, ?, ?, ?, ?);",
            demo_goals,
        )

        demo_cards = [
            ("Everyday Rewards", "HDFC Bank", "Visa", "Credit", "4821", 45000.00),
            ("Salary Account Debit", "ICICI Bank", "RuPay", "Debit", "9104", 30000.00),
        ]
        conn.executemany(
            "INSERT INTO cards (nickname, issuer, network, card_type, last4, monthly_limit) VALUES (?, ?, ?, ?, ?, ?);",
            demo_cards,
        )

        cur_name = conn.execute("SELECT value FROM settings WHERE key = 'display_name';").fetchone()
        if cur_name is None or not str(cur_name["value"]).strip():
            conn.execute(
                """
                INSERT INTO settings (key, value) VALUES ('display_name', 'Siddhika')
                ON CONFLICT(key) DO UPDATE SET value = 'Siddhika';
                """
            )
        conn.execute(
            """
            INSERT INTO settings (key, value) VALUES ('demo_loaded', '1')
            ON CONFLICT(key) DO UPDATE SET value = '1';
            """
        )
