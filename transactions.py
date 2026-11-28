"""All Expenses & Transactions page wired to SpendWise backend services."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal
import math
from typing import Any
import uuid

import streamlit as st

import backend
from backend.exceptions import SpendWiseError
import styles
import ui_database as database

PAGE_SIZE = 12


def _reset_filters_cb() -> None:
    st.session_state["global_search"] = ""
    st.session_state["header_search_input"] = ""
    st.session_state["tx_search_input"] = ""
    st.session_state["tx_cat_filter"] = "All"
    st.session_state["tx_type_filter"] = "All"
    st.session_state["tx_use_date_filter"] = False
    st.session_state["tx_page_num"] = 1


def _sync_tx_search_cb() -> None:
    val = str(st.session_state.get("tx_search_input", ""))
    st.session_state["global_search"] = val.strip()
    st.session_state["tx_page_num"] = 1


def _render_add_or_edit_form(all_transactions: list[dict[str, Any]]) -> None:
    editing_id = st.session_state.get("editing_tx_id")
    editing_tx = next((t for t in all_transactions if t["id"] == editing_id), None) if editing_id else None

    if editing_id and editing_tx is None:
        st.session_state["editing_tx_id"] = None

    show_add = bool(st.session_state.get("open_add_tx", False))
    if not editing_tx and not show_add:
        return

    is_edit = editing_tx is not None
    heading = f"Edit Transaction #{editing_tx['id']}" if is_edit else "Add New Transaction"

    if "tx_submit_token" not in st.session_state:
        st.session_state["tx_submit_token"] = str(uuid.uuid4())

    with st.container(border=True):
        st.markdown(f'<p class="sw-section-title">{styles.esc(heading)}</p>', unsafe_allow_html=True)
        st.markdown(
            '<p class="sw-section-sub">Saved directly to SQLite via backend services with exact paise precision.</p>',
            unsafe_allow_html=True,
        )

        # Keep Type selector reactive outside st.form so Category options always match backend type constraints
        default_type = editing_tx["transaction_type"] if is_edit else "Expense"
        type_key = f"tx_form_type_{editing_tx['id']}" if is_edit else "tx_form_type_new"
        if type_key not in st.session_state:
            st.session_state[type_key] = default_type

        type_val = st.radio(
            "Transaction Type *",
            options=["Expense", "Income"],
            horizontal=True,
            key=type_key,
        )
        tx_type_lower = type_val.lower()
        matching_cats = (
            backend.get_income_categories()
            if tx_type_lower == "income"
            else backend.get_expense_categories()
        )
        cat_names = [c["name"] for c in matching_cats]
        cat_id_by_name = {c["name"]: int(c["id"]) for c in matching_cats}

        default_title = editing_tx["title"] if is_edit else ""
        default_amount = float(backend.paise_to_rupees(editing_tx["amount_paise"])) if is_edit else 0.0
        default_cat_idx = (
            cat_names.index(editing_tx["category_name"])
            if is_edit and editing_tx["category_name"] in cat_names
            else 0
        )
        default_date = date.fromisoformat(editing_tx["transaction_date"]) if is_edit else date.today()
        default_notes = (editing_tx.get("notes") or "") if is_edit else ""

        form_key = f"tx_edit_form_{editing_tx['id']}" if is_edit else "tx_add_form"
        with st.form(form_key, clear_on_submit=False):
            c1, c2 = st.columns([1.8, 1])
            with c1:
                title_val = st.text_input(
                    "Description / Title *",
                    value=default_title,
                    placeholder="e.g., BigBasket Groceries, Monthly Salary",
                    max_chars=120,
                )
            with c2:
                amount_val = st.number_input(
                    "Amount *",
                    min_value=0.0,
                    value=default_amount,
                    step=100.0,
                    format="%.2f",
                )

            c3, c4 = st.columns(2)
            with c3:
                category_val = st.selectbox("Category *", options=cat_names, index=default_cat_idx)
            with c4:
                date_val = st.date_input("Date *", value=default_date)

            notes_val = st.text_input(
                "Notes (optional)",
                value=default_notes,
                placeholder="Optional memo or payment reference",
                max_chars=500,
            )

            b1, b2, _ = st.columns([1, 1, 2])
            with b1:
                submitted = st.form_submit_button(
                    "Save Changes" if is_edit else "Save Transaction",
                    type="primary",
                    width="stretch",
                )
            with b2:
                cancelled = st.form_submit_button("Cancel", width="stretch")

            if cancelled:
                st.session_state["editing_tx_id"] = None
                st.session_state["open_add_tx"] = False
                st.rerun()

            if submitted:
                errors: list[str] = []
                if not title_val.strip():
                    errors.append("Description / Title is required.")
                if amount_val <= 0:
                    errors.append("Amount must be greater than 0.00.")
                if not category_val:
                    errors.append("Please select a category.")
                if errors:
                    for err in errors:
                        st.error(err)
                else:
                    try:
                        amount_dec = Decimal(f"{amount_val:.2f}")
                        cat_id = cat_id_by_name[category_val]
                        if is_edit:
                            backend.update_transaction(
                                editing_tx["id"],
                                title=title_val,
                                amount=amount_dec,
                                transaction_type=tx_type_lower,
                                category_id=cat_id,
                                transaction_date=date_val,
                                notes=notes_val,
                            )
                            st.session_state["editing_tx_id"] = None
                            st.cache_data.clear()
                            st.toast("Transaction updated.", icon="✅")
                        else:
                            backend.add_transaction(
                                title=title_val,
                                amount=amount_dec,
                                transaction_type=tx_type_lower,
                                category_id=cat_id,
                                transaction_date=date_val,
                                notes=notes_val,
                                idempotency_key=st.session_state["tx_submit_token"],
                            )
                            st.session_state["tx_submit_token"] = str(uuid.uuid4())
                            st.session_state["open_add_tx"] = False
                            st.cache_data.clear()
                            st.toast("Transaction added.", icon="✅")
                        st.rerun()
                    except SpendWiseError as exc:
                        st.error(str(exc))


def _render_custom_category_expander() -> None:
    with st.expander("Manage / Add Custom Category"):
        with st.form("add_custom_cat_form", clear_on_submit=True):
            c1, c2, c3 = st.columns([1.8, 1.0, 0.9], vertical_alignment="bottom")
            with c1:
                cat_name = st.text_input("New Category Name", placeholder="e.g., Pet Care, Side Hustle", max_chars=60)
            with c2:
                cat_type = st.selectbox("Type", options=["Expense", "Income"])
            with c3:
                add_cat_btn = st.form_submit_button("Add Category", type="primary", width="stretch")
            if add_cat_btn:
                if not cat_name.strip():
                    st.error("Category name is required.")
                else:
                    try:
                        backend.add_category(cat_name, cat_type.lower())
                        st.cache_data.clear()
                        st.toast(f"Category '{cat_name.strip()}' added.", icon="✅")
                        st.rerun()
                    except SpendWiseError as exc:
                        st.error(str(exc))


def render(currency: str = "INR") -> None:
    """Render the All Expenses / Transactions management page."""
    styles.render_page_header(
        "All Expenses & Transactions",
        "Record income or expenses, search history, filter by date or category, and manage entries.",
    )

    if "tx_page_num" not in st.session_state:
        st.session_state["tx_page_num"] = 1
    if "tx_search_input" not in st.session_state:
        st.session_state["tx_search_input"] = st.session_state.get("global_search", "")
    elif (
        st.session_state.get("global_search", "") != st.session_state.get("tx_search_input", "")
        and st.session_state.get("global_search", "")
    ):
        st.session_state["tx_search_input"] = st.session_state.get("global_search", "")

    all_transactions = database.get_transactions()
    all_categories = backend.get_categories()
    filter_cat_names = sorted({c["name"] for c in all_categories})

    top_left, top_right = st.columns([3, 1], vertical_alignment="center")
    with top_left:
        st.caption(f"Total recorded transactions: **{len(all_transactions)}**")
    with top_right:
        if not st.session_state.get("open_add_tx") and not st.session_state.get("editing_tx_id"):
            if st.button("➕ Add Transaction", key="tx_open_add_btn", type="primary", width="stretch"):
                st.session_state["open_add_tx"] = True
                st.rerun()

    _render_add_or_edit_form(all_transactions)
    _render_custom_category_expander()

    # Search & filter bar
    with st.container(border=True):
        f1, f2, f3, f4, f5 = st.columns([1.8, 1.1, 1.0, 1.0, 0.75], vertical_alignment="bottom")
        with f1:
            search_val = st.text_input(
                "Search",
                key="tx_search_input",
                placeholder="Search by title or notes...",
                on_change=_sync_tx_search_cb,
            )
        with f2:
            cat_filter = st.selectbox(
                "Category",
                options=["All"] + filter_cat_names,
                key="tx_cat_filter",
            )
        with f3:
            type_filter = st.selectbox(
                "Type",
                options=["All", "Income", "Expense"],
                key="tx_type_filter",
            )
        with f4:
            use_date_filter = st.checkbox("Filter by date", key="tx_use_date_filter")
        with f5:
            st.button("Reset", key="tx_reset_filters_btn", on_click=_reset_filters_cb, width="stretch")

        start_date_param = None
        end_date_param = None
        if use_date_filter:
            d1, d2, _ = st.columns([1, 1, 2])
            default_start = date.today() - timedelta(days=30)
            with d1:
                start_date_param = st.date_input("From date", value=default_start, key="tx_date_start")
            with d2:
                end_date_param = st.date_input("To date", value=date.today(), key="tx_date_end")
            if start_date_param > end_date_param:
                st.warning("'From date' is after 'To date'; please adjust the date range.")
                return

    filtered = database.get_transactions(
        search=search_val.strip() or None,
        category=cat_filter,
        transaction_type=type_filter,
        start_date=start_date_param,
        end_date=end_date_param,
    )

    total_income_paise = sum(t["amount_paise"] for t in filtered if t["transaction_type"] == "Income")
    total_expense_paise = sum(t["amount_paise"] for t in filtered if t["transaction_type"] == "Expense")
    net_flow_paise = total_income_paise - total_expense_paise

    st.markdown(
        f"""
        <div class="sw-metrics-grid-3">
            {styles.metric_card_html(
                "Filtered Income",
                styles.format_paise(total_income_paise, currency),
                "↗",
                styles.COLORS["positive_bg"],
                styles.COLORS["positive"],
                f"{sum(1 for t in filtered if t['transaction_type'] == 'Income')} income entries",
                "positive" if total_income_paise > 0 else "neutral",
            )}
            {styles.metric_card_html(
                "Filtered Expenses",
                styles.format_paise(total_expense_paise, currency),
                "↙",
                styles.COLORS["negative_bg"],
                styles.COLORS["negative"],
                f"{sum(1 for t in filtered if t['transaction_type'] == 'Expense')} expense entries",
                "negative" if total_expense_paise > 0 else "neutral",
            )}
            {styles.metric_card_html(
                "Net Cashflow (Filtered)",
                styles.format_paise(net_flow_paise, currency, show_sign=True),
                "⇄",
                styles.COLORS["primary_tint"],
                styles.COLORS["primary"],
                f"{len(filtered)} matching transactions",
                "positive" if net_flow_paise > 0 else ("negative" if net_flow_paise < 0 else "neutral"),
            )}
        </div>
        """,
        unsafe_allow_html=True,
    )

    # Delete confirmation banner
    pending_delete_id = st.session_state.get("confirm_delete_tx_id")
    if pending_delete_id is not None:
        target_tx = next((t for t in all_transactions if t["id"] == pending_delete_id), None)
        if target_tx:
            with st.container(border=True):
                st.warning(
                    f"Confirm delete: **{target_tx['title']}** "
                    f"({styles.format_paise(target_tx['amount_paise'], currency)} on {styles.format_date_display(target_tx['transaction_date'])})? "
                    "This action cannot be undone."
                )
                cd1, cd2, _ = st.columns([1, 1, 3])
                with cd1:
                    if st.button("Yes, Delete", key="confirm_tx_del_yes", type="primary", width="stretch"):
                        try:
                            backend.delete_transaction(target_tx["id"])
                            st.session_state["confirm_delete_tx_id"] = None
                            if st.session_state.get("editing_tx_id") == target_tx["id"]:
                                st.session_state["editing_tx_id"] = None
                            st.cache_data.clear()
                            st.toast("Transaction deleted.", icon="🗑")
                            st.rerun()
                        except SpendWiseError as exc:
                            st.error(str(exc))
                with cd2:
                    if st.button("Cancel", key="confirm_tx_del_no", width="stretch"):
                        st.session_state["confirm_delete_tx_id"] = None
                        st.rerun()
        else:
            st.session_state["confirm_delete_tx_id"] = None

    with st.container(border=True):
        st.markdown('<p class="sw-section-title">Transaction Ledger</p>', unsafe_allow_html=True)

        if not all_transactions:
            styles.render_empty_state(
                "No transactions recorded yet",
                "Click 'Add Transaction' above to log your first income or expense, or load demo data from the sidebar.",
                "💳",
            )
            return

        if not filtered:
            styles.render_empty_state(
                "No transactions match your filters",
                "Try clearing the search query or widening the category, type, or date range.",
                "🔍",
            )
            return

        total_pages = max(1, math.ceil(len(filtered) / PAGE_SIZE))
        page_num = min(max(1, int(st.session_state.get("tx_page_num", 1))), total_pages)
        st.session_state["tx_page_num"] = page_num
        start_idx = (page_num - 1) * PAGE_SIZE
        page_rows = filtered[start_idx : start_idx + PAGE_SIZE]

        # Column headers
        h1, h2, h3, h4, h5, h6 = st.columns([2.0, 1.3, 0.95, 0.9, 1.1, 1.55])
        h1.markdown("**Description**")
        h2.markdown("**Category**")
        h3.markdown("**Date**")
        h4.markdown("**Type**")
        h5.markdown("**Amount**")
        h6.markdown("**Actions**")
        st.divider()

        for tx in page_rows:
            c1, c2, c3, c4, c5, c6 = st.columns([2.0, 1.3, 0.95, 0.9, 1.1, 1.55], vertical_alignment="center")
            with c1:
                notes_html = (
                    f"<br><span style='font-size:11px;color:{styles.COLORS['text_secondary']};'>{styles.esc(tx['notes'])}</span>"
                    if tx.get("notes")
                    else ""
                )
                st.markdown(f"**{styles.esc(tx['title'])}**{notes_html}", unsafe_allow_html=True)
            with c2:
                st.markdown(styles.category_badge_html(tx["category_name"]), unsafe_allow_html=True)
            with c3:
                st.caption(styles.format_date_display(tx["transaction_date"]))
            with c4:
                st.markdown(styles.type_badge_html(tx["transaction_type"]), unsafe_allow_html=True)
            with c5:
                is_inc = tx["transaction_type"] == "Income"
                cls = "sw-amount-pos" if is_inc else "sw-amount-neg"
                amt_str = styles.format_paise(
                    tx["amount_paise"] if is_inc else -tx["amount_paise"],
                    currency=currency,
                    show_sign=True,
                )
                st.markdown(f'<span class="{cls}">{styles.esc(amt_str)}</span>', unsafe_allow_html=True)
            with c6:
                act1, act2 = st.columns(2)
                with act1:
                    if st.button("Edit", key=f"tx_edit_{tx['id']}", width="stretch"):
                        st.session_state["editing_tx_id"] = tx["id"]
                        st.session_state["open_add_tx"] = False
                        st.rerun()
                with act2:
                    if st.button("Delete", key=f"tx_del_{tx['id']}", width="stretch"):
                        st.session_state["confirm_delete_tx_id"] = tx["id"]
                        st.rerun()

        if total_pages > 1:
            st.divider()
            p1, p2, p3 = st.columns([1, 2, 1], vertical_alignment="center")
            with p1:
                if st.button("← Previous", disabled=page_num <= 1, key="tx_prev_pg", width="stretch"):
                    st.session_state["tx_page_num"] = page_num - 1
                    st.rerun()
            with p2:
                st.markdown(
                    f'<div style="text-align:center;font-size:12px;color:{styles.COLORS["text_secondary"]};">'
                    f"Page {page_num} of {total_pages} · Showing {start_idx + 1}–{start_idx + len(page_rows)} of {len(filtered)}"
                    "</div>",
                    unsafe_allow_html=True,
                )
            with p3:
                if st.button("Next →", disabled=page_num >= total_pages, key="tx_next_pg", width="stretch"):
                    st.session_state["tx_page_num"] = page_num + 1
                    st.rerun()
