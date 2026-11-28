# SpendWise — Personal Finance Management App

SpendWise is a light-themed, card-based personal finance management application built with **Python**, **Streamlit**, **SQLite**, **pandas**, and **Plotly**. It uses Indian currency formatting (`₹24,093.00`) by default and keeps all financial records locally.

> This branch (`frontend/streamlit-ui`) adds the complete Streamlit frontend application alongside the repository's `backend/`, `database/`, and `repositories/` layers without modifying any existing backend files.

---

## Streamlit UI Features

- **Dashboard**: Summary cards (Account Balance with privacy toggle, Monthly Expenses with month-over-month indicator, Total Investments with trend line, Savings Goal with progress ring), Monthly Expenses bar chart (`Last 6 months` / `This year`), Top Categories donut chart, Recent Transactions table, and Bills & Subscriptions preview.
- **All Expenses**: Full transaction ledger with inline validation, search, category/type/date range filters, editing, pagination, and two-step delete confirmation.
- **Budgets**: Monthly category limits with live progress bars and accessible status labels (`On track`, `Near limit`, `Over budget`).
- **Bills & Subscriptions**: Recurring bill schedule with upcoming/overdue highlights and one-click "Mark Paid" cycle advancement.
- **Investments**: Manual holdings ledger and asset-type allocation chart (no fabricated live market prices).
- **Cards**: Safe payment card directory storing only nickname, issuer, network, card type, and last 4 digits (full card numbers, CVVs, and PINs are rejected).
- **Goals**: Savings targets with progress rings, contributions, and primary goal pinning.
- **Insights & Analytics**: Descriptive spending summaries, Income vs. Expense comparison, Savings Trend chart, and CSV export.
- **Settings & Help Center**: Custom display name greeting, currency preference, demo sample data loader, data reset, and built-in help topics.

---

## Quick Start (Streamlit App)

1. **Create a virtual environment** (recommended):

   ```powershell
   python -m venv .venv
   ```

2. **Install dependencies**:

   ```powershell
   # Standard (with activated venv)
   pip install -r requirements.txt

   # Or directly via the venv Python on Windows PowerShell (works even if script activation is restricted)
   .\.venv\Scripts\python.exe -m pip install -r requirements.txt
   ```

3. **Run SpendWise**:

   ```powershell
   # Standard
   streamlit run main.py

   # Or directly via the venv Python on Windows
   .\.venv\Scripts\python.exe -m streamlit run main.py
   ```

4. **Run Tests**:

   ```powershell
   # Run full suite (backend + UI tests)
   .\.venv\Scripts\python.exe -m pytest

   # Or run UI tests directly
   .\.venv\Scripts\python.exe -m unittest tests/test_spendwise.py -v
   ```

---

## Frontend File Overview

```text
SpendWise/
├── main.py             # Entry point, wide layout config, sidebar nav, header, routing
├── ui_database.py      # UI SQLite layer (transactions, budgets, bills, investments, goals, cards, settings)
├── styles.py           # Design tokens, shared CSS, Indian currency formatter, UI helpers
├── dashboard.py        # Dashboard cards, Plotly charts, recent activity & bills preview
├── transactions.py     # Add, edit, delete, search, and filter transactions
├── budgets.py          # Category budget creation and tracking
├── reports.py          # Insights and Analytics views + CSV export
├── planning.py         # Bills & Subscriptions, Investments, Cards, and Goals pages
├── account_pages.py    # Settings and Help Center pages
├── assets/logo.png     # SpendWise brand mark
├── .streamlit/config.toml
├── tests/test_spendwise.py
└── design.md
```

---

## Backend & SQLite Database Layer (`origin/main`)

The repository also includes a framework-agnostic Python backend (`backend/`, `repositories/`, `database/`) with `pytest` coverage:

```text
spendwise/
├── database/
│   ├── __init__.py
│   ├── connection.py               # Per-operation connection & transaction context managers
│   ├── schema.py                   # Seed data & initialize_database()
│   └── migrations/
│       ├── __init__.py             # Ordered PRAGMA user_version migration runner
│       └── 001_initial_schema.py   # Tables, CHECKs, FKs, indexes & integrity triggers
├── repositories/
│   ├── __init__.py
│   ├── category_repository.py      # Category SQL queries
│   ├── transaction_repository.py   # Transaction CRUD, search, dashboard & report SQL
│   └── budget_repository.py        # Monthly budget upsert & spend aggregation SQL
├── backend/
│   ├── __init__.py                 # Stable public API surface
│   ├── _db_errors.py               # Internal sqlite3/ValueError -> SpendWiseError mapper
│   ├── config.py                   # Constants, limits & SPENDWISE_DB_PATH resolution
│   ├── exceptions.py               # SpendWiseError hierarchy
│   ├── money.py                    # Decimal rupee <-> int paise & INR formatting
│   ├── validators.py               # Pure input, date, month, pagination & threshold checks
│   ├── category_service.py         # Category rules & management
│   ├── transaction_service.py      # Transaction CRUD, search & idempotency rules
│   ├── budget_service.py           # Overall monthly budget & alert calculation
│   ├── dashboard_service.py        # Dashboard & monthly summaries
│   └── report_service.py           # Monthly/range reports, trends & Pandas DataFrames
└── pytest.ini
```

Run backend & full test suite with coverage:

```bash
pytest
pytest --cov=backend --cov=repositories --cov-report=term-missing
```

## Privacy & Security

- Local SQLite database (`spendwise.db`) and `.env` / secrets files are excluded from Git in `.gitignore`.
- All database access uses parameterized SQLite queries.
- Payment card inputs enforce last-4-digits-only metadata and block full card numbers, CVVs, or PINs.
