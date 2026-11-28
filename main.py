"""SpendWise — Personal Finance Management Web Application entry point."""

from __future__ import annotations

import base64
from datetime import datetime
from pathlib import Path
from typing import Callable

from PIL import Image
import streamlit as st

from backend.exceptions import SpendWiseError
import account_pages
import budgets
import dashboard
import ui_database as database
import planning
import reports
import styles
import transactions

ASSETS_LOGO = Path(__file__).resolve().parent / "assets" / "logo.png"

NAV_SECTIONS: list[tuple[str, list[tuple[str, str]]]] = [
    (
        "General",
        [
            ("Dashboard", "◫  Dashboard"),
            ("All Expenses", "⇄  All Expenses"),
            ("Budgets", "◔  Budgets"),
            ("Bills & Subscriptions", "🧾  Bills & Subscriptions"),
            ("Investments", "📈  Investments"),
            ("Cards", "💳  Cards"),
            ("Goals", "🎯  Goals"),
        ],
    ),
    (
        "Tools",
        [
            ("Insights", "✦  Insights"),
            ("Analytics", "📊  Analytics"),
        ],
    ),
    (
        "Other",
        [
            ("Settings", "⚙  Settings"),
            ("Help Center", "？  Help Center"),
        ],
    ),
]


def _get_page_icon() -> Any:
    if ASSETS_LOGO.exists():
        try:
            return Image.open(ASSETS_LOGO)
        except Exception:
            return "💠"
    return "💠"


def _logo_data_uri() -> str:
    if not ASSETS_LOGO.exists():
        return ""
    encoded = base64.b64encode(ASSETS_LOGO.read_bytes()).decode("ascii")
    return f"data:image/png;base64,{encoded}"


def navigate_to(page_name: str, **session_updates: object) -> None:
    """Switch active page and apply optional session state updates before rerun."""
    st.session_state["active_page"] = page_name
    for key, val in session_updates.items():
        st.session_state[key] = val


def _init_session_state() -> None:
    defaults: dict[str, object] = {
        "active_page": "Dashboard",
        "global_search": "",
        "header_search_input": "",
        "hide_balance": False,
        "open_add_tx": False,
        "confirm_sidebar_reset": False,
    }
    for key, val in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = val


def _on_header_search_change() -> None:
    query = str(st.session_state.get("header_search_input", "")).strip()
    st.session_state["global_search"] = query
    if query:
        st.session_state["active_page"] = "All Expenses"


def _render_sidebar(settings: dict[str, str], has_data: bool) -> None:
    logo_uri = _logo_data_uri()
    logo_html = (
        f'<img src="{logo_uri}" alt="SpendWise logo" '
        'style="width:34px;height:34px;border-radius:9px;flex-shrink:0;" />'
        if logo_uri
        else ""
    )

    with st.sidebar:
        st.markdown(
            f"""
            <div class="sw-brand-wrap">
                {logo_html}
                <div>
                    <div class="sw-brand-title">SpendWise</div>
                    <div class="sw-brand-tag">Personal Finance</div>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        active_page = st.session_state.get("active_page", "Dashboard")
        for section_title, items in NAV_SECTIONS:
            st.markdown(f'<p class="sw-nav-label">{styles.esc(section_title)}</p>', unsafe_allow_html=True)
            for page_key, label in items:
                is_active = active_page == page_key
                if st.button(
                    label,
                    key=f"nav_{page_key}",
                    type="primary" if is_active else "secondary",
                    width="stretch",
                ):
                    if page_key != "All Expenses" and not st.session_state.get("header_search_input"):
                        st.session_state["global_search"] = ""
                    st.session_state["active_page"] = page_key
                    st.rerun()

        st.divider()

        if settings.get("demo_loaded") == "1":
            st.markdown(
                '<div style="margin-bottom:8px;"><span class="sw-demo-pill">Sample demo data active</span></div>',
                unsafe_allow_html=True,
            )

        if st.button("Load demo data", key="sidebar_load_demo", width="stretch"):
            database.load_demo_data()
            st.session_state["confirm_sidebar_reset"] = False
            st.cache_data.clear()
            st.toast("Sample demo data loaded.", icon="✅")
            st.rerun()

        if has_data:
            if not st.session_state.get("confirm_sidebar_reset", False):
                if st.button("Clear all data", key="sidebar_clear_prompt", width="stretch"):
                    st.session_state["confirm_sidebar_reset"] = True
                    st.rerun()
            else:
                st.caption("Confirm clearing all transactions, budgets, bills, investments, goals, and cards?")
                c1, c2 = st.columns(2)
                with c1:
                    if st.button("Confirm", key="sidebar_clear_yes", width="stretch"):
                        database.clear_all_data()
                        st.session_state["confirm_sidebar_reset"] = False
                        st.cache_data.clear()
                        st.toast("All records cleared.", icon="🗑")
                        st.rerun()
                with c2:
                    if st.button("Cancel", key="sidebar_clear_no", width="stretch"):
                        st.session_state["confirm_sidebar_reset"] = False
                        st.rerun()


def _render_top_header(settings: dict[str, str]) -> None:
    display_name = settings.get("display_name", "").strip()
    greeting = f"Hi, {display_name} 👋" if display_name else "Welcome to SpendWise"
    now_label = datetime.now().strftime("%A, %d %b %Y")
    demo_pill = (
        '<span class="sw-demo-pill">Demo data</span>'
        if settings.get("demo_loaded") == "1"
        else ""
    )

    with st.container(border=True):
        left_col, search_col, action_col = st.columns([2.0, 1.35, 0.95], vertical_alignment="center")
        with left_col:
            st.markdown(
                f"""
                <div>
                    <div style="display:flex;align-items:center;gap:10px;flex-wrap:wrap;">
                        <h1 class="sw-greeting">{styles.esc(greeting)}</h1>
                        <span class="sw-date-pill">📅 {styles.esc(now_label)}</span>
                        {demo_pill}
                    </div>
                    <p class="sw-subtitle">Track your income, expenses and financial goals.</p>
                </div>
                """,
                unsafe_allow_html=True,
            )
        with search_col:
            st.text_input(
                "Search expenses, transactions",
                key="header_search_input",
                placeholder="Search expenses, transactions...",
                label_visibility="collapsed",
                on_change=_on_header_search_change,
            )
        with action_col:
            if st.button("+ Add Expense", key="header_add_btn", type="primary", width="stretch"):
                navigate_to("All Expenses", open_add_tx=True)
                st.rerun()


def main() -> None:
    """Initialize SpendWise, render application shell, and dispatch the active page."""
    st.set_page_config(
        page_title="SpendWise — Personal Finance",
        page_icon=_get_page_icon(),
        layout="wide",
        initial_sidebar_state="expanded",
    )

    database.create_tables()
    styles.inject_global_styles()
    _init_session_state()

    settings = database.get_all_settings()
    has_data = database.has_any_data()

    _render_sidebar(settings, has_data)
    _render_top_header(settings)

    currency = settings.get("currency", "INR")
    page_routes: dict[str, Callable[[], None]] = {
        "Dashboard": lambda: dashboard.render(currency=currency, navigate_to=navigate_to),
        "All Expenses": lambda: transactions.render(currency=currency),
        "Budgets": lambda: budgets.render(currency=currency),
        "Bills & Subscriptions": lambda: planning.render_bills(currency=currency),
        "Investments": lambda: planning.render_investments(currency=currency),
        "Cards": lambda: planning.render_cards(currency=currency),
        "Goals": lambda: planning.render_goals(currency=currency),
        "Insights": lambda: reports.render_insights(currency=currency),
        "Analytics": lambda: reports.render_analytics(currency=currency),
        "Settings": lambda: account_pages.render_settings(),
        "Help Center": lambda: account_pages.render_help_center(),
    }

    active_page = st.session_state.get("active_page", "Dashboard")
    page_fn = page_routes.get(active_page, page_routes["Dashboard"])

    try:
        with st.spinner(f"Loading {active_page}..."):
            page_fn()
    except SpendWiseError as exc:
        st.error(str(exc))
        if st.button("Return to Dashboard", key="error_home_btn"):
            navigate_to("Dashboard")
            st.rerun()
    except Exception as exc:
        st.error(f"Unable to load {active_page}: {exc}")
        if st.button("Return to Dashboard", key="error_home_btn_unexpected"):
            navigate_to("Dashboard")
            st.rerun()


if __name__ == "__main__":
    main()
