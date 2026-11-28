# SpendWise — Personal Finance Management App

SpendWise is a light-themed, card-based personal finance dashboard built with **Python**, **Streamlit**, **SQLite**, **pandas**, and **Plotly**. It uses Indian currency formatting (`₹24,093.00`) by default and keeps all financial records strictly local.

## Features

- **Dashboard**: Real-time summary cards (Account Balance with privacy toggle, Monthly Expenses with month-over-month indicator, Total Investments with trend line, Savings Goal with progress ring), Monthly Expenses bar chart (`Last 6 months` / `This year`), Top Categories donut chart, Recent Transactions table, and Bills & Subscriptions preview.
- **All Expenses**: Full transaction ledger with inline validation, search, category/type/date range filters, editing, pagination, and two-step delete confirmation.
- **Budgets**: Monthly category limits with live progress bars and accessible status labels (`On track`, `Near limit`, `Over budget`).
- **Bills & Subscriptions**: Recurring bill schedule with upcoming/overdue highlights and one-click "Mark Paid" cycle advancement.
- **Investments**: Manual holdings ledger and asset-type allocation chart (no fabricated live market prices).
- **Cards**: Safe payment card directory storing only nickname, issuer, network, card type, and last 4 digits (full card numbers, CVVs, and PINs are rejected).
- **Goals**: Savings targets with progress rings, contributions, and primary goal pinning.
- **Insights & Analytics**: Descriptive spending summaries, Income vs. Expense comparison, Savings Trend chart, and CSV export.
- **Settings & Help Center**: Custom display name greeting, currency preference, demo sample data loader, data reset, and built-in help topics.

## Project Structure

```text
SpendWise/
├── main.py             # Entry point, wide layout config, sidebar nav, header, routing
├── database.py         # SQLite schema, input validation, parameterized queries
├── styles.py           # Design tokens, shared CSS, Indian currency formatter, UI helpers
├── dashboard.py        # Dashboard cards, Plotly charts, recent activity & bills preview
├── transactions.py     # Add, edit, delete, search, and filter transactions
├── budgets.py          # Category budget creation and tracking
├── reports.py          # Insights and Analytics views + CSV export
├── planning.py         # Bills & Subscriptions, Investments, Cards, and Goals pages
├── account_pages.py    # Settings and Help Center pages
├── assets/logo.png     # SpendWise brand mark
├── .streamlit/config.toml
├── requirements.txt
├── .gitignore
└── README.md
```

## Setup & Run Instructions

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

4. **Run automated tests**:

   ```powershell
   .\.venv\Scripts\python.exe -m unittest tests/test_spendwise.py -v
   ```

4. **Explore with Empty DB or Sample Demo Data**:
   - On first launch, SpendWise starts cleanly with an empty database (`₹0.00` values and friendly empty states).
   - To preview populated charts and pages, click **Load demo data** in the sidebar or **Settings** (clearly labeled as sample data).

## Privacy & Security

- Local SQLite database (`spendwise.db`) and `.env` / secrets files are excluded from Git in `.gitignore`.
- All database access uses parameterized SQLite queries inside `database.py`.
- Payment card inputs enforce last-4-digits-only metadata and block full card numbers, CVVs, or PINs.
