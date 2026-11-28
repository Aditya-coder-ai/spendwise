"""Settings and Help Center pages for SpendWise."""

from __future__ import annotations

import streamlit as st

import ui_database as database
from ui_database import SUPPORTED_CURRENCIES, ValidationError
import styles


def render_settings() -> None:
    """Render user profile preferences, currency selection, and demo/data management."""
    styles.render_page_header(
        "Settings",
        "Personalize your greeting, select currency display, and manage local database data.",
    )

    settings = database.get_all_settings()

    left, right = st.columns([1.2, 1], gap="medium")
    with left:
        with st.container(border=True):
            st.markdown('<p class="sw-section-title">Profile & Display Preferences</p>', unsafe_allow_html=True)
            st.markdown(
                '<p class="sw-section-sub">Preferences are saved locally in your SQLite database.</p>',
                unsafe_allow_html=True,
            )
            with st.form("settings_form"):
                name_val = st.text_input(
                    "Display Name",
                    value=settings.get("display_name", ""),
                    placeholder="Leave blank for 'Welcome to SpendWise'",
                    max_chars=50,
                    help="Used for the top header greeting (e.g., 'Hi, Siddhika 👋').",
                )
                cur_curr = settings.get("currency", "INR")
                curr_idx = SUPPORTED_CURRENCIES.index(cur_curr) if cur_curr in SUPPORTED_CURRENCIES else 0
                currency_val = st.selectbox(
                    "Currency Display",
                    options=list(SUPPORTED_CURRENCIES),
                    index=curr_idx,
                    format_func=lambda c: {
                        "INR": "INR (₹) — Indian numbering (₹24,093.00)",
                        "USD": "USD ($)",
                        "EUR": "EUR (€)",
                        "GBP": "GBP (£)",
                    }.get(c, c),
                )
                if st.form_submit_button("Save Preferences", type="primary"):
                    try:
                        database.set_setting("display_name", name_val)
                        database.set_setting("currency", currency_val)
                        st.toast("Settings saved.", icon="✅")
                        st.rerun()
                    except ValidationError as exc:
                        st.error(str(exc))

    with right:
        with st.container(border=True):
            st.markdown('<p class="sw-section-title">Sample Data & Storage</p>', unsafe_allow_html=True)
            st.markdown(
                '<p class="sw-section-sub">Load realistic sample records for evaluation or reset to an empty database.</p>',
                unsafe_allow_html=True,
            )
            st.caption(f"Local database path: `{database.get_db_path()}`")

            if settings.get("demo_loaded") == "1":
                st.info("Sample demo dataset is currently loaded.")

            if st.button("Load Demo Data (Sample Records)", key="settings_load_demo", type="primary", width="stretch"):
                database.load_demo_data()
                st.toast("Sample demo data loaded.", icon="✅")
                st.rerun()

            if database.has_any_data():
                if not st.session_state.get("settings_confirm_clear", False):
                    if st.button("Clear All Financial Records", key="settings_clear_btn", width="stretch"):
                        st.session_state["settings_confirm_clear"] = True
                        st.rerun()
                else:
                    st.warning("This permanently deletes all transactions, budgets, bills, investments, goals, and cards.")
                    c1, c2 = st.columns(2)
                    with c1:
                        if st.button("Confirm Clear", key="settings_clear_yes", type="primary", width="stretch"):
                            database.clear_all_data()
                            st.session_state["settings_confirm_clear"] = False
                            st.toast("All records cleared.", icon="🗑")
                            st.rerun()
                    with c2:
                        if st.button("Cancel", key="settings_clear_no", width="stretch"):
                            st.session_state["settings_confirm_clear"] = False
                            st.rerun()


def render_help_center() -> None:
    """Render searchable documentation and FAQ for SpendWise."""
    styles.render_page_header(
        "Help Center",
        "Guides and answers for managing transactions, budgets, bills, investments, and privacy.",
    )

    search_q = st.text_input(
        "Search help topics",
        placeholder="Search topics (e.g., budget, currency, privacy, export)...",
        key="help_search",
    ).strip().lower()

    topics = [
        (
            "Getting Started & Demo Data",
            "Start with an empty database and add your own transactions in All Expenses, or click 'Load demo data' in the sidebar or Settings to explore SpendWise with sample Indian personal finance records. Sample data is always clearly marked and can be cleared anytime.",
        ),
        (
            "Indian Currency Formatting & Categories",
            "SpendWise defaults to INR (₹) using Indian digit grouping (e.g. ₹24,093.00 and ₹1,25,000.00). All pages share six consistent categories: Food & Grocery, Investment, Shopping, Travelling, Miscellaneous, and Bills & Subscription.",
        ),
        (
            "Monthly Budgets & Alerts",
            "On the Budgets page, set one monthly limit per category. SpendWise automatically sums that month's Expense transactions and labels each category with both color and status text: ✓ On track (<80%), ⚠ Near limit (80–99%), or ! Over budget (100%+).",
        ),
        (
            "Bills, Investments & Savings Goals",
            "Bills & Subscriptions tracks recurring due dates and lets you mark a bill Paid (optionally logging an Expense transaction and advancing the next due date). Investments records manual holdings without claiming live market prices. Goals lets you contribute savings and pin a primary goal to the Dashboard.",
        ),
        (
            "Privacy & Card Security",
            "All data is stored locally in SQLite (`spendwise.db`), excluded from Git via `.gitignore`. Payment Cards stores only nicknames, issuers, networks, card types, and the last 4 digits — full card numbers, CVVs, and PINs are actively blocked.",
        ),
        (
            "Exporting Reports",
            "Open Tools → Analytics to filter by time horizon and categories, inspect Income vs. Expenses and Savings Trend charts, and download a CSV export of matching transactions.",
        ),
    ]

    matched = [
        (title, body)
        for title, body in topics
        if not search_q or search_q in title.lower() or search_q in body.lower()
    ]

    if not matched:
        with st.container(border=True):
            styles.render_empty_state(
                "No help topics matched your search",
                "Try another keyword such as 'budget', 'export', or 'privacy'.",
                "？",
            )
        return

    for title, body in matched:
        with st.container(border=True):
            st.markdown(f'<p class="sw-section-title">{styles.esc(title)}</p>', unsafe_allow_html=True)
            st.markdown(
                f'<p style="font-size:13px;color:{styles.COLORS["text_secondary"]};margin:4px 0 0 0;line-height:1.55;">'
                f'{styles.esc(body)}</p>',
                unsafe_allow_html=True,
            )
