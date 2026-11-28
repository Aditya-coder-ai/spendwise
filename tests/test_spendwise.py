"""Automated unit, backend-integration, and Streamlit AppTest suite for SpendWise."""

from __future__ import annotations

from datetime import date
import math
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import backend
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
        tx1 = database.add_transaction("Salary", 85000.0, "Salary", "Income", "2026-11-01")
        tx2 = database.add_transaction("Groceries", 2450.5, "Food", "Expense", "2026-11-05")
        tx3 = database.add_transaction("Previous Rent", 18000.0, "Rent", "Expense", "2026-10-02")
        self.assertGreater(tx3, 0)

        all_tx = database.get_transactions()
        self.assertEqual([t["id"] for t in all_tx], [tx2, tx1, tx3])

        database.update_transaction(tx2, "Organic Groceries", 2600.0, "Food", "Expense", "2026-11-06")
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
        self.assertEqual(cat_totals[0]["category"], "Food")
        self.assertEqual(cat_totals[0]["total"], 2600.0)

        self.assertTrue(database.delete_transaction(tx2))
        self.assertEqual(len(database.get_transactions()), 2)

    def test_validation_and_sql_injection_safety(self) -> None:
        with self.assertRaises(database.ValidationError):
            database.add_transaction("", 100.0, "Food", "Expense", "2026-11-01")
        with self.assertRaises(database.ValidationError):
            database.add_transaction("Zero", 0.0, "Food", "Expense", "2026-11-01")
        with self.assertRaises(database.ValidationError):
            database.add_transaction("NaN", math.nan, "Food", "Expense", "2026-11-01")
        with self.assertRaises(database.ValidationError):
            database.add_transaction("Bool", True, "Food", "Expense", "2026-11-01")
        with self.assertRaises(database.ValidationError):
            database.add_transaction("BadCat", 10.0, "InvalidCategory", "Expense", "2026-11-01")
        with self.assertRaises(database.ValidationError):
            database.add_transaction("BadDate", 10.0, "Food", "Expense", "2026-02-30")

        # SQL injection payload stored safely as plain text and searchable safely
        inj_id = database.add_transaction("Coffee'; DROP TABLE transactions;--", 150.0, "Food", "Expense", "2026-11-10")
        self.assertGreater(inj_id, 0)
        found = database.get_transactions(search="DROP TABLE")
        self.assertEqual(len(found), 1)

    def test_budgets_bills_investments_goals_cards_settings(self) -> None:
        database.add_transaction("Supermarket", 4500.0, "Food", "Expense", date.today().isoformat())
        database.upsert_budget("Food", 5000.0)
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

    def test_legacy_v0_migration_upgrade(self) -> None:
        # Simulate pre-integration v0 database and verify non-destructive upgrade to backend schema
        legacy_path = Path(self._tmp_dir.name) / "legacy_v0.db"
        conn = sqlite3.connect(str(legacy_path))
        conn.execute(
            "CREATE TABLE transactions (id INTEGER PRIMARY KEY, title TEXT, amount REAL, category TEXT, transaction_type TEXT, date TEXT);"
        )
        conn.execute(
            "INSERT INTO transactions (title, amount, category, transaction_type, date) VALUES ('Old Lunch', 350.0, 'Food & Grocery', 'Expense', '2026-11-01');"
        )
        conn.execute(
            "CREATE TABLE budgets (id INTEGER PRIMARY KEY, category TEXT, monthly_limit REAL, updated_at TEXT);"
        )
        conn.commit()
        conn.close()

        os.environ["SPENDWISE_DB_PATH"] = str(legacy_path)
        database.create_tables()
        migrated = backend.get_transactions()
        self.assertEqual(len(migrated), 1)
        self.assertEqual(migrated[0]["title"], "Old Lunch")
        self.assertEqual(migrated[0]["amount_paise"], 35000)
        self.assertEqual(migrated[0]["category_name"], "Food")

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
        self.assertGreater(len(backend.get_transactions()), 20)
        self.assertGreater(len(database.get_budgets()), 0)
        self.assertGreater(len(database.get_bills()), 0)
        self.assertGreater(len(database.get_investments()), 0)
        self.assertGreater(len(database.get_goals()), 0)
        self.assertGreater(len(database.get_cards()), 0)

        database.clear_all_data()
        self.assertFalse(database.has_any_data())
        self.assertEqual(database.get_setting("demo_loaded"), "0")
        # Default backend categories stay seeded
        self.assertEqual(len(backend.get_categories()), 14)

    def test_streamlit_apptest_empty_and_demo_navigation(self) -> None:
        from streamlit.testing.v1 import AppTest

        at = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "main.py"), default_timeout=15)
        at.run()
        self.assertFalse(at.exception)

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

        at.sidebar.button(key="sidebar_load_demo").click().run()
        self.assertFalse(at.exception)
        self.assertTrue(database.has_any_data())

        for key in nav_keys:
            at.sidebar.button(key=key).click().run()
            self.assertFalse(at.exception, msg=f"Exception with demo data for {key}: {at.exception}")

    def test_backend_integration_all_workflows_and_persistence(self) -> None:
        from streamlit.testing.v1 import AppTest

        main_path = str(Path(__file__).resolve().parents[1] / "main.py")
        at = AppTest.from_file(main_path, default_timeout=15)
        at.run()
        self.assertFalse(at.exception)

        # 1. Add an income transaction via UI
        at.button(key="header_add_btn").click().run()
        at.radio(key="tx_form_type_new").set_value("Income").run()
        title_box = [ti for ti in at.text_input if ti.label.startswith("Description")][0]
        title_box.set_value("Monthly Salary")
        amt_box = [ni for ni in at.number_input if ni.label.startswith("Amount")][0]
        amt_box.set_value(50000.0)
        [b for b in at.button if b.label == "Save Transaction"][0].click().run()
        self.assertFalse(at.exception)

        # 2. Add an expense transaction via UI
        at.button(key="tx_open_add_btn").click().run()
        at.radio(key="tx_form_type_new").set_value("Expense").run()
        title_box = [ti for ti in at.text_input if ti.label.startswith("Description")][0]
        title_box.set_value("Team Lunch")
        amt_box = [ni for ni in at.number_input if ni.label.startswith("Amount")][0]
        amt_box.set_value(1250.0)
        [b for b in at.button if b.label == "Save Transaction"][0].click().run()
        self.assertFalse(at.exception)

        # Verify persisted directly in backend
        backend_txs = backend.get_transactions()
        self.assertEqual(len(backend_txs), 2)

        # 3. Verify dashboard balance calculations (50,000 - 1,250 = 48,750)
        today_ym = date.today().strftime("%Y-%m")
        dash = backend.get_dashboard_summary(month=today_ym)
        self.assertEqual(dash["available_balance_paise"], 4_875_000)
        self.assertEqual(dash["monthly_expense_paise"], 125_000)

        at.sidebar.button(key="nav_Dashboard").click().run()
        self.assertFalse(at.exception)
        dash_html = "\n".join(md.value for md in at.markdown)
        self.assertIn("48,750.00", dash_html)
        self.assertIn("1,250.00", dash_html)

        # 4. Edit existing transaction via UI
        at.sidebar.button(key="nav_All Expenses").click().run()
        exp_tx = [t for t in backend.get_transactions() if t["transaction_type"] == "expense"][0]
        at.button(key=f"tx_edit_{exp_tx['id']}").click().run()
        title_box = [ti for ti in at.text_input if ti.label.startswith("Description")][0]
        title_box.set_value("Team Lunch Updated")
        amt_box = [ni for ni in at.number_input if ni.label.startswith("Amount")][0]
        amt_box.set_value(2000.0)
        [b for b in at.button if b.label == "Save Changes"][0].click().run()
        self.assertFalse(at.exception)
        reloaded_exp = backend.get_transaction_by_id(exp_tx["id"])
        self.assertEqual(reloaded_exp["title"], "Team Lunch Updated")
        self.assertEqual(reloaded_exp["amount_paise"], 200_000)

        # 5 & 6 & 7. Monthly calculations & reports/charts reflect updated amount
        monthly_sum = backend.get_monthly_summary(today_ym)
        self.assertEqual(monthly_sum["expense_paise"], 200_000)
        at.sidebar.button(key="nav_Insights").click().run()
        self.assertFalse(at.exception)
        at.sidebar.button(key="nav_Analytics").click().run()
        self.assertFalse(at.exception)

        # 8. Test overall monthly budget (backend) & category budget in Budgets page
        at.sidebar.button(key="nav_Budgets").click().run()
        overall_input = [ni for ni in at.number_input if "Overall" in ni.label][0]
        overall_input.set_value(2200.0)
        [b for b in at.button if b.label == "Save Monthly Budget"][0].click().run()
        self.assertFalse(at.exception)
        b_status = backend.calculate_budget_status(today_ym)
        self.assertTrue(b_status["has_budget"])
        self.assertEqual(b_status["budget_paise"], 220_000)
        self.assertEqual(b_status["spent_paise"], 200_000)
        self.assertIn(80, b_status["alerts"])

        # 9. Simulate full app restart (new AppTest instance reading same SQLite file)
        at_restarted = AppTest.from_file(main_path, default_timeout=15)
        at_restarted.run()
        self.assertFalse(at_restarted.exception)
        restarted_html = "\n".join(md.value for md in at_restarted.markdown)
        self.assertIn("48,000.00", restarted_html)
        self.assertIn("2,000.00", restarted_html)

        # 10. Delete expense transaction via UI confirmation and verify balance updates back
        at_restarted.sidebar.button(key="nav_All Expenses").click().run()
        at_restarted.button(key=f"tx_del_{exp_tx['id']}").click().run()
        at_restarted.button(key="confirm_tx_del_yes").click().run()
        self.assertFalse(at_restarted.exception)
        self.assertEqual(len(backend.get_transactions()), 1)
        self.assertEqual(backend.get_dashboard_summary(month=today_ym)["available_balance_paise"], 5_000_000)

    def test_rendered_html_has_no_indented_code_blocks_or_blank_lines(self) -> None:
        from streamlit.testing.v1 import AppTest

        database.load_demo_data()
        at = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "main.py"), default_timeout=15)
        at.run()
        self.assertFalse(at.exception)

        nav_keys = [
            "nav_Dashboard",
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
        ]
        for key in nav_keys:
            at.sidebar.button(key=key).click().run()
            self.assertFalse(at.exception, msg=f"Exception on {key}: {at.exception}")
            all_md = list(at.markdown) + list(at.sidebar.markdown)
            for md in all_md:
                val = md.value
                if "<" in val and ">" in val:
                    for line in val.splitlines():
                        self.assertNotEqual(line.strip(), "", msg=f"Blank line inside HTML block on {key}: {val[:120]}")
                        self.assertFalse(
                            line.startswith("    "),
                            msg=f"4+ space indented HTML line on {key} (triggers <pre><code>): {line!r}",
                        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
