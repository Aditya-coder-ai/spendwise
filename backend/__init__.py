"""SpendWise backend package.

Public API entry points are exposed here as services are implemented.
No module in this package may import Streamlit.
"""

from backend.budget_service import (
    Budget,
    BudgetStatus,
    calculate_budget_status,
    get_monthly_budget,
    set_monthly_budget,
)
from backend.category_service import (
    Category,
    add_category,
    delete_category,
    get_categories,
    get_category_by_id,
    get_expense_categories,
    get_income_categories,
    reassign_and_delete_category,
    rename_category,
)
from backend.dashboard_service import (
    DashboardSummary,
    MonthlySummary,
    get_dashboard_summary,
    get_monthly_summary,
)
from backend.exceptions import (
    DatabaseError,
    DuplicateError,
    IntegrityError,
    NotFoundError,
    SpendWiseError,
    ValidationError,
)
from backend.money import format_inr, paise_to_rupees, rupees_to_paise
from backend.report_service import (
    CategoryBreakdownItem,
    CategoryExpenseSummary,
    DateRangeSummary,
    MonthlyReport,
    MonthlyTrendPoint,
    get_category_expense_dataframe,
    get_category_expense_summary,
    get_date_range_summary,
    get_monthly_report,
    get_spending_trends,
    get_spending_trends_dataframe,
)
from backend.transaction_service import (
    Transaction,
    add_transaction,
    delete_transaction,
    get_recent_transactions,
    get_transaction_by_id,
    get_transactions,
    update_transaction,
)

__all__ = [
    "Budget",
    "BudgetStatus",
    "Category",
    "CategoryBreakdownItem",
    "CategoryExpenseSummary",
    "DashboardSummary",
    "DatabaseError",
    "DateRangeSummary",
    "DuplicateError",
    "IntegrityError",
    "MonthlyReport",
    "MonthlySummary",
    "MonthlyTrendPoint",
    "NotFoundError",
    "SpendWiseError",
    "Transaction",
    "ValidationError",
    "add_category",
    "add_transaction",
    "calculate_budget_status",
    "delete_category",
    "delete_transaction",
    "format_inr",
    "get_categories",
    "get_category_by_id",
    "get_category_expense_dataframe",
    "get_category_expense_summary",
    "get_dashboard_summary",
    "get_date_range_summary",
    "get_expense_categories",
    "get_income_categories",
    "get_monthly_budget",
    "get_monthly_report",
    "get_monthly_summary",
    "get_recent_transactions",
    "get_spending_trends",
    "get_spending_trends_dataframe",
    "get_transaction_by_id",
    "get_transactions",
    "paise_to_rupees",
    "reassign_and_delete_category",
    "rename_category",
    "rupees_to_paise",
    "set_monthly_budget",
    "update_transaction",
]
