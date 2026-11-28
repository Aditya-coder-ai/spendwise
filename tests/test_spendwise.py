"""Automated unit and Streamlit AppTest suite for SpendWise."""

from __future__ import annotations

from datetime import date
import math
import os
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import ui_database as database


class SpendWiseTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp_dir = tempfile.TemporaryDirectory()
        self._db_file = Path(self._tmp_dir.name) / "test_spendwise.db"
        os.environ["SPENDWISE_DB_PATH"] = str(self._db_file)
        database.create_tables()

    def tearDown(self) -> None:
        os.environ.pop("SPENDWISE_DB_PATH", None)
        self._tmp_dir.cleanup()

    def test_empty_database_defaults(self) -> None:
        self.assertFalse(database.has_any_data())
        self.assertEqual(database.get_transactions(), [])
        summary = database.get_monthly_summary(2026, 11)
        self.assertEqual(summary["total_income"], 0.0)
        self.assertEqual(summary["total_expense"], 0.0)
        self.assertEqual(summary["net_savings"], 0.0)
        self.assertIsNone(summary["expense_change_pct"])
        self.assertEqual(database.get_category_totals("2026-11-01", "2026-11-30"), [])
        acct = database.get_account_summary(2026, 11)
        self.assertEqual(acct["balance"], 0.0)

    def test_transaction_crud_and_contract(self) -> None:
        tx1 = database.add_transaction("Salary", 85000.0, "Miscellaneous", "Income", "2026-11-01")
        tx2 = database.add_transaction("Groceries", 2450.5, "Food & Grocery", "Expense", "2026-11-05")
        tx3 = database.add_transaction("Previous Rent", 18000.0, "Bills & Subscription", "Expense", "2026-10-02")
        self.assertGreater(tx3, 0)

        all_tx = database.get_transactions()
        self.assertEqual([t["id"] for t in all_tx], [tx2, tx1, tx3])

        database.update_transaction(tx2, "Organic Groceries", 2600.0, "Food & Grocery", "Expense", "2026-11-06")
        updated = [t for t in database.get_transactions() if t["id"] == tx2][0]
        self.assertEqual(updated["title"], "Organic Groceries")
        self.assertEqual(updated["amount"], 2600.0)
        self.assertEqual(updated["date"], "2026-11-06")

        summary = database.get_monthly_summary(2026, 11)
        self.assertEqual(summary["total_income"], 85000.0)
        self.assertEqual(summary["total_expense"], 2600.0)
        self.assertEqual(summary["prev_expense"], 18000.0)
        self.assertLess(summary["expense_change_pct"], 0)

        cat_totals = database.get_category_totals("2026-11-01", "2026-11-30")
        self.assertEqual(len(cat_totals), 1)
        self.assertEqual(cat_totals[0]["category"], "Food & Grocery")
        self.assertEqual(cat_totals[0]["total"], 2600.0)

        self.assertTrue(database.delete_transaction(tx2))
        self.assertEqual(len(database.get_transactions()), 2)

    def test_validation_and_sql_injection_safety(self) -> None:
        with self.assertRaises(database.ValidationError):
            database.add_transaction("", 100.0, "Food & Grocery", "Expense", "2026-11-01")
        with self.assertRaises(database.ValidationError):
            database.add_transaction("Zero", 0.0, "Food & Grocery", "Expense", "2026-11-01")
        with self.assertRaises(database.ValidationError):
            database.add_transaction("NaN", math.nan, "Food & Grocery", "Expense", "2026-11-01")
        with self.assertRaises(database.ValidationError):
            database.add_transaction("Bool", True, "Food & Grocery", "Expense", "2026-11-01")
        with self.assertRaises(database.ValidationError):
            database.add_transaction("BadCat", 10.0, "InvalidCategory", "Expense", "2026-11-01")
        with self.assertRaises(database.ValidationError):
            database.add_transaction("BadDate", 10.0, "Food & Grocery", "Expense", "2026-02-30")

        # SQL injection payload stored safely as plain text and searchable safely
        inj_id = database.add_transaction("Coffee'; DROP TABLE transactions;--", 150.0, "Food & Grocery", "Expense", "2026-11-10")
        self.assertGreater(inj_id, 0)
        found = database.get_transactions(search="DROP TABLE")
        self.assertEqual(len(found), 1)

    def test_budgets_bills_investments_goals_cards_settings(self) -> None:
        database.add_transaction("Supermarket", 4500.0, "Food & Grocery", "Expense", date.today().isoformat())
        database.upsert_budget("Food & Grocery", 5000.0)
        prog = database.get_budget_progress(date.today().year, date.today().month)
        self.assertEqual(prog[0]["status"], "Near limit")
        self.assertEqual(prog[0]["percent_used"], 90.0)

        bill_id = database.add_bill("Fiber Internet", 999.0, "Monthly", "2026-11-28", "Upcoming")
        database.mark_bill_paid(bill_id, record_transaction=True, advance_cycle=True)
        bills = database.get_bills()
        self.assertEqual(bills[0]["next_due_date"], "2026-12-28")
        self.assertTrue(any(t["title"] == "Fiber Internet" for t in database.get_transactions()))

        database.add_investment("Index Fund", 10000.0, "Mutual Fund", "2026-11-15", record_expense=False)
        self.assertEqual(database.get_investments_summary()["total"], 10000.0)

        g_id = database.add_goal("Emergency", 100000.0, 25000.0, "2027-06-01")
        database.contribute_to_goal(g_id, 5000.0)
        self.assertEqual(database.get_goals()[0]["current_amount"], 30000.0)

        # Card security rejection checks
        with self.assertRaises(database.ValidationError):
            database.add_card("4111 2222 3333 4444", "HDFC", "Visa", "Credit", "4444")
        with self.assertRaises(database.ValidationError):
            database.add_card("My Card CVV 999", "HDFC", "Visa", "Credit", "4444")
        with self.assertRaises(database.ValidationError):
            database.add_card("My Card", "HDFC", "Visa", "Credit", "12a4")
        c_id = database.add_card("Rewards", "HDFC", "Visa", "Credit", "4821", 50000.0)
        self.assertGreater(c_id, 0)

        database.set_setting("display_name", "Siddhika")
        self.assertEqual(database.get_setting("display_name"), "Siddhika")

    def test_indian_currency_formatting(self) -> None:
        import styles

        self.assertEqual(styles.format_currency(0.0), "₹0.00")
        self.assertEqual(styles.format_currency(24093.0), "₹24,093.00")
        self.assertEqual(styles.format_currency(1234567.5), "₹12,34,567.50")
        self.assertEqual(styles.format_currency(-5000.0, show_sign=True), "-₹5,000.00")
        self.assertEqual(styles.format_currency(5000.0, show_sign=True), "+₹5,000.00")
        self.assertEqual(styles.format_currency(999.999), "₹1,000.00")
        self.assertEqual(styles.format_currency(1000.0, masked=True), "₹ ••••••")

    def test_demo_data_and_clear(self) -> None:
        database.load_demo_data()
        self.assertTrue(database.has_any_data())
        self.assertEqual(database.get_setting("demo_loaded"), "1")
        self.assertGreater(len(database.get_transactions()), 20)
        self.assertGreater(len(database.get_budgets()), 0)
        self.assertGreater(len(database.get_bills()), 0)
        self.assertGreater(len(database.get_investments()), 0)
        self.assertGreater(len(database.get_goals()), 0)
        self.assertGreater(len(database.get_cards()), 0)

        database.clear_all_data()
        self.assertFalse(database.has_any_data())
        self.assertEqual(database.get_setting("demo_loaded"), "0")

    def test_streamlit_apptest_empty_and_demo_navigation(self) -> None:
        from streamlit.testing.v1 import AppTest

        at = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "main.py"), default_timeout=15)
        at.run()
        self.assertFalse(at.exception)

        # Navigate across every sidebar item on an empty DB
        nav_keys = [
            "nav_All Expenses",
            "nav_Budgets",
            "nav_Bills & Subscriptions",
            "nav_Investments",
            "nav_Cards",
            "nav_Goals",
            "nav_Insights",
            "nav_Analytics",
            "nav_Settings",
            "nav_Help Center",
            "nav_Dashboard",
        ]
        for key in nav_keys:
            at.sidebar.button(key=key).click().run()
            self.assertFalse(at.exception, msg=f"Exception on empty DB for {key}: {at.exception}")

        # Load demo data via sidebar button and verify all pages again
        at.sidebar.button(key="sidebar_load_demo").click().run()
        self.assertFalse(at.exception)
        self.assertTrue(database.has_any_data())

        for key in nav_keys:
            at.sidebar.button(key=key).click().run()
            self.assertFalse(at.exception, msg=f"Exception with demo data for {key}: {at.exception}")

    def test_streamlit_apptest_interactive_flows(self) -> None:
        from streamlit.testing.v1 import AppTest

        at = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "main.py"), default_timeout=15)
        at.run()
        self.assertFalse(at.exception)

        # Navigate via + Add Expense header button and submit a transaction
        at.button(key="header_add_btn").click().run()
        self.assertFalse(at.exception)
        at.text_input[1].set_value("Team Lunch")
        at.number_input[0].set_value(1250.0)
        at.button[0]  # ensure elements present
        # Submit form
        form_btns = [b for b in at.button if b.label == "Save Transaction"]
        self.assertEqual(len(form_btns), 1)
        form_btns[0].click().run()
        self.assertFalse(at.exception)
        txs = database.get_transactions()
        self.assertEqual(len(txs), 1)
        self.assertEqual(txs[0]["title"], "Team Lunch")

        # Update display name in Settings and verify header greeting changes
        at.sidebar.button(key="nav_Settings").click().run()
        name_inputs = [ti for ti in at.text_input if ti.label == "Display Name"]
        self.assertEqual(len(name_inputs), 1)
        name_inputs[0].set_value("Siddhika")
        save_btns = [b for b in at.button if b.label == "Save Preferences"]
        save_btns[0].click().run()
        self.assertFalse(at.exception)
        self.assertEqual(database.get_setting("display_name"), "Siddhika")

        # Search from header navigates to All Expenses and filters
        at.sidebar.button(key="nav_Dashboard").click().run()
        at.text_input(key="header_search_input").set_value("Lunch").run()
        self.assertFalse(at.exception)
        self.assertEqual(at.session_state["active_page"], "All Expenses")
        self.assertTrue(any("Team Lunch" in md.value for md in at.markdown))

        # Verify empty DB vs populated Dashboard HTML markers
        at.sidebar.button(key="nav_Dashboard").click().run()
        dash_html = "\n".join(md.value for md in at.markdown)
        self.assertIn("Hi, Siddhika", dash_html)
        self.assertIn("Account Balance", dash_html)
        self.assertIn("Monthly Expenses", dash_html)
        self.assertIn("Total Investments", dash_html)
        self.assertIn("Savings Goal", dash_html)
        self.assertIn("₹", dash_html)

        # Toggle balance privacy
        at.button(key="dash_toggle_balance").click().run()
        self.assertFalse(at.exception)
        hidden_html = "\n".join(md.value for md in at.markdown)
        self.assertIn("••••••", hidden_html)

        # Edit and delete transaction via All Expenses UI buttons with confirmation
        at.sidebar.button(key="nav_All Expenses").click().run()
        tx_id = database.get_transactions()[0]["id"]
        at.button(key=f"tx_edit_{tx_id}").click().run()
        self.assertFalse(at.exception)
        at.text_input[1].set_value("Team Lunch Updated")
        [b for b in at.button if b.label == "Save Changes"][0].click().run()
        self.assertEqual(database.get_transactions()[0]["title"], "Team Lunch Updated")

        at.button(key=f"tx_del_{tx_id}").click().run()
        at.button(key="confirm_tx_del_yes").click().run()
        self.assertEqual(database.get_transactions(), [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
