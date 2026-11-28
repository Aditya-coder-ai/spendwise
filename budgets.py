"""Budgets page wired to backend overall monthly budgets and per-category limits."""

from __future__ import annotations

import calendar
from datetime import date
from decimal import Decimal

import streamlit as st

import backend
from backend.exceptions import SpendWiseError
import styles
import ui_database as database


def render(currency: str = "INR") -> None:
    """Render overall monthly budget (via backend) and per-category tracking."""
    styles.render_page_header(
        "Monthly Budgets",
        "Manage your overall monthly spending budget and track category-level targets against actual expenses.",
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

    month_str = f"{sel_year:04d}-{sel_month:02d}"
    month_label = f"{calendar.month_name[sel_month]} {sel_year}"

    # Overall monthly budget from backend.budget_service
    overall_status = backend.calculate_budget_status(month_str, thresholds=(80, 100))
    overall_budget = backend.get_monthly_budget(month_str)

    with st.container(border=True):
        ov_left, ov_right = st.columns([1.65, 1], gap="medium", vertical_alignment="center")
        with ov_left:
            st.markdown(
                f'<p class="sw-section-title">Overall Monthly Budget · {styles.esc(month_label)}</p>',
                unsafe_allow_html=True,
            )
            if overall_status["has_budget"]:
                util = overall_status["utilization_pct"] or 0.0
                bar_w = min(util, 100.0)
                if overall_status["is_overspent"]:
                    bar_color = styles.COLORS["negative"]
                    badge = styles.status_badge_html("Over budget")
                elif 80 in overall_status["alerts"]:
                    bar_color = styles.COLORS["warning"]
                    badge = styles.status_badge_html("Near limit")
                else:
                    bar_color = styles.COLORS["positive"]
                    badge = styles.status_badge_html("On track")

                spent_txt = styles.format_paise(overall_status["spent_paise"], currency)
                limit_txt = styles.format_paise(overall_status["budget_paise"] or 0, currency)
                rem_paise = overall_status["remaining_paise"] or 0
                rem_label = (
                    f"Over by {styles.format_paise(abs(rem_paise), currency)}"
                    if rem_paise < 0
                    else f"{styles.format_paise(rem_paise, currency)} remaining"
                )
                alert_text = (
                    f"Thresholds crossed: {', '.join(f'{a}%' for a in overall_status['alerts'])}"
                    if overall_status["alerts"]
                    else "No warning thresholds crossed"
                )

                st.markdown(
                    f"""
                    <div style="margin-top:6px;">
                        <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;">
                            <div>{badge} <span style="font-size:12px;color:{styles.COLORS['text_secondary']};margin-left:6px;">{styles.esc(alert_text)}</span></div>
                            <div style="font-size:14px;font-weight:600;color:{styles.COLORS['text_primary']};font-variant-numeric:tabular-nums;">
                                {styles.esc(spent_txt)} <span style="color:{styles.COLORS['text_secondary']};font-weight:400;">/ {styles.esc(limit_txt)}</span>
                            </div>
                        </div>
                        <div class="sw-progress-track">
                            <div class="sw-progress-fill" style="width:{bar_w:.1f}%;background:{bar_color};"></div>
                        </div>
                        <div style="display:flex;justify-content:space-between;font-size:12px;color:{styles.COLORS['text_secondary']};">
                            <span>{util:.1f}% utilized</span>
                            <span>{styles.esc(rem_label)}</span>
                        </div>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )
            else:
                st.markdown(
                    f'<p class="sw-section-sub">No overall budget configured for {styles.esc(month_label)}. '
                    f'Recorded expenses this month: <strong>{styles.esc(styles.format_paise(overall_status["spent_paise"], currency))}</strong>.</p>',
                    unsafe_allow_html=True,
                )

        with ov_right:
            default_overall = (
                float(backend.paise_to_rupees(overall_budget["budget_limit_paise"]))
                if overall_budget is not None
                else 50000.0
            )
            with st.form("overall_budget_form"):
                overall_limit = st.number_input(
                    f"Overall {calendar.month_abbr[sel_month]} Limit *",
                    min_value=0.0,
                    value=default_overall,
                    step=1000.0,
                    format="%.2f",
                )
                if st.form_submit_button("Save Monthly Budget", type="primary", width="stretch"):
                    if overall_limit <= 0:
                        st.error("Monthly limit must be greater than 0.00.")
                    else:
                        try:
                            backend.set_monthly_budget(month_str, Decimal(f"{overall_limit:.2f}"))
                            st.cache_data.clear()
                            st.toast(f"Overall budget saved for {month_label}.", icon="✅")
                            st.rerun()
                        except SpendWiseError as exc:
                            st.error(str(exc))

    # Category-level budgets section
    expense_categories = [c["name"] for c in backend.get_expense_categories()]
    progress_list = database.get_budget_progress(sel_year, sel_month)
    total_budgeted = sum(item["monthly_limit"] for item in progress_list)
    total_spent_budgeted = sum(item["spent"] for item in progress_list)
    total_remaining = total_budgeted - total_spent_budgeted

    st.markdown(
        f"""
        <div class="sw-metrics-grid-3">
            {styles.metric_card_html(
                "Category Budgets Total",
                styles.format_currency(total_budgeted, currency),
                "◔",
                styles.COLORS["primary_tint"],
                styles.COLORS["primary"],
                f"{len(progress_list)} of {len(expense_categories)} expense categories budgeted",
                "neutral",
            )}
            {styles.metric_card_html(
                f"Budgeted Spend ({calendar.month_abbr[sel_month]})",
                styles.format_currency(total_spent_budgeted, currency),
                "↙",
                styles.COLORS["warning_bg"],
                styles.COLORS["warning"],
                (
                    f"{(total_spent_budgeted / total_budgeted) * 100:.1f}% of category budgets"
                    if total_budgeted > 0
                    else "No category limits set"
                ),
                "warning" if total_budgeted > 0 and total_spent_budgeted >= total_budgeted * 0.8 else "neutral",
            )}
            {styles.metric_card_html(
                "Category Headroom",
                styles.format_currency(total_remaining, currency, show_sign=True),
                "✓" if total_remaining >= 0 else "!",
                styles.COLORS["positive_bg"] if total_remaining >= 0 else styles.COLORS["negative_bg"],
                styles.COLORS["positive"] if total_remaining >= 0 else styles.COLORS["negative"],
                "Within category limits" if total_remaining >= 0 else "Over category limits",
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
                st.warning(f"Delete category budget for **{target['category']}**?")
                c1, c2, _ = st.columns([1, 1, 3])
                with c1:
                    if st.button("Yes, Delete", key="budget_del_yes", type="primary", width="stretch"):
                        database.delete_budget(target["id"])
                        st.session_state["confirm_del_budget_id"] = None
                        st.toast("Category budget removed.", icon="🗑")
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
            st.markdown('<p class="sw-section-title">Set Category Limit</p>', unsafe_allow_html=True)
            st.markdown(
                '<p class="sw-section-sub">Creating a limit for an existing category updates it.</p>',
                unsafe_allow_html=True,
            )
            with st.form("budget_upsert_form"):
                selected_cat = st.selectbox("Expense Category *", options=expense_categories)
                existing = next((b for b in progress_list if b["category"] == selected_cat), None)
                default_limit = float(existing["monthly_limit"]) if existing else 5000.0
                limit_val = st.number_input(
                    "Monthly Limit *",
                    min_value=0.0,
                    value=default_limit,
                    step=500.0,
                    format="%.2f",
                )
                submitted = st.form_submit_button("Save Category Limit", type="primary", width="stretch")
                if submitted:
                    if limit_val <= 0:
                        st.error("Monthly limit must be greater than 0.00.")
                    else:
                        try:
                            database.upsert_budget(selected_cat, limit_val)
                            st.toast(f"Category limit saved for {selected_cat}.", icon="✅")
                            st.rerun()
                        except SpendWiseError as exc:
                            st.error(str(exc))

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
                    '<p class="sw-section-sub">Expense categories with spending this month and no category limit set.</p>',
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
                f'<p class="sw-section-title">Category Progress · {styles.esc(month_label)}</p>',
                unsafe_allow_html=True,
            )
            if not progress_list:
                styles.render_empty_state(
                    "No category budgets configured yet",
                    "Use the form on the left to set your first category spending limit.",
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
