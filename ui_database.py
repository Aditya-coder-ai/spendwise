"""SQLite persistence and validated data access layer for SpendWise."""

from __future__ import annotations

import calendar
from contextlib import contextmanager
from datetime import date, datetime, timedelta
import math
import os
from pathlib import Path
import re
import sqlite3
from typing import Any, Iterator

BASE_DIR = Path(__file__).resolve().parent
DEFAULT_DB_PATH = BASE_DIR / "spendwise.db"

CATEGORIES: tuple[str, ...] = (
    "Food & Grocery",
    "Investment",
    "Shopping",
    "Travelling",
    "Miscellaneous",
    "Bills & Subscription",
)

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

_CARD_NUMBER_PATTERN = re.compile(r"(?:\d[\s-]?){12,}")
_SENSITIVE_LABEL_PATTERN = re.compile(r"\b(?:cvv|cvc|pin)\b\s*[:#-]?\s*\d{3,6}", re.IGNORECASE)


class ValidationError(ValueError):
    """Raised when user or caller input violates SpendWise data constraints."""


def get_db_path() -> Path:
    """Return the active SQLite database path (overrideable via SPENDWISE_DB_PATH)."""
    env_path = os.environ.get("SPENDWISE_DB_PATH", "").strip()
    return Path(env_path) if env_path else DEFAULT_DB_PATH


@contextmanager
def get_connection() -> Iterator[sqlite3.Connection]:
    """Yield a configured SQLite connection that commits or rolls back safely."""
    db_path = get_db_path()
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), detect_types=sqlite3.PARSE_DECLTYPES)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA foreign_keys = ON;")
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Validation helpers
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
    if isinstance(year, bool) or not isinstance(year, int) or not (1900 <= year <= 2100):
        raise ValidationError("Year must be an integer between 1900 and 2100.")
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


# ---------------------------------------------------------------------------
# Schema initialization
# ---------------------------------------------------------------------------


def create_tables() -> None:
    """Create all SpendWise SQLite tables and indexes if they do not exist."""
    category_sql = ", ".join(f"'{cat}'" for cat in CATEGORIES)
    with get_connection() as conn:
        conn.execute(
            f"""
            CREATE TABLE IF NOT EXISTS transactions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                amount REAL NOT NULL CHECK(amount > 0),
                category TEXT NOT NULL CHECK(category IN ({category_sql})),
                transaction_type TEXT NOT NULL CHECK(transaction_type IN ('Income', 'Expense')),
                date TEXT NOT NULL
            );
            """
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_transactions_date ON transactions(date DESC, id DESC);"
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_transactions_cat_type ON transactions(category, transaction_type);"
        )

        conn.execute(
            f"""
            CREATE TABLE IF NOT EXISTS budgets (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                category TEXT NOT NULL UNIQUE CHECK(category IN ({category_sql})),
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

        conn.execute(
            "INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?);",
            ("display_name", ""),
        )
        conn.execute(
            "INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?);",
            ("currency", "INR"),
        )
        conn.execute(
            "INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?);",
            ("demo_loaded", "0"),
        )


# ---------------------------------------------------------------------------
# Required Transaction Data Contract
# ---------------------------------------------------------------------------


def add_transaction(
    title: str,
    amount: float,
    category: str,
    transaction_type: str,
    date: str | date | datetime,
) -> int:
    """Validate and insert a transaction record, returning its new integer ID."""
    clean_title = _validate_text(title, "Title")
    clean_amount = _validate_amount(amount, "Amount")
    clean_category = _validate_choice(category, CATEGORIES, "Category")
    clean_type = _validate_choice(transaction_type, TRANSACTION_TYPES, "Transaction type")
    clean_date = _validate_iso_date(date, "Date")

    with get_connection() as conn:
        cursor = conn.execute(
            """
            INSERT INTO transactions (title, amount, category, transaction_type, date)
            VALUES (?, ?, ?, ?, ?);
            """,
            (clean_title, clean_amount, clean_category, clean_type, clean_date),
        )
        return int(cursor.lastrowid)


def get_transactions(
    search: str | None = None,
    category: str | None = None,
    transaction_type: str | None = None,
    start_date: str | date | datetime | None = None,
    end_date: str | date | datetime | None = None,
    limit: int | None = None,
) -> list[dict[str, Any]]:
    """Return transactions newest first, with optional parameterized filtering."""
    clauses: list[str] = []
    params: list[Any] = []

    if search is not None and str(search).strip():
        term = f"%{str(search).strip()}%"
        clauses.append("(title LIKE ? OR category LIKE ?)")
        params.extend([term, term])

    if category is not None and category != "All":
        clean_cat = _validate_choice(category, CATEGORIES, "Category")
        clauses.append("category = ?")
        params.append(clean_cat)

    if transaction_type is not None and transaction_type != "All":
        clean_type = _validate_choice(transaction_type, TRANSACTION_TYPES, "Transaction type")
        clauses.append("transaction_type = ?")
        params.append(clean_type)

    if start_date is not None:
        clean_start = _validate_iso_date(start_date, "Start date")
        clauses.append("date >= ?")
        params.append(clean_start)

    if end_date is not None:
        clean_end = _validate_iso_date(end_date, "End date")
        clauses.append("date <= ?")
        params.append(clean_end)

    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    limit_sql = ""
    if limit is not None:
        clean_limit = _validate_id(limit, "Limit")
        limit_sql = " LIMIT ?"
        params.append(clean_limit)

    query = (
        "SELECT id, title, amount, category, transaction_type, date "
        f"FROM transactions {where_sql} "
        "ORDER BY date DESC, id DESC"
        f"{limit_sql};"
    )
    with get_connection() as conn:
        rows = conn.execute(query, params).fetchall()
    return [dict(row) for row in rows]


def update_transaction(
    transaction_id: int,
    title: str,
    amount: float,
    category: str,
    transaction_type: str,
    date: str | date | datetime,
) -> bool:
    """Validate and update an existing transaction record."""
    clean_id = _validate_id(transaction_id, "Transaction ID")
    clean_title = _validate_text(title, "Title")
    clean_amount = _validate_amount(amount, "Amount")
    clean_category = _validate_choice(category, CATEGORIES, "Category")
    clean_type = _validate_choice(transaction_type, TRANSACTION_TYPES, "Transaction type")
    clean_date = _validate_iso_date(date, "Date")

    with get_connection() as conn:
        cursor = conn.execute(
            """
            UPDATE transactions
            SET title = ?, amount = ?, category = ?, transaction_type = ?, date = ?
            WHERE id = ?;
            """,
            (clean_title, clean_amount, clean_category, clean_type, clean_date, clean_id),
        )
        if cursor.rowcount == 0:
            raise ValidationError(f"Transaction #{clean_id} was not found.")
    return True


def delete_transaction(transaction_id: int) -> bool:
    """Delete a transaction by ID, returning True if deleted."""
    clean_id = _validate_id(transaction_id, "Transaction ID")
    with get_connection() as conn:
        cursor = conn.execute("DELETE FROM transactions WHERE id = ?;", (clean_id,))
        if cursor.rowcount == 0:
            raise ValidationError(f"Transaction #{clean_id} was not found.")
    return True


def get_monthly_summary(year: int, month: int) -> dict[str, Any]:
    """Return income, expense, net savings, and MoM deltas for a given (year, month)."""
    clean_year, clean_month = _validate_year_month(year, month)
    cur_start, cur_end = _month_bounds(clean_year, clean_month)
    prev_year, prev_month = _shift_month(clean_year, clean_month, -1)
    prev_start, prev_end = _month_bounds(prev_year, prev_month)

    sql = """
        SELECT
            COALESCE(SUM(CASE WHEN transaction_type = 'Income' THEN amount ELSE 0 END), 0.0) AS total_income,
            COALESCE(SUM(CASE WHEN transaction_type = 'Expense' THEN amount ELSE 0 END), 0.0) AS total_expense,
            COUNT(*) AS tx_count
        FROM transactions
        WHERE date >= ? AND date <= ?;
    """
    with get_connection() as conn:
        cur_row = conn.execute(sql, (cur_start, cur_end)).fetchone()
        prev_row = conn.execute(sql, (prev_start, prev_end)).fetchone()

    cur_income = round(float(cur_row["total_income"]), 2)
    cur_expense = round(float(cur_row["total_expense"]), 2)
    prev_income = round(float(prev_row["total_income"]), 2)
    prev_expense = round(float(prev_row["total_expense"]), 2)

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
        "total_income": cur_income,
        "total_expense": cur_expense,
        "net_savings": round(cur_income - cur_expense, 2),
        "transaction_count": int(cur_row["tx_count"]),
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
    """Return category totals sorted highest first for the requested date window."""
    clean_type = _validate_choice(transaction_type, TRANSACTION_TYPES, "Transaction type")
    clauses = ["transaction_type = ?"]
    params: list[Any] = [clean_type]

    clean_start = None
    clean_end = None
    if start_date is not None:
        clean_start = _validate_iso_date(start_date, "Start date")
        clauses.append("date >= ?")
        params.append(clean_start)
    if end_date is not None:
        clean_end = _validate_iso_date(end_date, "End date")
        clauses.append("date <= ?")
        params.append(clean_end)
    if clean_start and clean_end and clean_start > clean_end:
        raise ValidationError("Start date cannot be after end date.")

    query = f"""
        SELECT category, ROUND(COALESCE(SUM(amount), 0.0), 2) AS total, COUNT(*) AS count
        FROM transactions
        WHERE {' AND '.join(clauses)}
        GROUP BY category
        ORDER BY total DESC, category ASC;
    """
    with get_connection() as conn:
        rows = conn.execute(query, params).fetchall()
    return [
        {"category": row["category"], "total": float(row["total"]), "count": int(row["count"])}
        for row in rows
    ]


# ---------------------------------------------------------------------------
# Aggregate Dashboard & Analytics Queries
# ---------------------------------------------------------------------------


def get_account_summary(as_of_year: int | None = None, as_of_month: int | None = None) -> dict[str, Any]:
    """Compute overall balance from real transactions and MoM net change."""
    today = date.today()
    ref_year, ref_month = _validate_year_month(
        as_of_year if as_of_year is not None else today.year,
        as_of_month if as_of_month is not None else today.month,
    )
    _, cur_end = _month_bounds(ref_year, ref_month)
    prev_year, prev_month = _shift_month(ref_year, ref_month, -1)
    _, prev_end = _month_bounds(prev_year, prev_month)

    sql_all = """
        SELECT
            COALESCE(SUM(CASE WHEN transaction_type = 'Income' THEN amount ELSE 0 END), 0.0) AS total_income,
            COALESCE(SUM(CASE WHEN transaction_type = 'Expense' THEN amount ELSE 0 END), 0.0) AS total_expense,
            COUNT(*) AS tx_count
        FROM transactions;
    """
    sql_until = """
        SELECT
            COALESCE(SUM(CASE WHEN transaction_type = 'Income' THEN amount ELSE -amount END), 0.0) AS bal
        FROM transactions
        WHERE date <= ?;
    """
    with get_connection() as conn:
        all_row = conn.execute(sql_all).fetchone()
        cur_until_row = conn.execute(sql_until, (cur_end,)).fetchone()
        prev_until_row = conn.execute(sql_until, (prev_end,)).fetchone()

    total_income = round(float(all_row["total_income"]), 2)
    total_expense = round(float(all_row["total_expense"]), 2)
    balance = round(total_income - total_expense, 2)
    cur_until_bal = round(float(cur_until_row["bal"]), 2)
    prev_until_bal = round(float(prev_until_row["bal"]), 2)

    balance_delta_pct = (
        round(((cur_until_bal - prev_until_bal) / abs(prev_until_bal)) * 100.0, 1)
        if prev_until_bal != 0
        else None
    )

    return {
        "total_income": total_income,
        "total_expense": total_expense,
        "balance": balance,
        "prev_balance": prev_until_bal,
        "balance_delta": round(cur_until_bal - prev_until_bal, 2),
        "balance_delta_pct": balance_delta_pct,
        "transaction_count": int(all_row["tx_count"]),
    }


def get_monthly_series(
    months: int = 6,
    end_year: int | None = None,
    end_month: int | None = None,
) -> list[dict[str, Any]]:
    """Return chronological income/expense/net series for the last N months."""
    clean_months = _validate_id(months, "Months")
    today = date.today()
    ref_year, ref_month = _validate_year_month(
        end_year if end_year is not None else today.year,
        end_month if end_month is not None else today.month,
    )

    month_keys = [_shift_month(ref_year, ref_month, -offset) for offset in range(clean_months - 1, -1, -1)]
    start_iso, _ = _month_bounds(*month_keys[0])
    _, end_iso = _month_bounds(*month_keys[-1])

    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT
                substr(date, 1, 7) AS ym,
                COALESCE(SUM(CASE WHEN transaction_type = 'Income' THEN amount ELSE 0 END), 0.0) AS income,
                COALESCE(SUM(CASE WHEN transaction_type = 'Expense' THEN amount ELSE 0 END), 0.0) AS expense
            FROM transactions
            WHERE date >= ? AND date <= ?
            GROUP BY ym;
            """,
            (start_iso, end_iso),
        ).fetchall()

    lookup = {row["ym"]: (round(float(row["income"]), 2), round(float(row["expense"]), 2)) for row in rows}
    series: list[dict[str, Any]] = []
    for y, m in month_keys:
        ym = f"{y:04d}-{m:02d}"
        income, expense = lookup.get(ym, (0.0, 0.0))
        series.append(
            {
                "year": y,
                "month": m,
                "ym": ym,
                "label": f"{calendar.month_abbr[m]} {y}",
                "short_label": calendar.month_abbr[m],
                "income": income,
                "expense": expense,
                "net": round(income - expense, 2),
            }
        )
    return series


def get_year_monthly_series(year: int) -> list[dict[str, Any]]:
    """Return Jan-Dec monthly income/expense/net series for a single calendar year."""
    clean_year, _ = _validate_year_month(year, 1)
    return get_monthly_series(months=12, end_year=clean_year, end_month=12)


def get_available_months() -> list[tuple[int, int]]:
    """Return distinct (year, month) tuples present in transactions plus current month."""
    today = date.today()
    months_set: set[tuple[int, int]] = {(today.year, today.month)}
    with get_connection() as conn:
        rows = conn.execute("SELECT DISTINCT substr(date, 1, 7) AS ym FROM transactions;").fetchall()
    for row in rows:
        ym = row["ym"]
        if ym and len(ym) == 7 and ym[4] == "-":
            y_str, m_str = ym.split("-")
            if y_str.isdigit() and m_str.isdigit():
                months_set.add((int(y_str), int(m_str)))
    return sorted(months_set, reverse=True)


# ---------------------------------------------------------------------------
# Budgets
# ---------------------------------------------------------------------------


def upsert_budget(category: str, monthly_limit: float) -> int:
    """Create or update a category's monthly budget limit."""
    clean_category = _validate_choice(category, CATEGORIES, "Category")
    clean_limit = _validate_amount(monthly_limit, "Monthly limit")
    now_iso = datetime.now().isoformat(timespec="seconds")

    with get_connection() as conn:
        conn.execute(
            """
            INSERT INTO budgets (category, monthly_limit, updated_at)
            VALUES (?, ?, ?)
            ON CONFLICT(category) DO UPDATE SET
                monthly_limit = excluded.monthly_limit,
                updated_at = excluded.updated_at;
            """,
            (clean_category, clean_limit, now_iso),
        )
        row = conn.execute("SELECT id FROM budgets WHERE category = ?;", (clean_category,)).fetchone()
        return int(row["id"])


def get_budgets() -> list[dict[str, Any]]:
    """Return all configured category budgets ordered by category."""
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT id, category, monthly_limit, updated_at FROM budgets ORDER BY category ASC;"
        ).fetchall()
    return [dict(row) for row in rows]


def delete_budget(budget_id: int) -> bool:
    """Delete a budget entry by ID."""
    clean_id = _validate_id(budget_id, "Budget ID")
    with get_connection() as conn:
        cursor = conn.execute("DELETE FROM budgets WHERE id = ?;", (clean_id,))
        if cursor.rowcount == 0:
            raise ValidationError(f"Budget #{clean_id} was not found.")
    return True


def get_budget_progress(year: int, month: int) -> list[dict[str, Any]]:
    """Combine configured category budgets with actual expense totals for (year, month)."""
    clean_year, clean_month = _validate_year_month(year, month)
    start_iso, end_iso = _month_bounds(clean_year, clean_month)
    budgets = get_budgets()
    cat_totals = {item["category"]: item["total"] for item in get_category_totals(start_iso, end_iso, "Expense")}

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
# Bills & Subscriptions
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

    with get_connection() as conn:
        cursor = conn.execute(
            """
            INSERT INTO bills (name, amount, billing_cycle, next_due_date, status)
            VALUES (?, ?, ?, ?, ?);
            """,
            (clean_name, clean_amount, clean_cycle, clean_due, clean_status),
        )
        return int(cursor.lastrowid)


def get_bills() -> list[dict[str, Any]]:
    """Return bills ordered by due date ascending."""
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

    with get_connection() as conn:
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
    """Mark a bill paid, optionally log an expense transaction and advance next_due_date."""
    clean_id = _validate_id(bill_id, "Bill ID")
    with get_connection() as conn:
        row = conn.execute(
            "SELECT id, name, amount, billing_cycle, next_due_date, status FROM bills WHERE id = ?;",
            (clean_id,),
        ).fetchone()
        if row is None:
            raise ValidationError(f"Bill #{clean_id} was not found.")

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
            conn.execute(
                """
                INSERT INTO transactions (title, amount, category, transaction_type, date)
                VALUES (?, ?, ?, 'Expense', ?);
                """,
                (row["name"], round(float(row["amount"]), 2), "Bills & Subscription", date.today().isoformat()),
            )
    return True


def delete_bill(bill_id: int) -> bool:
    """Delete a bill record."""
    clean_id = _validate_id(bill_id, "Bill ID")
    with get_connection() as conn:
        cursor = conn.execute("DELETE FROM bills WHERE id = ?;", (clean_id,))
        if cursor.rowcount == 0:
            raise ValidationError(f"Bill #{clean_id} was not found.")
    return True


# ---------------------------------------------------------------------------
# Investments
# ---------------------------------------------------------------------------


def add_investment(
    name: str,
    amount: float,
    investment_type: str,
    date: str | date | datetime,
    notes: str = "",
    record_expense: bool = False,
) -> int:
    """Record a manual investment holding, optionally logging an Investment expense."""
    clean_name = _validate_text(name, "Investment name")
    clean_amount = _validate_amount(amount, "Amount")
    clean_type = _validate_choice(investment_type, INVESTMENT_TYPES, "Investment type")
    clean_date = _validate_iso_date(date, "Date")
    clean_notes = _validate_text(notes or "", "Notes", max_length=240, allow_empty=True)

    with get_connection() as conn:
        cursor = conn.execute(
            """
            INSERT INTO investments (name, amount, investment_type, date, notes)
            VALUES (?, ?, ?, ?, ?);
            """,
            (clean_name, clean_amount, clean_type, clean_date, clean_notes),
        )
        inv_id = int(cursor.lastrowid)
        if record_expense:
            conn.execute(
                """
                INSERT INTO transactions (title, amount, category, transaction_type, date)
                VALUES (?, ?, 'Investment', 'Expense', ?);
                """,
                (clean_name, clean_amount, clean_date),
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

    with get_connection() as conn:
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
    with get_connection() as conn:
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

    with get_connection() as conn:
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

    with get_connection() as conn:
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
    with get_connection() as conn:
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
    with get_connection() as conn:
        row = conn.execute("SELECT id FROM goals WHERE id = ?;", (clean_id,)).fetchone()
        if row is None:
            raise ValidationError(f"Goal #{clean_id} was not found.")
        conn.execute("UPDATE goals SET is_primary = 0;")
        conn.execute("UPDATE goals SET is_primary = 1 WHERE id = ?;", (clean_id,))
    return True


def delete_goal(goal_id: int) -> bool:
    """Delete a savings goal and promote the next goal if primary was removed."""
    clean_id = _validate_id(goal_id, "Goal ID")
    with get_connection() as conn:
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

    with get_connection() as conn:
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

    with get_connection() as conn:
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
    with get_connection() as conn:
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

    with get_connection() as conn:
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
    """Return True if any user records exist across primary tables."""
    with get_connection() as conn:
        for table in ("transactions", "budgets", "bills", "investments", "goals", "cards"):
            cnt = conn.execute(f"SELECT COUNT(*) AS cnt FROM {table};").fetchone()["cnt"]
            if cnt > 0:
                return True
    return False


def clear_all_data() -> None:
    """Clear all financial records while preserving user display preferences."""
    with get_connection() as conn:
        for table in ("transactions", "budgets", "bills", "investments", "goals", "cards"):
            conn.execute(f"DELETE FROM {table};")
        conn.execute("UPDATE settings SET value = '0' WHERE key = 'demo_loaded';")


def load_demo_data() -> None:
    """Populate realistic sample Indian personal finance records relative to today."""
    today = date.today()

    def month_day(months_back: int, day_num: int) -> str:
        y, m = _shift_month(today.year, today.month, -months_back)
        clamped_day = min(day_num, calendar.monthrange(y, m)[1])
        if y == today.year and m == today.month:
            clamped_day = min(clamped_day, today.day)
        return date(y, m, clamped_day).isoformat()

    clear_all_data()

    demo_transactions = [
        # Current month (months_back = 0)
        ("Monthly Salary Credit", 92000.00, "Miscellaneous", "Income", month_day(0, 1)),
        ("Freelance UI Consultation", 18500.00, "Miscellaneous", "Income", month_day(0, 12)),
        ("Apartment Rent & Maintenance", 18500.00, "Bills & Subscription", "Expense", month_day(0, 2)),
        ("Nifty 50 Index SIP", 12000.00, "Investment", "Expense", month_day(0, 5)),
        ("BigBasket Weekly Groceries", 4680.00, "Food & Grocery", "Expense", month_day(0, 7)),
        ("Electricity & Fiber Broadband", 2740.00, "Bills & Subscription", "Expense", month_day(0, 9)),
        ("Metro & Cab Commute", 2150.00, "Travelling", "Expense", month_day(0, 14)),
        ("Winter Apparel & Sneakers", 5890.00, "Shopping", "Expense", month_day(0, 16)),
        ("Fresh Market & Cafe", 2433.00, "Food & Grocery", "Expense", month_day(0, 20)),
        ("Cloud & Streaming Subscriptions", 1299.00, "Bills & Subscription", "Expense", month_day(0, 22)),
        ("Pharmacy & Household Supplies", 1420.00, "Miscellaneous", "Expense", month_day(0, 25)),
        # Previous month (months_back = 1)
        ("Monthly Salary Credit", 92000.00, "Miscellaneous", "Income", month_day(1, 1)),
        ("Apartment Rent & Maintenance", 18500.00, "Bills & Subscription", "Expense", month_day(1, 2)),
        ("Nifty 50 Index SIP", 12000.00, "Investment", "Expense", month_day(1, 5)),
        ("Supermarket Monthly Stockup", 6420.00, "Food & Grocery", "Expense", month_day(1, 8)),
        ("Weekend Jaipur Train & Stay", 8950.00, "Travelling", "Expense", month_day(1, 14)),
        ("Electricity & Mobile Postpaid", 2890.00, "Bills & Subscription", "Expense", month_day(1, 18)),
        ("Desk Lamp & Stationery", 2640.00, "Shopping", "Expense", month_day(1, 21)),
        ("Dinner with Friends", 2180.00, "Food & Grocery", "Expense", month_day(1, 26)),
        # 2 months back
        ("Monthly Salary Credit", 88000.00, "Miscellaneous", "Income", month_day(2, 1)),
        ("Dividend Payout", 3400.00, "Investment", "Income", month_day(2, 18)),
        ("Apartment Rent & Maintenance", 18500.00, "Bills & Subscription", "Expense", month_day(2, 2)),
        ("Nifty 50 Index SIP", 10000.00, "Investment", "Expense", month_day(2, 5)),
        ("Groceries & Dairy", 5840.00, "Food & Grocery", "Expense", month_day(2, 11)),
        ("Running Shoes & Backpack", 7450.00, "Shopping", "Expense", month_day(2, 15)),
        ("Intercity Cab & Fuel", 3220.00, "Travelling", "Expense", month_day(2, 22)),
        ("Utility Bills Bundle", 2410.00, "Bills & Subscription", "Expense", month_day(2, 24)),
        # 3 months back
        ("Monthly Salary Credit", 88000.00, "Miscellaneous", "Income", month_day(3, 1)),
        ("Apartment Rent & Maintenance", 18500.00, "Bills & Subscription", "Expense", month_day(3, 2)),
        ("Nifty 50 Index SIP", 10000.00, "Investment", "Expense", month_day(3, 5)),
        ("Flight Booking - Bengaluru", 9800.00, "Travelling", "Expense", month_day(3, 10)),
        ("Groceries & Organic Produce", 5310.00, "Food & Grocery", "Expense", month_day(3, 13)),
        ("Home Kitchen Appliances", 6900.00, "Shopping", "Expense", month_day(3, 19)),
        ("Gift & Miscellaneous", 2300.00, "Miscellaneous", "Expense", month_day(3, 25)),
        # 4 months back
        ("Monthly Salary Credit", 88000.00, "Miscellaneous", "Income", month_day(4, 1)),
        ("Apartment Rent & Maintenance", 18500.00, "Bills & Subscription", "Expense", month_day(4, 2)),
        ("Nifty 50 Index SIP", 10000.00, "Investment", "Expense", month_day(4, 5)),
        ("Groceries & Meals", 6120.00, "Food & Grocery", "Expense", month_day(4, 12)),
        ("Electricity & Internet", 2680.00, "Bills & Subscription", "Expense", month_day(4, 17)),
        ("Books & Electronics", 4350.00, "Shopping", "Expense", month_day(4, 23)),
        ("Local Transit", 1890.00, "Travelling", "Expense", month_day(4, 27)),
        # 5 months back
        ("Monthly Salary Credit", 85000.00, "Miscellaneous", "Income", month_day(5, 1)),
        ("Apartment Rent & Maintenance", 18500.00, "Bills & Subscription", "Expense", month_day(5, 2)),
        ("PPF & Mutual Fund Contribution", 15000.00, "Investment", "Expense", month_day(5, 6)),
        ("Groceries & Pantry", 5600.00, "Food & Grocery", "Expense", month_day(5, 10)),
        ("Monsoon Wardrobe Refresh", 5200.00, "Shopping", "Expense", month_day(5, 16)),
        ("Cab & Train Pass", 2750.00, "Travelling", "Expense", month_day(5, 21)),
        ("Health Checkup & Misc", 3100.00, "Miscellaneous", "Expense", month_day(5, 26)),
    ]

    with get_connection() as conn:
        conn.executemany(
            """
            INSERT INTO transactions (title, amount, category, transaction_type, date)
            VALUES (?, ?, ?, ?, ?);
            """,
            demo_transactions,
        )

        now_iso = datetime.now().isoformat(timespec="seconds")
        demo_budgets = [
            ("Food & Grocery", 9000.00, now_iso),
            ("Bills & Subscription", 24000.00, now_iso),
            ("Shopping", 6500.00, now_iso),
            ("Travelling", 5000.00, now_iso),
            ("Investment", 15000.00, now_iso),
            ("Miscellaneous", 4000.00, now_iso),
        ]
        conn.executemany(
            "INSERT INTO budgets (category, monthly_limit, updated_at) VALUES (?, ?, ?);",
            demo_budgets,
        )

        demo_bills = [
            ("Apartment Rent", 18500.00, "Monthly", (today + timedelta(days=4)).isoformat(), "Upcoming"),
            ("Airtel Fiber Broadband", 999.00, "Monthly", (today + timedelta(days=9)).isoformat(), "Upcoming"),
            ("BESCOM Electricity", 1740.00, "Monthly", (today + timedelta(days=14)).isoformat(), "Upcoming"),
            ("Spotify & Cloud Storage", 649.00, "Monthly", (today - timedelta(days=2)).isoformat(), "Overdue"),
            ("Annual Term Insurance", 14200.00, "Yearly", (today + timedelta(days=45)).isoformat(), "Upcoming"),
        ]
        conn.executemany(
            """
            INSERT INTO bills (name, amount, billing_cycle, next_due_date, status)
            VALUES (?, ?, ?, ?, ?);
            """,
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
            """
            INSERT INTO investments (name, amount, investment_type, date, notes)
            VALUES (?, ?, ?, ?, ?);
            """,
            demo_investments,
        )

        demo_goals = [
            ("Emergency Reserve Fund", 250000.00, 175000.00, (today + timedelta(days=180)).isoformat(), 1),
            ("Kerala Monsoon Trip", 45000.00, 28500.00, (today + timedelta(days=95)).isoformat(), 0),
            ("Laptop Upgrade Fund", 110000.00, 42000.00, (today + timedelta(days=240)).isoformat(), 0),
        ]
        conn.executemany(
            """
            INSERT INTO goals (name, target_amount, current_amount, target_date, is_primary)
            VALUES (?, ?, ?, ?, ?);
            """,
            demo_goals,
        )

        demo_cards = [
            ("Everyday Rewards", "HDFC Bank", "Visa", "Credit", "4821", 45000.00),
            ("Salary Account Debit", "ICICI Bank", "RuPay", "Debit", "9104", 30000.00),
        ]
        conn.executemany(
            """
            INSERT INTO cards (nickname, issuer, network, card_type, last4, monthly_limit)
            VALUES (?, ?, ?, ?, ?, ?);
            """,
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
