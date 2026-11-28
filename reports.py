"""Insights & Analytics reporting pages wired to backend report services."""

from __future__ import annotations

import calendar
from datetime import date, timedelta

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import backend
import styles
import ui_database as database


def _period_bounds(period_label: str) -> tuple[date, date]:
    today = date.today()
    if period_label == "This Month":
        return date(today.year, today.month, 1), today
    if period_label == "Last 3 Months":
        idx = today.year * 12 + (today.month - 1) - 2
        y, mz = divmod(idx, 12)
        return date(y, mz + 1, 1), today
    if period_label == "Last 6 Months":
        idx = today.year * 12 + (today.month - 1) - 5
        y, mz = divmod(idx, 12)
        return date(y, mz + 1, 1), today
    if period_label == "This Year":
        return date(today.year, 1, 1), today
    return date(1900, 1, 1), date(9999, 12, 31)


def render_insights(currency: str = "INR") -> None:
    """Render descriptive, data-grounded Insights via ``backend.report_service``."""
    styles.render_page_header(
        "Spending Insights",
        "Descriptive summaries of your recorded income, expenses, category concentration, budgets, and bills.",
    )

    _, p_col = st.columns([2.6, 1])
    with p_col:
        period_choice = st.selectbox(
            "Insights Period",
            options=["This Month", "Last 3 Months", "Last 6 Months", "This Year", "All Time"],
            index=2,
            key="insights_period",
            label_visibility="collapsed",
        )

    start_d, end_d = _period_bounds(period_choice)
    dr_summary = backend.get_date_range_summary(start_d, end_d)

    if dr_summary["transaction_count"] == 0:
        with st.container(border=True):
            styles.render_empty_state(
                "No transactions in this period",
                "Record transactions or adjust the period filter to view descriptive insights.",
                "✦",
            )
        return

    income_paise = dr_summary["income_paise"]
    expense_paise = dr_summary["expense_paise"]
    net_paise = dr_summary["net_paise"]
    savings_rate = (net_paise / income_paise) * 100.0 if income_paise > 0 else None

    expense_breakdown = dr_summary["expense_breakdown"]
    top_cat = expense_breakdown[0] if expense_breakdown else None

    st.markdown(
        f"""
        <div class="sw-metrics-grid">
            {styles.metric_card_html(
                "Recorded Income",
                styles.format_paise(income_paise, currency),
                "↗",
                styles.COLORS["positive_bg"],
                styles.COLORS["positive"],
                f"{dr_summary['income_count']} income transactions",
                "positive" if income_paise > 0 else "neutral",
            )}
            {styles.metric_card_html(
                "Recorded Expenses",
                styles.format_paise(expense_paise, currency),
                "↙",
                styles.COLORS["negative_bg"],
                styles.COLORS["negative"],
                f"{dr_summary['expense_count']} expense transactions",
                "negative" if expense_paise > 0 else "neutral",
            )}
            {styles.metric_card_html(
                "Net Savings",
                styles.format_paise(net_paise, currency, show_sign=True),
                "💎",
                styles.COLORS["primary_tint"],
                styles.COLORS["primary"],
                f"Savings rate: {savings_rate:.1f}%" if savings_rate is not None else "No income in period",
                "positive" if net_paise > 0 else ("negative" if net_paise < 0 else "neutral"),
            )}
            {styles.metric_card_html(
                "Highest Expense Category",
                top_cat["category_name"] if top_cat else "None",
                "🏷",
                styles.COLORS["warning_bg"],
                styles.COLORS["warning"],
                (
                    f"{styles.format_paise(top_cat['amount_paise'], currency)} ({top_cat['percentage_formatted']})"
                    if top_cat and expense_paise > 0
                    else "No expenses recorded"
                ),
                "neutral",
            )}
        </div>
        """,
        unsafe_allow_html=True,
    )

    c_left, c_right = st.columns(2, gap="medium")
    with c_left:
        with st.container(border=True):
            st.markdown('<p class="sw-section-title">Category Breakdown Summary</p>', unsafe_allow_html=True)
            st.markdown(
                f'<p class="sw-section-sub">Observed spending across categories ({styles.esc(period_choice)})</p>',
                unsafe_allow_html=True,
            )
            if not expense_breakdown or expense_paise <= 0:
                styles.render_empty_state("No expenses recorded", "No expense categories to summarize.", "🏷")
            else:
                for item in expense_breakdown:
                    share = float(item["percentage"])
                    color = styles.get_category_meta(item["category_name"])["color"]
                    st.markdown(
                        f"""
                        <div style="margin-bottom:12px;">
                            <div style="display:flex;justify-content:space-between;align-items:center;font-size:13px;">
                                {styles.category_badge_html(item['category_name'])}
                                <span style="font-weight:600;color:{styles.COLORS['text_primary']};font-variant-numeric:tabular-nums;">
                                    {styles.esc(styles.format_paise(item['amount_paise'], currency))} ({share:.1f}%)
                                </span>
                            </div>
                            <div class="sw-progress-track">
                                <div class="sw-progress-fill" style="width:{share:.1f}%;background:{color};"></div>
                            </div>
                        </div>
                        """,
                        unsafe_allow_html=True,
                    )

    with c_right:
        with st.container(border=True):
            st.markdown('<p class="sw-section-title">Observed Period Highlights</p>', unsafe_allow_html=True)
            st.markdown(
                '<p class="sw-section-sub">Factual takeaways computed directly via backend report services</p>',
                unsafe_allow_html=True,
            )

            today = date.today()
            cur_ym = f"{today.year:04d}-{today.month:02d}"
            cur_month_report = backend.get_monthly_report(cur_ym)
            cur_month = database.get_monthly_summary(today.year, today.month)
            budgets_prog = database.get_budget_progress(today.year, today.month)
            bills = database.get_bills()
            upcoming_30 = [
                b for b in bills
                if b["status"] in ("Upcoming", "Overdue")
                and b["next_due_date"] <= (today + timedelta(days=30)).isoformat()
            ]

            highlights: list[str] = []
            if cur_month["expense_change_pct"] is not None:
                pct = cur_month["expense_change_pct"]
                direction = "above" if pct > 0 else "below"
                highlights.append(
                    f"Spending in {calendar.month_name[today.month]} is **{abs(pct):.1f}% {direction}** "
                    f"the previous month ({styles.format_paise(cur_month_report['expense_paise'], currency)} vs "
                    f"{styles.format_currency(cur_month['prev_expense'], currency)})."
                )
            else:
                highlights.append(
                    f"Recorded expenses in {calendar.month_name[today.month]} total "
                    f"**{styles.format_paise(cur_month_report['expense_paise'], currency)}**."
                )

            if top_cat and expense_paise > 0:
                highlights.append(
                    f"**{top_cat['category_name']}** accounts for **{top_cat['percentage_formatted']}** "
                    f"of expenses across **{top_cat['transaction_count']}** transaction(s) in the selected window."
                )

            overall_b = cur_month_report["budget_status"]
            if overall_b["has_budget"]:
                highlights.append(
                    f"Overall {calendar.month_abbr[today.month]} budget is **{overall_b['utilization_pct']:.1f}%** used "
                    f"({styles.format_paise(overall_b['spent_paise'], currency)} of "
                    f"{styles.format_paise(overall_b['budget_paise'] or 0, currency)})."
                )
            elif budgets_prog:
                over_cnt = sum(1 for b in budgets_prog if b["status"] == "Over budget")
                near_cnt = sum(1 for b in budgets_prog if b["status"] == "Near limit")
                on_track_cnt = sum(1 for b in budgets_prog if b["status"] == "On track")
                highlights.append(
                    f"Category budgets this month: **{on_track_cnt}** on track, **{near_cnt}** near limit, "
                    f"and **{over_cnt}** over budget."
                )
            else:
                highlights.append("No monthly overall or category budgets are currently configured.")

            if upcoming_30:
                due_sum = sum(b["amount"] for b in upcoming_30)
                highlights.append(
                    f"**{len(upcoming_30)}** upcoming or overdue bill(s) total "
                    f"**{styles.format_currency(due_sum, currency)}** within the next 30 days."
                )
            else:
                highlights.append("No bills due within the next 30 days.")

            for bullet in highlights:
                st.markdown(f"- {bullet}")


def render_analytics(currency: str = "INR") -> None:
    """Render interactive Analytics charts, backend trends DataFrame, and CSV export."""
    styles.render_page_header(
        "Analytics & Reports",
        "Compare income versus expenses, inspect net savings trends, and export filtered reports.",
    )

    all_categories = sorted({c["name"] for c in backend.get_categories()})

    with st.container(border=True):
        c1, c2, c3 = st.columns([1.2, 1.8, 1.0], vertical_alignment="bottom")
        with c1:
            months_window = st.selectbox(
                "Time Horizon",
                options=[3, 6, 12],
                index=1,
                format_func=lambda m: f"Last {m} months",
                key="analytics_months_window",
            )
        with c2:
            selected_cats = st.multiselect(
                "Filter Categories",
                options=all_categories,
                default=all_categories,
                key="analytics_categories",
            )
        with c3:
            all_txs = database.get_transactions()
            filtered_for_csv = [t for t in all_txs if t["category_name"] in selected_cats] if selected_cats else []
            csv_cols = ["id", "title", "amount", "category_name", "transaction_type", "transaction_date", "notes"]
            csv_data = (
                pd.DataFrame(filtered_for_csv)[csv_cols].to_csv(index=False).encode("utf-8")
                if filtered_for_csv
                else b"id,title,amount,category_name,transaction_type,transaction_date,notes\n"
            )
            st.download_button(
                "⬇ Export CSV",
                data=csv_data,
                file_name=f"spendwise_report_{date.today().isoformat()}.csv",
                mime="text/csv",
                width="stretch",
                disabled=not bool(filtered_for_csv),
            )

    if not selected_cats:
        with st.container(border=True):
            styles.render_empty_state(
                "No categories selected",
                "Select at least one category above to display analytics charts.",
                "📊",
            )
        return

    series = database.get_monthly_series(months=months_window)
    start_ym = series[0]["ym"]
    end_ym = series[-1]["ym"]
    start_iso = f"{start_ym}-01"
    end_year, end_month = map(int, end_ym.split("-"))
    end_iso = f"{end_ym}-{calendar.monthrange(end_year, end_month)[1]:02d}"

    raw_txs = database.get_transactions(start_date=start_iso, end_date=end_iso)
    txs = [t for t in raw_txs if t["category_name"] in selected_cats]

    if not txs:
        with st.container(border=True):
            styles.render_empty_state(
                "No data in selected range",
                "Add transactions or expand the time horizon and category filters.",
                "📈",
            )
        return

    # Aggregate filtered transactions by month (or use full backend trends when all categories selected)
    all_selected = set(selected_cats) == set(all_categories)
    if all_selected:
        labels = [p["label"] for p in series]
        incomes = [p["income"] for p in series]
        expenses = [p["expense"] for p in series]
        nets = [p["net"] for p in series]
    else:
        month_agg: dict[str, dict[str, float]] = {
            p["ym"]: {"label": p["label"], "income": 0.0, "expense": 0.0} for p in series
        }
        for t in txs:
            ym = t["transaction_date"][:7]
            if ym in month_agg:
                if t["transaction_type"] == "Income":
                    month_agg[ym]["income"] += float(t["amount"])
                else:
                    month_agg[ym]["expense"] += float(t["amount"])
        labels = [month_agg[p["ym"]]["label"] for p in series]
        incomes = [round(month_agg[p["ym"]]["income"], 2) for p in series]
        expenses = [round(month_agg[p["ym"]]["expense"], 2) for p in series]
        nets = [round(inc - exp, 2) for inc, exp in zip(incomes, expenses)]

    cum_savings: list[float] = []
    running = 0.0
    for n in nets:
        running = round(running + n, 2)
        cum_savings.append(running)

    chart_a, chart_b = st.columns(2, gap="medium")
    with chart_a:
        with st.container(border=True):
            st.markdown('<p class="sw-section-title">Income vs. Expenses</p>', unsafe_allow_html=True)
            st.markdown('<p class="sw-section-sub">Monthly cash inflow compared against spending</p>', unsafe_allow_html=True)
            max_y = max(max(incomes, default=0), max(expenses, default=0), 100.0)
            tickvals, ticktext = styles.build_indian_y_ticks(max_y * 1.12, currency=currency)
            fig_iv = go.Figure(
                data=[
                    go.Bar(
                        name="Income",
                        x=labels,
                        y=incomes,
                        marker_color=styles.COLORS["positive"],
                        hovertext=[f"Income ({l}): {styles.format_currency(v, currency)}" for l, v in zip(labels, incomes)],
                        hoverinfo="text",
                    ),
                    go.Bar(
                        name="Expense",
                        x=labels,
                        y=expenses,
                        marker_color=styles.COLORS["negative"],
                        hovertext=[f"Expense ({l}): {styles.format_currency(v, currency)}" for l, v in zip(labels, expenses)],
                        hoverinfo="text",
                    ),
                ]
            )
            fig_iv.update_layout(barmode="group", bargap=0.28, legend=dict(orientation="h", y=1.12, x=0))
            styles.apply_plotly_layout(fig_iv, height=300, show_legend=True)
            fig_iv.update_yaxes(tickvals=tickvals, ticktext=ticktext)
            st.plotly_chart(fig_iv, width="stretch", config={"displayModeBar": False})

    with chart_b:
        with st.container(border=True):
            st.markdown('<p class="sw-section-title">Savings Trend</p>', unsafe_allow_html=True)
            st.markdown('<p class="sw-section-sub">Monthly net balance & cumulative savings trajectory</p>', unsafe_allow_html=True)
            fig_sav = go.Figure()
            fig_sav.add_trace(
                go.Scatter(
                    name="Cumulative Net",
                    x=labels,
                    y=cum_savings,
                    mode="lines+markers",
                    line=dict(color=styles.COLORS["primary"], width=2.5),
                    marker=dict(size=7, color=styles.COLORS["primary"]),
                    fill="tozeroy",
                    fillcolor="rgba(89, 101, 245, 0.10)",
                    hovertext=[f"{l}<br>Cumulative Net: {styles.format_currency(v, currency, show_sign=True)}" for l, v in zip(labels, cum_savings)],
                    hoverinfo="text",
                )
            )
            fig_sav.add_trace(
                go.Bar(
                    name="Monthly Net",
                    x=labels,
                    y=nets,
                    marker_color=[styles.COLORS["positive"] if n >= 0 else styles.COLORS["negative"] for n in nets],
                    opacity=0.65,
                    hovertext=[f"{l}<br>Monthly Net: {styles.format_currency(v, currency, show_sign=True)}" for l, v in zip(labels, nets)],
                    hoverinfo="text",
                )
            )
            fig_sav.update_layout(legend=dict(orientation="h", y=1.12, x=0))
            styles.apply_plotly_layout(fig_sav, height=300, show_legend=True)
            st.plotly_chart(fig_sav, width="stretch", config={"displayModeBar": False})

    cat_col, table_col = st.columns([1.05, 1.35], gap="medium")
    with cat_col:
        with st.container(border=True):
            st.markdown('<p class="sw-section-title">Category Spend Comparison</p>', unsafe_allow_html=True)
            cat_map: dict[str, float] = {}
            for t in txs:
                if t["transaction_type"] == "Expense":
                    cat_map[t["category_name"]] = cat_map.get(t["category_name"], 0.0) + float(t["amount"])
            if not cat_map:
                styles.render_empty_state("No expenses", "No expense entries in this selection.", "📊")
            else:
                sorted_cats = sorted(cat_map.items(), key=lambda kv: kv[1])
                c_names = [k for k, _ in sorted_cats]
                c_vals = [round(v, 2) for _, v in sorted_cats]
                c_colors = [styles.get_category_meta(k)["color"] for k in c_names]
                fig_cat = go.Figure(
                    go.Bar(
                        x=c_vals,
                        y=c_names,
                        orientation="h",
                        marker_color=c_colors,
                        text=[styles.format_currency(v, currency, decimals=0) for v in c_vals],
                        textposition="auto",
                        hovertext=[f"{k}: {styles.format_currency(v, currency)}" for k, v in sorted_cats],
                        hoverinfo="text",
                    )
                )
                styles.apply_plotly_layout(fig_cat, height=280, show_legend=False)
                fig_cat.update_xaxes(showgrid=True, gridcolor="#EFF1F6")
                fig_cat.update_yaxes(showgrid=False)
                st.plotly_chart(fig_cat, width="stretch", config={"displayModeBar": False})

    with table_col:
        with st.container(border=True):
            st.markdown('<p class="sw-section-title">Monthly Summary Table</p>', unsafe_allow_html=True)
            table_rows = [
                {
                    "Month": lbl,
                    "Income": styles.format_currency(inc, currency),
                    "Expenses": styles.format_currency(exp, currency),
                    "Net Savings": styles.format_currency(net, currency, show_sign=True),
                    "Cumulative": styles.format_currency(cum, currency, show_sign=True),
                }
                for lbl, inc, exp, net, cum in reversed(list(zip(labels, incomes, expenses, nets, cum_savings)))
            ]
            df = pd.DataFrame(table_rows)
            st.dataframe(df, width="stretch", hide_index=True, height=280)
