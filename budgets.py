"""Budgets page: create, update, track, and delete monthly category budgets."""

from __future__ import annotations

import calendar
from datetime import date

import streamlit as st

import ui_database as database
from ui_database import CATEGORIES, ValidationError
import styles


def render(currency: str = "INR") -> None:
    """Render monthly category budget creation and live tracking."""
    styles.render_page_header(
        "Monthly Budgets",
        "Set monthly spending limits per category and compare live progress against recorded expenses.",
    )

    available_months = database.get_available_months()
    today = date.today()
    if (today.year, today.month) not in available_months:
        available_months.insert(0, (today.year, today.month))

    _, m_col = st.columns([2.8, 1])
    with m_col:
        sel_year, sel_month = st.selectbox(
            "Budget Month",
            options=available_months,
            format_func=lambda ym: f"{calendar.month_name[ym[1]]} {ym[0]}",
            key="budget_month_select",
            label_visibility="collapsed",
        )

    progress_list = database.get_budget_progress(sel_year, sel_month)
    total_budgeted = sum(item["monthly_limit"] for item in progress_list)
    total_spent_budgeted = sum(item["spent"] for item in progress_list)
    total_remaining = total_budgeted - total_spent_budgeted

    st.markdown(
        f"""
        <div class="sw-metrics-grid-3">
            {styles.metric_card_html(
                "Total Budgeted",
                styles.format_currency(total_budgeted, currency),
                "◔",
                styles.COLORS["primary_tint"],
                styles.COLORS["primary"],
                f"{len(progress_list)} of {len(CATEGORIES)} categories budgeted",
                "neutral",
            )}
            {styles.metric_card_html(
                f"Spent ({calendar.month_abbr[sel_month]})",
                styles.format_currency(total_spent_budgeted, currency),
                "↙",
                styles.COLORS["warning_bg"],
                styles.COLORS["warning"],
                (
                    f"{(total_spent_budgeted / total_budgeted) * 100:.1f}% of budget used"
                    if total_budgeted > 0
                    else "No active budgets"
                ),
                "warning" if total_budgeted > 0 and total_spent_budgeted >= total_budgeted * 0.8 else "neutral",
            )}
            {styles.metric_card_html(
                "Budget Headroom",
                styles.format_currency(total_remaining, currency, show_sign=True),
                "✓" if total_remaining >= 0 else "!",
                styles.COLORS["positive_bg"] if total_remaining >= 0 else styles.COLORS["negative_bg"],
                styles.COLORS["positive"] if total_remaining >= 0 else styles.COLORS["negative"],
                "Within total budget" if total_remaining >= 0 else "Over total budget",
                "positive" if total_remaining >= 0 else "negative",
            )}
        </div>
        """,
        unsafe_allow_html=True,
    )

    pending_del_budget = st.session_state.get("confirm_del_budget_id")
    if pending_del_budget is not None:
        target = next((b for b in progress_list if b["id"] == pending_del_budget), None)
        if target:
            with st.container(border=True):
                st.warning(f"Delete budget for **{target['category']}**?")
                c1, c2, _ = st.columns([1, 1, 3])
                with c1:
                    if st.button("Yes, Delete", key="budget_del_yes", type="primary", width="stretch"):
                        database.delete_budget(target["id"])
                        st.session_state["confirm_del_budget_id"] = None
                        st.toast("Budget removed.", icon="🗑")
                        st.rerun()
                with c2:
                    if st.button("Cancel", key="budget_del_no", width="stretch"):
                        st.session_state["confirm_del_budget_id"] = None
                        st.rerun()
        else:
            st.session_state["confirm_del_budget_id"] = None

    form_col, list_col = st.columns([1, 1.75], gap="medium")

    with form_col:
        with st.container(border=True):
            st.markdown('<p class="sw-section-title">Set Category Budget</p>', unsafe_allow_html=True)
            st.markdown(
                '<p class="sw-section-sub">Creating a budget for an existing category updates its limit.</p>',
                unsafe_allow_html=True,
            )
            with st.form("budget_upsert_form"):
                selected_cat = st.selectbox("Category *", options=list(CATEGORIES))
                existing = next((b for b in progress_list if b["category"] == selected_cat), None)
                default_limit = float(existing["monthly_limit"]) if existing else 5000.0
                limit_val = st.number_input(
                    "Monthly Limit *",
                    min_value=0.0,
                    value=default_limit,
                    step=500.0,
                    format="%.2f",
                )
                submitted = st.form_submit_button("Save Budget", type="primary", width="stretch")
                if submitted:
                    if limit_val <= 0:
                        st.error("Monthly limit must be greater than 0.00.")
                    else:
                        try:
                            database.upsert_budget(selected_cat, limit_val)
                            st.toast(f"Budget saved for {selected_cat}.", icon="✅")
                            st.rerun()
                        except ValidationError as exc:
                            st.error(str(exc))

        # Show unbudgeted categories that currently have spending
        last_day = calendar.monthrange(sel_year, sel_month)[1]
        cat_spending = database.get_category_totals(
            f"{sel_year:04d}-{sel_month:02d}-01",
            f"{sel_year:04d}-{sel_month:02d}-{last_day:02d}",
            "Expense",
        )
        budgeted_cats = {b["category"] for b in progress_list}
        unbudgeted = [c for c in cat_spending if c["category"] not in budgeted_cats]
        if unbudgeted:
            with st.container(border=True):
                st.markdown('<p class="sw-section-title">Unbudgeted Spending</p>', unsafe_allow_html=True)
                st.markdown(
                    '<p class="sw-section-sub">Categories with expenses this month that have no limit set.</p>',
                    unsafe_allow_html=True,
                )
                for item in unbudgeted:
                    st.markdown(
                        f"""
                        <div class="sw-legend-row">
                            <div>{styles.category_badge_html(item['category'])}</div>
                            <div class="sw-legend-val">{styles.esc(styles.format_currency(item['total'], currency))}</div>
                        </div>
                        """,
                        unsafe_allow_html=True,
                    )

    with list_col:
        with st.container(border=True):
            st.markdown(
                f'<p class="sw-section-title">Category Progress · {calendar.month_name[sel_month]} {sel_year}</p>',
                unsafe_allow_html=True,
            )
            if not progress_list:
                styles.render_empty_state(
                    "No budgets configured yet",
                    "Use the form on the left to set your first monthly category limit.",
                    "◔",
                )
                return

            for item in progress_list:
                pct = item["percent_used"]
                bar_width = min(pct, 100.0)
                if item["status"] == "Over budget":
                    fill_color = styles.COLORS["negative"]
                    rem_text = f"Over by {styles.format_currency(abs(item['remaining']), currency)}"
                elif item["status"] == "Near limit":
                    fill_color = styles.COLORS["warning"]
                    rem_text = f"{styles.format_currency(item['remaining'], currency)} remaining"
                else:
                    fill_color = styles.COLORS["positive"]
                    rem_text = f"{styles.format_currency(item['remaining'], currency)} remaining"

                r1, r2 = st.columns([4, 0.9], vertical_alignment="center")
                with r1:
                    st.markdown(
                        f"""
                        <div style="padding:8px 0;">
                            <div style="display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:8px;">
                                <div style="display:flex;align-items:center;gap:8px;">
                                    {styles.category_badge_html(item['category'])}
                                    {styles.status_badge_html(item['status'])}
                                </div>
                                <div style="font-size:13px;font-weight:600;color:{styles.COLORS['text_primary']};font-variant-numeric:tabular-nums;">
                                    {styles.esc(styles.format_currency(item['spent'], currency))}
                                    <span style="color:{styles.COLORS['text_secondary']};font-weight:400;">
                                        / {styles.esc(styles.format_currency(item['monthly_limit'], currency))}
                                    </span>
                                </div>
                            </div>
                            <div class="sw-progress-track">
                                <div class="sw-progress-fill" style="width:{bar_width:.1f}%;background:{fill_color};"></div>
                            </div>
                            <div style="display:flex;justify-content:space-between;font-size:12px;color:{styles.COLORS['text_secondary']};">
                                <span>{pct:.1f}% used</span>
                                <span>{styles.esc(rem_text)}</span>
                            </div>
                        </div>
                        """,
                        unsafe_allow_html=True,
                    )
                with r2:
                    if st.button("Remove", key=f"budget_rm_{item['id']}", width="stretch"):
                        st.session_state["confirm_del_budget_id"] = item["id"]
                        st.rerun()
                st.divider()
