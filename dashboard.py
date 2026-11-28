"""Dashboard page integrated with SpendWise backend summary and reporting services."""

from __future__ import annotations

import calendar
from datetime import date
from typing import Callable

import plotly.graph_objects as go
import streamlit as st

import backend
import styles
import ui_database as database


def _build_sparkline_svg(values: list[float], stroke_color: str) -> str:
    """Create a minimal inline SVG trend line for investment history."""
    if len(values) < 2 or max(values) <= 0:
        return ""
    width, height = 104, 24
    min_v = min(values)
    max_v = max(values)
    span = max(max_v - min_v, 1.0)
    points: list[str] = []
    for idx, val in enumerate(values):
        x = round((idx / (len(values) - 1)) * (width - 6) + 3, 1)
        y = round(height - 4 - ((val - min_v) / span) * (height - 8), 1)
        points.append(f"{x},{y}")
    pts_str = " ".join(points)
    return (
        f'<svg width="{width}" height="{height}" viewBox="0 0 {width} {height}" '
        'aria-hidden="true" style="display:block;">'
        f'<polyline fill="none" stroke="{stroke_color}" stroke-width="2" '
        f'stroke-linecap="round" stroke-linejoin="round" points="{pts_str}" />'
        "</svg>"
    )


def _build_progress_ring_svg(pct: float, color: str) -> str:
    """Render an accessible circular SVG progress ring."""
    clamped = max(0.0, min(100.0, pct))
    radius = 22
    circumference = 2 * 3.14159265 * radius
    offset = circumference * (1 - clamped / 100.0)
    return (
        '<svg width="56" height="56" viewBox="0 0 56 56" role="img" '
        f'aria-label="Savings goal progress {clamped:.0f} percent" style="flex-shrink:0;">'
        '<circle cx="28" cy="28" r="22" fill="none" stroke="#EEF0F6" stroke-width="5.5" />'
        f'<circle cx="28" cy="28" r="22" fill="none" stroke="{color}" stroke-width="5.5" '
        f'stroke-linecap="round" stroke-dasharray="{circumference:.2f}" '
        f'stroke-dashoffset="{offset:.2f}" transform="rotate(-90 28 28)" />'
        f'<text x="28" y="32" text-anchor="middle" font-size="12" font-weight="600" '
        f'fill="{styles.COLORS["text_primary"]}">{clamped:.0f}%</text>'
        "</svg>"
    )


def _render_summary_cards(
    selected_year: int,
    selected_month: int,
    currency: str,
    navigate_to: Callable[..., None],
) -> backend.DashboardSummary:
    hide_balance = bool(st.session_state.get("hide_balance", False))
    target_ym = f"{selected_year:04d}-{selected_month:02d}"

    dash = backend.get_dashboard_summary(month=target_ym, recent_limit=6)
    acct = database.get_account_summary(selected_year, selected_month)
    monthly = database.get_monthly_summary(selected_year, selected_month)
    inv_summary = database.get_investments_summary()
    inv_trend = database.get_investment_monthly_trend(months=6)
    goals = database.get_goals()

    # Card 1: Account Balance
    bal_delta_pct = acct["balance_delta_pct"]
    if acct["transaction_count"] == 0:
        bal_trend = "• No transactions yet"
        bal_tone = "neutral"
    elif bal_delta_pct is not None:
        arrow = "▲" if bal_delta_pct >= 0 else "▼"
        bal_trend = f"{arrow} {bal_delta_pct:+.1f}% vs prior month"
        bal_tone = "positive" if bal_delta_pct >= 0 else "negative"
    else:
        bal_trend = f"{acct['transaction_count']} recorded entries"
        bal_tone = "neutral"

    bal_sub = (
        "Balance masked"
        if hide_balance
        else (
            f"Income {styles.format_paise(dash['total_income_paise'], currency)} · "
            f"Expenses {styles.format_paise(dash['total_expense_paise'], currency)}"
        )
    )
    card_1 = styles.metric_card_html(
        "Account Balance",
        styles.format_paise(dash["available_balance_paise"], currency, masked=hide_balance),
        "💼",
        styles.COLORS["primary_tint"],
        styles.COLORS["primary"],
        bal_trend,
        bal_tone,
        bal_sub,
    )

    # Card 2: Monthly Expenses
    prev_m_idx = (selected_month - 2) % 12 + 1
    prev_m_abbr = calendar.month_abbr[prev_m_idx]
    cur_m_abbr = calendar.month_abbr[selected_month]
    exp_pct = monthly["expense_change_pct"]
    if dash["monthly_expense_paise"] == 0 and monthly["prev_expense"] == 0:
        exp_trend = f"• No expenses in {cur_m_abbr}"
        exp_tone = "neutral"
    elif exp_pct is None:
        exp_trend = f"• First recorded month ({cur_m_abbr})"
        exp_tone = "neutral"
    elif exp_pct > 0:
        exp_trend = f"▲ +{exp_pct:.1f}% higher than {prev_m_abbr}"
        exp_tone = "negative"
    elif exp_pct < 0:
        exp_trend = f"▼ {abs(exp_pct):.1f}% lower than {prev_m_abbr}"
        exp_tone = "positive"
    else:
        exp_trend = f"• Unchanged vs {prev_m_abbr}"
        exp_tone = "neutral"

    card_2 = styles.metric_card_html(
        f"Monthly Expenses ({cur_m_abbr})",
        styles.format_paise(dash["monthly_expense_paise"], currency),
        "🧾",
        styles.COLORS["negative_bg"],
        styles.COLORS["negative"],
        exp_trend,
        exp_tone,
        f"Prior month ({prev_m_abbr}): {styles.format_currency(monthly['prev_expense'], currency)}",
    )

    # Card 3: Total Investments
    inv_vals = [p["cumulative"] for p in inv_trend]
    spark_svg = _build_sparkline_svg(inv_vals, styles.COLORS["purple"])
    top_inv = inv_summary["by_type"][0]["investment_type"] if inv_summary["by_type"] else "No holdings recorded"
    inv_trend_label = (
        f"↗ {inv_summary['count']} holding(s) tracked"
        if inv_summary["count"] > 0
        else "• Add holdings in Investments"
    )
    inv_tone = "positive" if inv_summary["count"] > 0 else "neutral"
    card_3 = f"""
    <div class="sw-metric-card">
        <div>
            <div class="sw-metric-top">
                <div class="sw-metric-label-row">
                    <span class="sw-icon-pill" style="background:{styles.COLORS['purple_bg']};color:{styles.COLORS['purple']};">📈</span>
                    <span class="sw-card-title">Total Investments</span>
                </div>
            </div>
            <div class="sw-metric-value">{styles.esc(styles.format_currency(inv_summary["total"], currency))}</div>
        </div>
        <div style="display:flex;align-items:flex-end;justify-content:space-between;gap:8px;">
            <div>
                <span class="sw-trend { 'sw-trend-pos' if inv_tone == 'positive' else 'sw-trend-neutral' }">{styles.esc(inv_trend_label)}</span>
                <div style="font-size:11px;color:{styles.COLORS['text_secondary']};margin-top:6px;">Top: {styles.esc(top_inv)}</div>
            </div>
            {spark_svg}
        </div>
    </div>
    """

    # Card 4: Savings Goal
    if goals:
        goal = goals[0]
        target = float(goal["target_amount"])
        saved = float(goal["current_amount"])
        pct = (saved / target) * 100.0 if target > 0 else 0.0
        ring_color = styles.COLORS["positive"] if pct >= 100.0 else styles.COLORS["primary"]
        ring_svg = _build_progress_ring_svg(pct, ring_color)
        status_txt = "✓ Goal reached" if pct >= 100.0 else f"Target: {styles.format_currency(target, currency, decimals=0)}"
        tone_cls = "sw-trend-pos" if pct >= 100.0 else "sw-trend-warn"
        card_4 = f"""
        <div class="sw-metric-card">
            <div class="sw-metric-top">
                <div class="sw-metric-label-row">
                    <span class="sw-icon-pill" style="background:{styles.COLORS['warning_bg']};color:{styles.COLORS['warning']};">🎯</span>
                    <span class="sw-card-title">Savings Goal</span>
                </div>
            </div>
            <div style="display:flex;align-items:center;justify-content:space-between;gap:10px;">
                <div style="min-width:0;">
                    <div style="font-size:13px;font-weight:600;color:{styles.COLORS['text_primary']};white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">{styles.esc(goal['name'])}</div>
                    <div class="sw-metric-value" style="font-size:20px;margin:4px 0 6px 0;">{styles.esc(styles.format_currency(saved, currency, decimals=0))}</div>
                    <span class="sw-trend {tone_cls}">{styles.esc(status_txt)}</span>
                </div>
                {ring_svg}
            </div>
        </div>
        """
    else:
        card_4 = styles.metric_card_html(
            "Savings Goal",
            styles.format_currency(0.0, currency),
            "🎯",
            styles.COLORS["warning_bg"],
            styles.COLORS["warning"],
            "• No goal created yet",
            "neutral",
            "Set a target in Goals to track progress",
        )

    st.markdown(
        f'<div class="sw-metrics-grid">{card_1}{card_2}{card_3}{card_4}</div>',
        unsafe_allow_html=True,
    )

    budget_status = dash["budget_status"]
    if budget_status["has_budget"] and budget_status["alerts"]:
        util = budget_status["utilization_pct"] or 0.0
        if budget_status["is_overspent"]:
            st.error(
                f"Overall {cur_m_abbr} budget exceeded ({util:.1f}% used: "
                f"{styles.format_paise(budget_status['spent_paise'], currency)} of "
                f"{styles.format_paise(budget_status['budget_paise'] or 0, currency)})."
            )
        else:
            st.warning(
                f"Overall {cur_m_abbr} budget is at {util:.1f}% "
                f"({styles.format_paise(budget_status['remaining_paise'] or 0, currency)} remaining)."
            )

    if not goals:
        _, cta_col = st.columns([3, 1])
        with cta_col:
            if st.button("🎯 Create your first Savings Goal", key="dash_create_goal_cta", width="stretch"):
                navigate_to("Goals")
                st.rerun()

    return dash


def _render_monthly_expenses_chart(
    selected_year: int,
    selected_month: int,
    currency: str,
    navigate_to: Callable[..., None],
) -> None:
    with st.container(border=True):
        h_left, h_right = st.columns([1.8, 1], vertical_alignment="center")
        with h_left:
            st.markdown('<p class="sw-section-title">Monthly Expenses</p>', unsafe_allow_html=True)
        with h_right:
            period_choice = st.selectbox(
                "Period",
                options=["Last 6 months", "This year"],
                key="dash_bar_period",
                label_visibility="collapsed",
            )

        if period_choice == "Last 6 months":
            series = database.get_monthly_series(months=6, end_year=selected_year, end_month=selected_month)
            prev_series = database.get_monthly_series(
                months=6,
                end_year=selected_year if selected_month > 6 else selected_year - 1,
                end_month=((selected_month - 7) % 12) + 1,
            )
            prev_total = sum(p["expense"] for p in prev_series)
        else:
            series = database.get_year_monthly_series(selected_year)
            prev_series = database.get_year_monthly_series(selected_year - 1)
            prev_total = sum(p["expense"] for p in prev_series)

        total_period = sum(p["expense"] for p in series)
        active_months = sum(1 for p in series if p["expense"] > 0)
        avg_spend = (total_period / active_months) if active_months > 0 else 0.0

        delta_note = ""
        if prev_total > 0 and total_period > 0:
            pct = ((total_period - prev_total) / prev_total) * 100.0
            direction = "higher" if pct > 0 else "lower"
            delta_note = f" · {abs(pct):.1f}% {direction} vs prior period"

        st.markdown(
            f'<p class="sw-section-sub">Total: {styles.esc(styles.format_currency(total_period, currency))} · '
            f'Avg/active month: {styles.esc(styles.format_currency(avg_spend, currency))}{styles.esc(delta_note)}</p>',
            unsafe_allow_html=True,
        )

        if total_period <= 0:
            styles.render_empty_state(
                "No monthly expenses recorded yet",
                "Add your first expense transaction to visualize monthly spending patterns.",
                "📊",
            )
            if st.button("➕ Add First Expense", key="dash_chart_add_exp", type="primary"):
                navigate_to("All Expenses", open_add_tx=True)
                st.rerun()
            return

        labels = [p["short_label"] if period_choice == "This year" else p["label"] for p in series]
        expenses = [p["expense"] for p in series]
        max_val = max(expenses) if expenses else 100.0
        tickvals, ticktext = styles.build_indian_y_ticks(max_val * 1.12, currency=currency)
        y_ceiling = tickvals[-1] if tickvals else max_val * 1.15

        fig = go.Figure()
        fig.add_trace(
            go.Bar(
                x=labels,
                y=[y_ceiling] * len(labels),
                marker=dict(color="#F1F3FA", line=dict(width=0)),
                hoverinfo="skip",
                showlegend=False,
            )
        )
        bar_colors = [
            styles.COLORS["primary"] if (p["year"] == selected_year and p["month"] == selected_month) else "#8089F7"
            for p in series
        ]
        hover_texts = [
            f"<b>{p['label']}</b><br>Expenses: {styles.format_currency(p['expense'], currency)}<br>"
            f"Income: {styles.format_currency(p['income'], currency)}"
            for p in series
        ]
        fig.add_trace(
            go.Bar(
                x=labels,
                y=expenses,
                marker=dict(color=bar_colors, line=dict(width=0)),
                hovertext=hover_texts,
                hoverinfo="text",
                showlegend=False,
            )
        )
        fig.update_layout(barmode="overlay", bargap=0.38)
        styles.apply_plotly_layout(fig, height=295, show_legend=False)
        fig.update_yaxes(range=[0, y_ceiling], tickvals=tickvals, ticktext=ticktext)
        st.plotly_chart(fig, width="stretch", config={"displayModeBar": False})


def _render_top_categories_chart(selected_year: int, selected_month: int, currency: str) -> None:
    with st.container(border=True):
        h_left, h_right = st.columns([1.4, 1], vertical_alignment="center")
        with h_left:
            st.markdown('<p class="sw-section-title">Top Categories</p>', unsafe_allow_html=True)
        with h_right:
            cat_period = st.selectbox(
                "Category period",
                options=["This month", "Last 3 months", "All time"],
                key="dash_cat_period",
                label_visibility="collapsed",
            )

        if cat_period == "This month":
            last_day = calendar.monthrange(selected_year, selected_month)[1]
            start_iso = f"{selected_year:04d}-{selected_month:02d}-01"
            end_iso = f"{selected_year:04d}-{selected_month:02d}-{last_day:02d}"
        elif cat_period == "Last 3 months":
            idx = selected_year * 12 + (selected_month - 1) - 2
            s_year, s_month_zero = divmod(idx, 12)
            s_month = s_month_zero + 1
            last_day = calendar.monthrange(selected_year, selected_month)[1]
            start_iso = f"{s_year:04d}-{s_month:02d}-01"
            end_iso = f"{selected_year:04d}-{selected_month:02d}-{last_day:02d}"
        else:
            start_iso, end_iso = "1900-01-01", "9999-12-31"

        summary = backend.get_category_expense_summary(start_iso, end_iso)
        categories = summary["categories"]
        grand_total = float(backend.paise_to_rupees(summary["total_expense_paise"]))

        st.markdown(
            f'<p class="sw-section-sub">Spending distribution · {styles.esc(cat_period)}</p>',
            unsafe_allow_html=True,
        )

        if not categories or grand_total <= 0:
            styles.render_empty_state(
                "No category spending yet",
                "Expense categories will appear here once transactions are recorded.",
                "🍩",
            )
            return

        labels = [item["category_name"] for item in categories]
        values = [float(backend.paise_to_rupees(item["amount_paise"])) for item in categories]
        colors = [styles.get_category_meta(cat)["color"] for cat in labels]
        hover_texts = [
            f"<b>{item['category_name']}</b><br>"
            f"{styles.format_paise(item['amount_paise'], currency)} ({item['percentage_formatted']})"
            for item in categories
        ]

        fig = go.Figure(
            data=[
                go.Pie(
                    labels=labels,
                    values=values,
                    hole=0.66,
                    marker=dict(colors=colors, line=dict(color="#FFFFFF", width=2)),
                    textinfo="none",
                    hovertext=hover_texts,
                    hoverinfo="text",
                    sort=False,
                )
            ]
        )
        styles.apply_plotly_layout(fig, height=205, show_legend=False)
        fig.update_layout(
            margin=dict(l=4, r=4, t=4, b=4),
            annotations=[
                dict(
                    text=(
                        f"<span style='font-size:11px;color:{styles.COLORS['text_secondary']}'>Total</span><br>"
                        f"<span style='font-size:14px;font-weight:600;color:{styles.COLORS['text_primary']}'>"
                        f"{styles.format_currency(grand_total, currency, decimals=0)}</span>"
                    ),
                    x=0.5,
                    y=0.5,
                    font=dict(family=styles.FONT_STACK),
                    showarrow=False,
                )
            ],
        )
        st.plotly_chart(fig, width="stretch", config={"displayModeBar": False})

        legend_rows = []
        for item in categories:
            cat = item["category_name"]
            color = styles.get_category_meta(cat)["color"]
            amt_txt = styles.format_paise(item["amount_paise"], currency)
            legend_rows.append(
                f"""
                <div class="sw-legend-row">
                    <div class="sw-legend-left">
                        <span class="sw-dot" style="background:{color};"></span>
                        <span>{styles.esc(cat)}</span>
                    </div>
                    <div class="sw-legend-val">
                        {styles.esc(amt_txt)} <span style="color:{styles.COLORS['text_secondary']};font-weight:400;">({float(item['percentage']):.0f}%)</span>
                    </div>
                </div>
                """
            )
        st.markdown("".join(legend_rows), unsafe_allow_html=True)


def _render_recent_transactions(
    recent: list[backend.Transaction],
    currency: str,
    navigate_to: Callable[..., None],
) -> None:
    with st.container(border=True):
        h_left, h_right = st.columns([2.2, 1], vertical_alignment="center")
        with h_left:
            st.markdown('<p class="sw-section-title">Recent Transactions</p>', unsafe_allow_html=True)
            st.markdown('<p class="sw-section-sub">Newest entries across all categories</p>', unsafe_allow_html=True)
        with h_right:
            if st.button("View all →", key="dash_view_all_tx", width="stretch"):
                navigate_to("All Expenses")
                st.rerun()

        if not recent:
            styles.render_empty_state(
                "No transactions yet",
                "Record your first income or expense to populate recent activity.",
                "🧾",
            )
            if st.button("➕ Add Transaction", key="dash_recent_add_btn", type="primary"):
                navigate_to("All Expenses", open_add_tx=True)
                st.rerun()
            return

        rows_html: list[str] = []
        for tx in recent:
            is_inc = tx["transaction_type"] == "income"
            amt_cls = "sw-amount-pos" if is_inc else "sw-amount-neg"
            amt_txt = styles.format_paise(
                tx["amount_paise"] if is_inc else -tx["amount_paise"],
                currency=currency,
                show_sign=True,
            )
            rows_html.append(
                "<tr>"
                f"<td><strong>{styles.esc(tx['title'])}</strong></td>"
                f"<td>{styles.category_badge_html(tx['category_name'])}</td>"
                f"<td style='color:{styles.COLORS['text_secondary']};white-space:nowrap;'>{styles.esc(styles.format_date_display(tx['transaction_date']))}</td>"
                f"<td>{styles.type_badge_html(tx['transaction_type'])}</td>"
                f"<td class='{amt_cls}' style='text-align:right;'>{styles.esc(amt_txt)}</td>"
                "</tr>"
            )

        st.markdown(
            f"""
            <div class="sw-table-wrap">
                <table class="sw-table">
                    <thead>
                        <tr>
                            <th>Transaction</th>
                            <th>Category</th>
                            <th>Date</th>
                            <th>Type</th>
                            <th style="text-align:right;">Amount</th>
                        </tr>
                    </thead>
                    <tbody>{"".join(rows_html)}</tbody>
                </table>
            </div>
            """,
            unsafe_allow_html=True,
        )


def _render_bills_preview(currency: str, navigate_to: Callable[..., None]) -> None:
    with st.container(border=True):
        h_left, h_right = st.columns([1.6, 1], vertical_alignment="center")
        with h_left:
            st.markdown('<p class="sw-section-title">Bills & Subscriptions</p>', unsafe_allow_html=True)
            st.markdown('<p class="sw-section-sub">Upcoming & due commitments</p>', unsafe_allow_html=True)
        with h_right:
            if st.button("Manage →", key="dash_manage_bills", width="stretch"):
                navigate_to("Bills & Subscriptions")
                st.rerun()

        bills = database.get_bills()[:5]
        if not bills:
            styles.render_empty_state(
                "No recurring bills added",
                "Track rent, utilities, and subscriptions to stay ahead of due dates.",
                "📅",
            )
            if st.button("➕ Add Bill", key="dash_add_bill_btn"):
                navigate_to("Bills & Subscriptions")
                st.rerun()
            return

        items_html: list[str] = []
        for bill in bills:
            items_html.append(
                f"""
                <div style="display:flex;align-items:center;justify-content:space-between;gap:10px;
                            padding:10px 0;border-bottom:1px solid #F1F3F8;">
                    <div style="min-width:0;">
                        <div style="font-size:13px;font-weight:600;color:{styles.COLORS['text_primary']};
                                    white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">
                            {styles.esc(bill['name'])}
                        </div>
                        <div style="font-size:11px;color:{styles.COLORS['text_secondary']};margin-top:2px;">
                            {styles.esc(bill['billing_cycle'])} · Due {styles.esc(styles.format_date_display(bill['next_due_date']))}
                        </div>
                    </div>
                    <div style="text-align:right;flex-shrink:0;">
                        <div style="font-size:13px;font-weight:600;color:{styles.COLORS['text_primary']};font-variant-numeric:tabular-nums;">
                            {styles.esc(styles.format_currency(bill['amount'], currency))}
                        </div>
                        <div style="margin-top:3px;">{styles.status_badge_html(bill['status'])}</div>
                    </div>
                </div>
                """
            )
        st.markdown("".join(items_html), unsafe_allow_html=True)


def render(currency: str = "INR", navigate_to: Callable[..., None] | None = None) -> None:
    """Render the main SpendWise dashboard."""
    if navigate_to is None:
        def navigate_to(page_name: str, **kwargs: object) -> None:
            st.session_state["active_page"] = page_name

    available_months = database.get_available_months()
    today = date.today()
    default_pair = (today.year, today.month)
    if default_pair not in available_months:
        available_months.insert(0, default_pair)

    ctrl_left, ctrl_month, ctrl_eye = st.columns([2.2, 1.05, 0.95], vertical_alignment="center")
    with ctrl_left:
        st.markdown(
            '<p style="font-size:15px;font-weight:600;margin:0;">Financial Overview</p>',
            unsafe_allow_html=True,
        )
    with ctrl_month:
        selected_ym = st.selectbox(
            "Dashboard Month",
            options=available_months,
            format_func=lambda ym: f"{calendar.month_name[ym[1]]} {ym[0]}",
            key="dash_selected_month",
            label_visibility="collapsed",
        )
    with ctrl_eye:
        eye_label = "👁 Show Balance" if st.session_state.get("hide_balance") else "🙈 Hide Balance"
        if st.button(eye_label, key="dash_toggle_balance", width="stretch"):
            st.session_state["hide_balance"] = not bool(st.session_state.get("hide_balance", False))
            st.rerun()

    sel_year, sel_month = selected_ym
    dash = _render_summary_cards(sel_year, sel_month, currency, navigate_to)

    chart_left, chart_right = st.columns([1.45, 1], gap="medium")
    with chart_left:
        _render_monthly_expenses_chart(sel_year, sel_month, currency, navigate_to)
    with chart_right:
        _render_top_categories_chart(sel_year, sel_month, currency)

    bottom_left, bottom_right = st.columns([1.6, 1], gap="medium")
    with bottom_left:
        _render_recent_transactions(dash["recent_transactions"], currency, navigate_to)
    with bottom_right:
        _render_bills_preview(currency, navigate_to)
