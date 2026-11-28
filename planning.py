"""Bills & Subscriptions, Investments, Goals, and safe Payment Cards pages."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

import plotly.graph_objects as go
import streamlit as st

from ui_database import (
    BILL_CYCLES,
    BILL_STATUSES,
    CARD_NETWORKS,
    CARD_TYPES,
    INVESTMENT_TYPES,
    ValidationError,
)
from backend.exceptions import SpendWiseError
import styles
import ui_database as database


# ---------------------------------------------------------------------------
# Bills & Subscriptions
# ---------------------------------------------------------------------------


def _monthly_equivalent(amount: float, cycle: str) -> float:
    if cycle == "Weekly":
        return amount * 4.33
    if cycle == "Quarterly":
        return amount / 3.0
    if cycle == "Yearly":
        return amount / 12.0
    return amount


def render_bills(currency: str = "INR") -> None:
    """Render Bills & Subscriptions tracker with upcoming/overdue cues and payment logging."""
    styles.render_page_header(
        "Bills & Subscriptions",
        "Manage recurring bills, spot upcoming due dates, and log payments cleanly.",
    )

    bills = database.get_bills()
    today = date.today()
    soon_cutoff = (today + timedelta(days=7)).isoformat()

    monthly_eq = sum(_monthly_equivalent(b["amount"], b["billing_cycle"]) for b in bills)
    due_soon = [b for b in bills if b["status"] == "Upcoming" and b["next_due_date"] <= soon_cutoff]
    overdue = [b for b in bills if b["status"] == "Overdue" or (b["status"] == "Upcoming" and b["next_due_date"] < today.isoformat())]

    st.markdown(
        f"""
        <div class="sw-metrics-grid-3">
            {styles.metric_card_html(
                "Est. Monthly Commitment",
                styles.format_currency(monthly_eq, currency),
                "🧾",
                styles.COLORS["teal_bg"],
                styles.COLORS["teal"],
                f"{len(bills)} recurring bill(s)",
                "neutral",
            )}
            {styles.metric_card_html(
                "Due Within 7 Days",
                str(len(due_soon)),
                "◷",
                styles.COLORS["warning_bg"],
                styles.COLORS["warning"],
                styles.format_currency(sum(b["amount"] for b in due_soon), currency) + " upcoming",
                "warning" if due_soon else "neutral",
            )}
            {styles.metric_card_html(
                "Overdue Bills",
                str(len(overdue)),
                "!",
                styles.COLORS["negative_bg"] if overdue else styles.COLORS["positive_bg"],
                styles.COLORS["negative"] if overdue else styles.COLORS["positive"],
                "Needs attention" if overdue else "✓ All caught up",
                "negative" if overdue else "positive",
            )}
        </div>
        """,
        unsafe_allow_html=True,
    )

    pending_del = st.session_state.get("confirm_del_bill_id")
    if pending_del is not None:
        target = next((b for b in bills if b["id"] == pending_del), None)
        if target:
            with st.container(border=True):
                st.warning(f"Delete recurring bill **{target['name']}** ({styles.format_currency(target['amount'], currency)})?")
                c1, c2, _ = st.columns([1, 1, 3])
                with c1:
                    if st.button("Yes, Delete", key="bill_del_yes", type="primary", width="stretch"):
                        database.delete_bill(target["id"])
                        st.session_state["confirm_del_bill_id"] = None
                        if st.session_state.get("editing_bill_id") == target["id"]:
                            st.session_state["editing_bill_id"] = None
                        st.toast("Bill deleted.", icon="🗑")
                        st.rerun()
                with c2:
                    if st.button("Cancel", key="bill_del_no", width="stretch"):
                        st.session_state["confirm_del_bill_id"] = None
                        st.rerun()
        else:
            st.session_state["confirm_del_bill_id"] = None

    form_col, list_col = st.columns([1, 1.75], gap="medium")

    editing_id = st.session_state.get("editing_bill_id")
    editing_bill = next((b for b in bills if b["id"] == editing_id), None) if editing_id else None
    is_edit = editing_bill is not None

    with form_col:
        with st.container(border=True):
            st.markdown(
                f'<p class="sw-section-title">{"Edit Bill" if is_edit else "Add Bill / Subscription"}</p>',
                unsafe_allow_html=True,
            )
            with st.form(f"bill_form_{editing_id or 'new'}"):
                b_name = st.text_input(
                    "Bill / Service Name *",
                    value=editing_bill["name"] if is_edit else "",
                    placeholder="e.g., Airtel Fiber, House Rent",
                    max_chars=120,
                )
                b_amount = st.number_input(
                    "Amount *",
                    min_value=0.0,
                    value=float(editing_bill["amount"]) if is_edit else 0.0,
                    step=100.0,
                    format="%.2f",
                )
                b_cycle = st.selectbox(
                    "Billing Cycle *",
                    options=list(BILL_CYCLES),
                    index=BILL_CYCLES.index(editing_bill["billing_cycle"]) if is_edit else 1,
                )
                b_due = st.date_input(
                    "Next Due Date *",
                    value=date.fromisoformat(editing_bill["next_due_date"]) if is_edit else today,
                )
                b_status = st.selectbox(
                    "Status *",
                    options=list(BILL_STATUSES),
                    index=BILL_STATUSES.index(editing_bill["status"]) if is_edit else 0,
                )
                sub1, sub2 = st.columns(2)
                with sub1:
                    submitted = st.form_submit_button("Save Bill" if not is_edit else "Update Bill", type="primary", width="stretch")
                with sub2:
                    cancelled = st.form_submit_button("Cancel", width="stretch", disabled=not is_edit)

                if cancelled:
                    st.session_state["editing_bill_id"] = None
                    st.rerun()

                if submitted:
                    if not b_name.strip():
                        st.error("Bill / Service Name is required.")
                    elif b_amount <= 0:
                        st.error("Amount must be greater than 0.00.")
                    else:
                        try:
                            if is_edit:
                                database.update_bill(editing_bill["id"], b_name, b_amount, b_cycle, b_due, b_status)
                                st.session_state["editing_bill_id"] = None
                                st.toast("Bill updated.", icon="✅")
                            else:
                                database.add_bill(b_name, b_amount, b_cycle, b_due, b_status)
                                st.toast("Bill added.", icon="✅")
                            st.rerun()
                        except SpendWiseError as exc:
                            st.error(str(exc))

    with list_col:
        with st.container(border=True):
            st.markdown('<p class="sw-section-title">Scheduled Bills</p>', unsafe_allow_html=True)
            log_tx_on_pay = st.checkbox(
                "Also record an Expense transaction when marking a bill paid",
                value=True,
                key="bill_log_tx_checkbox",
            )
            if not bills:
                styles.render_empty_state(
                    "No bills or subscriptions yet",
                    "Add recurring expenses on the left to keep track of due dates.",
                    "🧾",
                )
                return

            for bill in bills:
                due_d = date.fromisoformat(bill["next_due_date"])
                days_diff = (due_d - today).days
                if bill["status"] == "Overdue" or (bill["status"] == "Upcoming" and days_diff < 0):
                    due_hint = f"Overdue by {abs(days_diff)} day(s)"
                elif days_diff == 0:
                    due_hint = "Due today"
                elif days_diff <= 7:
                    due_hint = f"Due in {days_diff} day(s)"
                else:
                    due_hint = f"Due {styles.format_date_display(due_d)}"

                c1, c2, c3 = st.columns([2.2, 1.1, 1.5], vertical_alignment="center")
                with c1:
                    st.markdown(
                        f"**{styles.esc(bill['name'])}**  \n"
                        f"<span style='font-size:12px;color:{styles.COLORS['text_secondary']};'>"
                        f"{styles.esc(bill['billing_cycle'])} · {styles.esc(due_hint)}</span>",
                        unsafe_allow_html=True,
                    )
                with c2:
                    st.markdown(
                        f"<div style='font-weight:600;font-variant-numeric:tabular-nums;'>"
                        f"{styles.esc(styles.format_currency(bill['amount'], currency))}</div>"
                        f"<div style='margin-top:4px;'>{styles.status_badge_html(bill['status'])}</div>",
                        unsafe_allow_html=True,
                    )
                with c3:
                    b1, b2, b3 = st.columns(3)
                    with b1:
                        if st.button("Paid", key=f"bill_pay_{bill['id']}", width="stretch"):
                            database.mark_bill_paid(bill["id"], record_transaction=log_tx_on_pay, advance_cycle=True)
                            st.toast(f"Marked '{bill['name']}' paid and scheduled next cycle.", icon="✅")
                            st.rerun()
                    with b2:
                        if st.button("Edit", key=f"bill_edit_{bill['id']}", width="stretch"):
                            st.session_state["editing_bill_id"] = bill["id"]
                            st.rerun()
                    with b3:
                        if st.button("Del", key=f"bill_del_{bill['id']}", width="stretch"):
                            st.session_state["confirm_del_bill_id"] = bill["id"]
                            st.rerun()
                st.divider()


# ---------------------------------------------------------------------------
# Investments
# ---------------------------------------------------------------------------


def render_investments(currency: str = "INR") -> None:
    """Render manually tracked Investments ledger and allocation chart."""
    styles.render_page_header(
        "Investments",
        "Record and review your personal investment contributions and asset mix.",
        right_badge="Manual ledger · No live market feed",
    )

    summary = database.get_investments_summary()
    holdings = database.get_investments()

    st.info(
        "SpendWise tracks manually recorded investment amounts only and does not fetch live market prices or calculate returns."
    )

    top_type = summary["by_type"][0]["investment_type"] if summary["by_type"] else "—"
    st.markdown(
        f"""
        <div class="sw-metrics-grid-3">
            {styles.metric_card_html(
                "Total Recorded Investments",
                styles.format_currency(summary["total"], currency),
                "📈",
                styles.COLORS["purple_bg"],
                styles.COLORS["purple"],
                f"{summary['count']} recorded holding(s)",
                "positive" if summary["count"] > 0 else "neutral",
            )}
            {styles.metric_card_html(
                "Asset Classes",
                str(len(summary["by_type"])),
                "◔",
                styles.COLORS["warning_bg"],
                styles.COLORS["warning"],
                f"Largest class: {top_type}",
                "neutral",
            )}
            {styles.metric_card_html(
                "Latest Contribution",
                styles.format_currency(holdings[0]["amount"], currency) if holdings else styles.format_currency(0.0, currency),
                "📅",
                styles.COLORS["primary_tint"],
                styles.COLORS["primary"],
                styles.format_date_display(holdings[0]["date"]) if holdings else "No entries yet",
                "neutral",
            )}
        </div>
        """,
        unsafe_allow_html=True,
    )

    pending_del = st.session_state.get("confirm_del_inv_id")
    if pending_del is not None:
        target = next((h for h in holdings if h["id"] == pending_del), None)
        if target:
            with st.container(border=True):
                st.warning(f"Delete investment entry **{target['name']}** ({styles.format_currency(target['amount'], currency)})?")
                c1, c2, _ = st.columns([1, 1, 3])
                with c1:
                    if st.button("Yes, Delete", key="inv_del_yes", type="primary", width="stretch"):
                        database.delete_investment(target["id"])
                        st.session_state["confirm_del_inv_id"] = None
                        if st.session_state.get("editing_inv_id") == target["id"]:
                            st.session_state["editing_inv_id"] = None
                        st.toast("Investment removed.", icon="🗑")
                        st.rerun()
                with c2:
                    if st.button("Cancel", key="inv_del_no", width="stretch"):
                        st.session_state["confirm_del_inv_id"] = None
                        st.rerun()
        else:
            st.session_state["confirm_del_inv_id"] = None

    col_form, col_chart = st.columns([1.05, 1.35], gap="medium")
    editing_id = st.session_state.get("editing_inv_id")
    editing_inv = next((h for h in holdings if h["id"] == editing_id), None) if editing_id else None
    is_edit = editing_inv is not None

    with col_form:
        with st.container(border=True):
            st.markdown(
                f'<p class="sw-section-title">{"Edit Investment" if is_edit else "Add Investment"}</p>',
                unsafe_allow_html=True,
            )
            with st.form(f"inv_form_{editing_id or 'new'}"):
                i_name = st.text_input(
                    "Investment Name *",
                    value=editing_inv["name"] if is_edit else "",
                    placeholder="e.g., Nifty 50 Index SIP, PPF Deposit",
                    max_chars=120,
                )
                c_amt, c_type = st.columns(2)
                with c_amt:
                    i_amt = st.number_input(
                        "Amount *",
                        min_value=0.0,
                        value=float(editing_inv["amount"]) if is_edit else 0.0,
                        step=500.0,
                        format="%.2f",
                    )
                with c_type:
                    default_t_idx = INVESTMENT_TYPES.index(editing_inv["investment_type"]) if is_edit and editing_inv["investment_type"] in INVESTMENT_TYPES else 0
                    i_type = st.selectbox("Type *", options=list(INVESTMENT_TYPES), index=default_t_idx)
                i_date = st.date_input(
                    "Date *",
                    value=date.fromisoformat(editing_inv["date"]) if is_edit else date.today(),
                )
                i_notes = st.text_input(
                    "Notes (optional)",
                    value=editing_inv["notes"] if is_edit else "",
                    max_chars=240,
                )
                record_tx = False
                if not is_edit:
                    record_tx = st.checkbox("Also log as an Expense transaction", value=False)

                s1, s2 = st.columns(2)
                with s1:
                    submitted = st.form_submit_button("Save Investment" if not is_edit else "Update", type="primary", width="stretch")
                with s2:
                    cancelled = st.form_submit_button("Cancel", width="stretch", disabled=not is_edit)

                if cancelled:
                    st.session_state["editing_inv_id"] = None
                    st.rerun()

                if submitted:
                    if not i_name.strip():
                        st.error("Investment Name is required.")
                    elif i_amt <= 0:
                        st.error("Amount must be greater than 0.00.")
                    else:
                        try:
                            if is_edit:
                                database.update_investment(editing_inv["id"], i_name, i_amt, i_type, i_date, i_notes)
                                st.session_state["editing_inv_id"] = None
                                st.toast("Investment updated.", icon="✅")
                            else:
                                database.add_investment(i_name, i_amt, i_type, i_date, i_notes, record_expense=record_tx)
                                st.toast("Investment recorded.", icon="✅")
                            st.rerun()
                        except SpendWiseError as exc:
                            st.error(str(exc))

    with col_chart:
        with st.container(border=True):
            st.markdown('<p class="sw-section-title">Recorded Allocation</p>', unsafe_allow_html=True)
            st.markdown('<p class="sw-section-sub">Distribution across recorded investment types</p>', unsafe_allow_html=True)
            if not summary["by_type"]:
                styles.render_empty_state(
                    "No investments recorded yet",
                    "Add your first investment on the left to visualize allocation.",
                    "📈",
                )
            else:
                palette = [
                    styles.COLORS["primary"],
                    styles.COLORS["purple"],
                    styles.COLORS["warning"],
                    styles.COLORS["teal"],
                    styles.COLORS["positive"],
                    styles.COLORS["blue"],
                    styles.COLORS["orange"],
                ]
                labels = [x["investment_type"] for x in summary["by_type"]]
                values = [x["total"] for x in summary["by_type"]]
                fig = go.Figure(
                    go.Pie(
                        labels=labels,
                        values=values,
                        hole=0.62,
                        marker=dict(colors=palette[: len(labels)], line=dict(color="#FFFFFF", width=2)),
                        textinfo="none",
                        hovertext=[
                            f"<b>{l}</b><br>{styles.format_currency(v, currency)} ({(v / summary['total']) * 100:.1f}%)"
                            for l, v in zip(labels, values)
                        ],
                        hoverinfo="text",
                    )
                )
                styles.apply_plotly_layout(fig, height=230, show_legend=True)
                fig.update_layout(legend=dict(orientation="v", y=0.5, x=1.02))
                st.plotly_chart(fig, width="stretch", config={"displayModeBar": False})

    with st.container(border=True):
        st.markdown('<p class="sw-section-title">Recorded Holdings</p>', unsafe_allow_html=True)
        if not holdings:
            styles.render_empty_state("No holdings yet", "Your recorded investments will appear here.", "💼")
            return

        for inv in holdings:
            c1, c2, c3, c4, c5 = st.columns([2.1, 1.1, 1.0, 1.1, 1.0], vertical_alignment="center")
            with c1:
                notes_html = (
                    f"<br><span style='font-size:11px;color:{styles.COLORS['text_secondary']};'>{styles.esc(inv['notes'])}</span>"
                    if inv["notes"]
                    else ""
                )
                st.markdown(f"**{styles.esc(inv['name'])}**{notes_html}", unsafe_allow_html=True)
            with c2:
                st.markdown(
                    f'<span class="sw-badge" style="background:{styles.COLORS["purple_bg"]};color:{styles.COLORS["purple"]};">'
                    f'{styles.esc(inv["investment_type"])}</span>',
                    unsafe_allow_html=True,
                )
            with c3:
                st.caption(styles.format_date_display(inv["date"]))
            with c4:
                st.markdown(
                    f"<span style='font-weight:600;font-variant-numeric:tabular-nums;'>"
                    f"{styles.esc(styles.format_currency(inv['amount'], currency))}</span>",
                    unsafe_allow_html=True,
                )
            with c5:
                b1, b2 = st.columns(2)
                with b1:
                    if st.button("Edit", key=f"inv_edit_{inv['id']}", width="stretch"):
                        st.session_state["editing_inv_id"] = inv["id"]
                        st.rerun()
                with b2:
                    if st.button("Del", key=f"inv_del_{inv['id']}", width="stretch"):
                        st.session_state["confirm_del_inv_id"] = inv["id"]
                        st.rerun()
            st.divider()


# ---------------------------------------------------------------------------
# Savings Goals
# ---------------------------------------------------------------------------


def render_goals(currency: str = "INR") -> None:
    """Render Savings Goals creation, contribution updates, and progress rings."""
    styles.render_page_header(
        "Savings Goals",
        "Create targets, track saved progress, and pin your primary goal to the Dashboard.",
    )

    goals = database.get_goals()
    total_target = sum(g["target_amount"] for g in goals)
    total_saved = sum(g["current_amount"] for g in goals)
    overall_pct = (total_saved / total_target) * 100.0 if total_target > 0 else 0.0

    st.markdown(
        f"""
        <div class="sw-metrics-grid-3">
            {styles.metric_card_html(
                "Total Saved",
                styles.format_currency(total_saved, currency),
                "🎯",
                styles.COLORS["positive_bg"],
                styles.COLORS["positive"],
                f"Across {len(goals)} active goal(s)",
                "positive" if total_saved > 0 else "neutral",
            )}
            {styles.metric_card_html(
                "Combined Target",
                styles.format_currency(total_target, currency),
                "🏁",
                styles.COLORS["primary_tint"],
                styles.COLORS["primary"],
                f"{overall_pct:.1f}% overall completion",
                "neutral",
            )}
            {styles.metric_card_html(
                "Remaining to Save",
                styles.format_currency(max(0.0, total_target - total_saved), currency),
                "◷",
                styles.COLORS["warning_bg"],
                styles.COLORS["warning"],
                "Goals reached: " + str(sum(1 for g in goals if g["current_amount"] >= g["target_amount"])),
                "neutral",
            )}
        </div>
        """,
        unsafe_allow_html=True,
    )

    pending_del = st.session_state.get("confirm_del_goal_id")
    if pending_del is not None:
        target = next((g for g in goals if g["id"] == pending_del), None)
        if target:
            with st.container(border=True):
                st.warning(f"Delete savings goal **{target['name']}**?")
                c1, c2, _ = st.columns([1, 1, 3])
                with c1:
                    if st.button("Yes, Delete", key="goal_del_yes", type="primary", width="stretch"):
                        database.delete_goal(target["id"])
                        st.session_state["confirm_del_goal_id"] = None
                        if st.session_state.get("editing_goal_id") == target["id"]:
                            st.session_state["editing_goal_id"] = None
                        st.toast("Goal deleted.", icon="🗑")
                        st.rerun()
                with c2:
                    if st.button("Cancel", key="goal_del_no", width="stretch"):
                        st.session_state["confirm_del_goal_id"] = None
                        st.rerun()
        else:
            st.session_state["confirm_del_goal_id"] = None

    col_form, col_list = st.columns([1, 1.75], gap="medium")
    editing_id = st.session_state.get("editing_goal_id")
    editing_goal = next((g for g in goals if g["id"] == editing_id), None) if editing_id else None
    is_edit = editing_goal is not None

    with col_form:
        with st.container(border=True):
            st.markdown(
                f'<p class="sw-section-title">{"Edit Savings Goal" if is_edit else "Create Savings Goal"}</p>',
                unsafe_allow_html=True,
            )
            with st.form(f"goal_form_{editing_id or 'new'}"):
                g_name = st.text_input(
                    "Goal Name *",
                    value=editing_goal["name"] if is_edit else "",
                    placeholder="e.g., Emergency Fund, Home Downpayment",
                    max_chars=120,
                )
                g_target = st.number_input(
                    "Target Amount *",
                    min_value=0.0,
                    value=float(editing_goal["target_amount"]) if is_edit else 50000.0,
                    step=1000.0,
                    format="%.2f",
                )
                g_current = st.number_input(
                    "Current Saved Amount",
                    min_value=0.0,
                    value=float(editing_goal["current_amount"]) if is_edit else 0.0,
                    step=500.0,
                    format="%.2f",
                )
                g_date = st.date_input(
                    "Target Date *",
                    value=date.fromisoformat(editing_goal["target_date"]) if is_edit else date.today() + timedelta(days=180),
                )
                g_primary = False if is_edit else st.checkbox("Pin as Dashboard Primary Goal", value=not bool(goals))

                s1, s2 = st.columns(2)
                with s1:
                    submitted = st.form_submit_button("Save Goal" if not is_edit else "Update Goal", type="primary", width="stretch")
                with s2:
                    cancelled = st.form_submit_button("Cancel", width="stretch", disabled=not is_edit)

                if cancelled:
                    st.session_state["editing_goal_id"] = None
                    st.rerun()

                if submitted:
                    if not g_name.strip():
                        st.error("Goal Name is required.")
                    elif g_target <= 0:
                        st.error("Target Amount must be greater than 0.00.")
                    else:
                        try:
                            if is_edit:
                                database.update_goal(editing_goal["id"], g_name, g_target, g_current, g_date)
                                st.session_state["editing_goal_id"] = None
                                st.toast("Goal updated.", icon="✅")
                            else:
                                database.add_goal(g_name, g_target, g_current, g_date, is_primary=g_primary)
                                st.toast("Goal created.", icon="✅")
                            st.rerun()
                        except SpendWiseError as exc:
                            st.error(str(exc))

    with col_list:
        with st.container(border=True):
            st.markdown('<p class="sw-section-title">Your Goals</p>', unsafe_allow_html=True)
            if not goals:
                styles.render_empty_state(
                    "No savings goals yet",
                    "Create a goal on the left to track progress with visual completion rings.",
                    "🎯",
                )
                return

            for goal in goals:
                target_amt = float(goal["target_amount"])
                saved_amt = float(goal["current_amount"])
                pct = (saved_amt / target_amt) * 100.0 if target_amt > 0 else 0.0
                clamped_pct = min(pct, 100.0)
                ring_color = styles.COLORS["positive"] if pct >= 100.0 else styles.COLORS["primary"]

                r_ring, r_info, r_ctrl = st.columns([0.9, 2.0, 1.3], vertical_alignment="center")
                with r_ring:
                    fig_ring = go.Figure(
                        go.Pie(
                            values=[clamped_pct, max(0.0, 100.0 - clamped_pct)],
                            hole=0.72,
                            marker=dict(colors=[ring_color, "#EEF0F6"]),
                            textinfo="none",
                            hoverinfo="skip",
                            sort=False,
                        )
                    )
                    styles.apply_plotly_layout(fig_ring, height=110, show_legend=False)
                    fig_ring.update_layout(
                        margin=dict(l=2, r=2, t=2, b=2),
                        annotations=[
                            dict(
                                text=f"<b>{pct:.0f}%</b>",
                                x=0.5,
                                y=0.5,
                                showarrow=False,
                                font=dict(size=13, color=styles.COLORS["text_primary"]),
                            )
                        ],
                    )
                    st.plotly_chart(fig_ring, width="stretch", config={"displayModeBar": False}, key=f"goal_ring_{goal['id']}")

                with r_info:
                    primary_badge = (
                        f' <span class="sw-badge" style="background:{styles.COLORS["primary_tint"]};color:{styles.COLORS["primary"]};">★ Primary</span>'
                        if goal["is_primary"]
                        else ""
                    )
                    rem_amt = max(0.0, target_amt - saved_amt)
                    status_line = "✓ Target reached!" if pct >= 100.0 else f"{styles.format_currency(rem_amt, currency)} remaining"
                    st.markdown(
                        f"<div style='font-size:15px;font-weight:600;color:{styles.COLORS['text_primary']};'>"
                        f"{styles.esc(goal['name'])}{primary_badge}</div>"
                        f"<div style='font-size:13px;font-weight:600;margin-top:4px;font-variant-numeric:tabular-nums;'>"
                        f"{styles.esc(styles.format_currency(saved_amt, currency))} "
                        f"<span style='color:{styles.COLORS['text_secondary']};font-weight:400;'>/ {styles.esc(styles.format_currency(target_amt, currency))}</span></div>"
                        f"<div style='font-size:12px;color:{styles.COLORS['text_secondary']};margin-top:4px;'>"
                        f"Target: {styles.esc(styles.format_date_display(goal['target_date']))} · {styles.esc(status_line)}</div>",
                        unsafe_allow_html=True,
                    )

                with r_ctrl:
                    contrib_amt = st.number_input(
                        "Add savings",
                        min_value=0.0,
                        value=1000.0,
                        step=500.0,
                        key=f"goal_contrib_val_{goal['id']}",
                        label_visibility="collapsed",
                    )
                    c_btn1, c_btn2 = st.columns(2)
                    with c_btn1:
                        if st.button("+ Add", key=f"goal_add_btn_{goal['id']}", type="primary", width="stretch"):
                            if contrib_amt <= 0:
                                st.error("Enter amount > 0.")
                            else:
                                database.contribute_to_goal(goal["id"], contrib_amt)
                                st.toast("Goal progress updated!", icon="✅")
                                st.rerun()
                    with c_btn2:
                        if not goal["is_primary"]:
                            if st.button("Pin", key=f"goal_pin_{goal['id']}", width="stretch"):
                                database.set_primary_goal(goal["id"])
                                st.toast("Pinned to Dashboard.", icon="📌")
                                st.rerun()
                    e1, e2 = st.columns(2)
                    with e1:
                        if st.button("Edit", key=f"goal_edit_{goal['id']}", width="stretch"):
                            st.session_state["editing_goal_id"] = goal["id"]
                            st.rerun()
                    with e2:
                        if st.button("Del", key=f"goal_del_{goal['id']}", width="stretch"):
                            st.session_state["confirm_del_goal_id"] = goal["id"]
                            st.rerun()
                st.divider()


# ---------------------------------------------------------------------------
# Cards (Metadata only — never full numbers, CVVs, or PINs)
# ---------------------------------------------------------------------------


def render_cards(currency: str = "INR") -> None:
    """Render safe Payment Cards metadata page."""
    styles.render_page_header(
        "Payment Cards",
        "Keep a safe directory of your debit and credit cards with monthly spending limits.",
        right_badge="🔒 Last 4 digits only",
    )

    st.info(
        "Security policy: Never enter full card numbers, CVVs, or PINs. SpendWise strictly accepts only a card nickname, issuer, network, card type, and the last 4 digits."
    )

    cards = database.get_cards()
    pending_del = st.session_state.get("confirm_del_card_id")
    if pending_del is not None:
        target = next((c for c in cards if c["id"] == pending_del), None)
        if target:
            with st.container(border=True):
                st.warning(f"Remove card **{target['nickname']} (•••• {target['last4']})**?")
                c1, c2, _ = st.columns([1, 1, 3])
                with c1:
                    if st.button("Yes, Remove", key="card_del_yes", type="primary", width="stretch"):
                        database.delete_card(target["id"])
                        st.session_state["confirm_del_card_id"] = None
                        if st.session_state.get("editing_card_id") == target["id"]:
                            st.session_state["editing_card_id"] = None
                        st.toast("Card removed.", icon="🗑")
                        st.rerun()
                with c2:
                    if st.button("Cancel", key="card_del_no", width="stretch"):
                        st.session_state["confirm_del_card_id"] = None
                        st.rerun()
        else:
            st.session_state["confirm_del_card_id"] = None

    col_form, col_cards = st.columns([1, 1.75], gap="medium")
    editing_id = st.session_state.get("editing_card_id")
    editing_card = next((c for c in cards if c["id"] == editing_id), None) if editing_id else None
    is_edit = editing_card is not None

    with col_form:
        with st.container(border=True):
            st.markdown(
                f'<p class="sw-section-title">{"Edit Card" if is_edit else "Add Card Metadata"}</p>',
                unsafe_allow_html=True,
            )
            with st.form(f"card_form_{editing_id or 'new'}"):
                c_nick = st.text_input(
                    "Card Nickname *",
                    value=editing_card["nickname"] if is_edit else "",
                    placeholder="e.g., Everyday Rewards",
                    max_chars=60,
                )
                c_issuer = st.text_input(
                    "Bank / Issuer *",
                    value=editing_card["issuer"] if is_edit else "",
                    placeholder="e.g., HDFC Bank",
                    max_chars=60,
                )
                c1, c2 = st.columns(2)
                with c1:
                    c_net = st.selectbox(
                        "Network",
                        options=list(CARD_NETWORKS),
                        index=CARD_NETWORKS.index(editing_card["network"]) if is_edit and editing_card["network"] in CARD_NETWORKS else 0,
                    )
                with c2:
                    c_type = st.selectbox(
                        "Card Type",
                        options=list(CARD_TYPES),
                        index=CARD_TYPES.index(editing_card["card_type"]) if is_edit and editing_card["card_type"] in CARD_TYPES else 0,
                    )
                c_last4 = st.text_input(
                    "Last 4 Digits *",
                    value=editing_card["last4"] if is_edit else "",
                    placeholder="4821",
                    max_chars=4,
                )
                c_limit = st.number_input(
                    "Monthly Spend Cap (optional)",
                    min_value=0.0,
                    value=float(editing_card["monthly_limit"]) if is_edit else 0.0,
                    step=1000.0,
                    format="%.2f",
                )
                b1, b2 = st.columns(2)
                with b1:
                    submitted = st.form_submit_button("Save Card" if not is_edit else "Update Card", type="primary", width="stretch")
                with b2:
                    cancelled = st.form_submit_button("Cancel", width="stretch", disabled=not is_edit)

                if cancelled:
                    st.session_state["editing_card_id"] = None
                    st.rerun()

                if submitted:
                    try:
                        if is_edit:
                            database.update_card(editing_card["id"], c_nick, c_issuer, c_net, c_type, c_last4, c_limit)
                            st.session_state["editing_card_id"] = None
                            st.toast("Card updated.", icon="✅")
                        else:
                            database.add_card(c_nick, c_issuer, c_net, c_type, c_last4, c_limit)
                            st.toast("Card added.", icon="✅")
                        st.rerun()
                    except ValidationError as exc:
                        st.error(str(exc))

    with col_cards:
        with st.container(border=True):
            st.markdown('<p class="sw-section-title">Saved Cards</p>', unsafe_allow_html=True)
            if not cards:
                styles.render_empty_state(
                    "No cards added yet",
                    "Add a card nickname and its last 4 digits on the left to keep track of monthly spend limits.",
                    "💳",
                )
                return

            for card in cards:
                limit_txt = (
                    styles.format_currency(card["monthly_limit"], currency)
                    if card["monthly_limit"] > 0
                    else "No limit set"
                )
                st.markdown(
                    f"""
                    <div class="sw-card-tile" style="margin-bottom:10px;">
                        <div style="display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap;">
                            <div>
                                <div style="font-size:15px;font-weight:600;color:{styles.COLORS['text_primary']};">
                                    {styles.esc(card['nickname'])}
                                </div>
                                <div style="font-size:12px;color:{styles.COLORS['text_secondary']};margin-top:2px;">
                                    {styles.esc(card['issuer'])} · {styles.esc(card['network'])}
                                </div>
                            </div>
                            <span class="sw-badge" style="background:{styles.COLORS['primary_tint']};color:{styles.COLORS['primary']};">
                                {styles.esc(card['card_type'])}
                            </span>
                        </div>
                        <div style="display:flex;justify-content:space-between;align-items:flex-end;margin-top:14px;flex-wrap:wrap;gap:8px;">
                            <div style="font-size:16px;font-weight:600;letter-spacing:0.08em;color:{styles.COLORS['text_primary']};">
                                •••• •••• •••• {styles.esc(card['last4'])}
                            </div>
                            <div style="font-size:12px;color:{styles.COLORS['text_secondary']};">
                                Monthly cap: <strong style="color:{styles.COLORS['text_primary']};">{styles.esc(limit_txt)}</strong>
                            </div>
                        </div>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )
                a1, a2, _ = st.columns([0.8, 0.8, 3])
                with a1:
                    if st.button("Edit", key=f"card_edit_{card['id']}", width="stretch"):
                        st.session_state["editing_card_id"] = card["id"]
                        st.rerun()
                with a2:
                    if st.button("Remove", key=f"card_del_{card['id']}", width="stretch"):
                        st.session_state["confirm_del_card_id"] = card["id"]
                        st.rerun()
