"""Streamlit integration contract verification tests.

Verifies that all §7 public backend contract functions are exported from
``backend``, preserve exact positional/keyword signatures and defaults, run
without importing Streamlit, and interoperate end-to-end as documented in README.md.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
import inspect
from pathlib import Path
import sys

import backend
from backend import (
    SpendWiseError,
    add_category,
    add_transaction,
    calculate_budget_status,
    delete_transaction,
    get_categories,
    get_category_expense_summary,
    get_dashboard_summary,
    get_expense_categories,
    get_income_categories,
    get_monthly_budget,
    get_monthly_report,
    get_monthly_summary,
    get_recent_transactions,
    get_spending_trends,
    get_transaction_by_id,
    get_transactions,
    set_monthly_budget,
    update_transaction,
)
from database import initialize_database


_CONTRACT_SIGNATURES: dict[str, tuple[list[str], dict[str, object]]] = {
    "add_transaction": (
        ["title", "amount", "transaction_type", "category_id", "transaction_date", "notes"],
        {"notes": None},
    ),
    "get_transactions": (
        ["search", "category_id", "transaction_type", "start_date", "end_date", "limit", "offset"],
        {
            "search": None,
            "category_id": None,
            "transaction_type": None,
            "start_date": None,
            "end_date": None,
            "limit": None,
            "offset": 0,
        },
    ),
    "get_transaction_by_id": (["transaction_id"], {}),
    "update_transaction": (["transaction_id"], {}),
    "delete_transaction": (["transaction_id"], {}),
    "get_categories": (["transaction_type"], {"transaction_type": None}),
    "add_category": (["name", "transaction_type"], {}),
    "get_income_categories": ([], {}),
    "get_expense_categories": ([], {}),
    "set_monthly_budget": (["month", "amount"], {}),
    "get_monthly_budget": (["month"], {}),
    "calculate_budget_status": (["month", "thresholds"], {"thresholds": (80, 100)}),
    "get_dashboard_summary": (["month"], {"month": None}),
    "get_recent_transactions": (["limit"], {"limit": 10}),
    "get_monthly_summary": (["month"], {}),
    "get_monthly_report": (["month"], {}),
    "get_category_expense_summary": (["start_date", "end_date"], {}),
    "get_spending_trends": (["months"], {"months": 6}),
}


def test_all_streamlit_contract_functions_exported_and_match_signatures() -> None:
    for func_name, (expected_pos_names, expected_defaults) in _CONTRACT_SIGNATURES.items():
        assert func_name in backend.__all__, f"{func_name} missing from backend.__all__"
        func = getattr(backend, func_name)
        sig = inspect.signature(func)

        positional_params = [
            p
            for p in sig.parameters.values()
            if p.kind in (inspect.Parameter.POSITIONAL_ONLY, inspect.Parameter.POSITIONAL_OR_KEYWORD)
        ]
        assert [p.name for p in positional_params] == expected_pos_names, (
            f"Positional signature mismatch for {func_name}"
        )

        for param_name, expected_default in expected_defaults.items():
            assert sig.parameters[param_name].default == expected_default, (
                f"Default mismatch for {func_name}.{param_name}"
            )

        # Every extra helper parameter must remain optional (keyword-only with default or **fields)
        for p in sig.parameters.values():
            if p.name not in expected_pos_names:
                assert p.kind in (
                    inspect.Parameter.KEYWORD_ONLY,
                    inspect.Parameter.VAR_KEYWORD,
                )
                if p.kind == inspect.Parameter.KEYWORD_ONLY:
                    assert p.default is not inspect.Parameter.empty

    assert "fields" in inspect.signature(update_transaction).parameters
    assert (
        inspect.signature(update_transaction).parameters["fields"].kind
        == inspect.Parameter.VAR_KEYWORD
    )


def test_contract_end_to_end_without_streamlit_imported(tmp_db_path: Path) -> None:
    initialize_database(tmp_db_path)

    # Pure contract usage (using SPENDWISE_DB_PATH set by tmp_db_path fixture)
    assert len(get_categories()) == 14
    assert len(get_income_categories()) == 5
    assert len(get_expense_categories()) == 9

    custom_cat = add_category("Freelance Bonus", "income")
    expense_cats = {c["name"]: c["id"] for c in get_expense_categories()}
    food_id = expense_cats["Food"]

    tx_inc = add_transaction(
        "Bonus Payout",
        Decimal("15000.00"),
        "income",
        custom_cat["id"],
        "2026-03-01",
    )
    tx_exp = add_transaction(
        "Groceries",
        "1200.50",
        "expense",
        food_id,
        "2026-03-10",
        "Weekly basket",
    )
    tx_temp = add_transaction(
        "Mistake",
        "50.00",
        "expense",
        food_id,
        "2026-03-11",
    )

    assert get_transaction_by_id(tx_exp["id"]) == tx_exp
    assert len(get_transactions(search="basket")) == 1
    updated = update_transaction(tx_exp["id"], amount="1300.50")
    assert updated["amount_paise"] == 130_050
    delete_transaction(tx_temp["id"])

    budget = set_monthly_budget("2026-03", "5000.00")
    assert get_monthly_budget("2026-03") == budget
    status = calculate_budget_status("2026-03")
    assert status["spent_paise"] == 130_050
    assert status["remaining_paise"] == 369_950

    dash = get_dashboard_summary("2026-03")
    assert dash["available_balance_paise"] == tx_inc["amount_paise"] - 130_050
    assert len(get_recent_transactions(limit=5)) == 2
    assert get_monthly_summary("2026-03")["net_paise"] == 1_369_950

    report = get_monthly_report("2026-03")
    assert report["expense_paise"] == 130_050
    cat_summary = get_category_expense_summary("2026-03-01", "2026-03-31")
    assert cat_summary["total_expense_paise"] == 130_050
    trends = get_spending_trends(months=2, today=date(2026, 3, 15))
    assert [t["month"] for t in trends] == ["2026-02", "2026-03"]

    # Invalid input raises SpendWiseError with user-safe str()
    try:
        add_transaction("Bad", "0", "expense", food_id, "2026-03-15")
    except SpendWiseError as exc:
        assert "greater than zero" in str(exc)
    else:
        raise AssertionError("Expected SpendWiseError for zero amount")

    assert "streamlit" not in sys.modules
