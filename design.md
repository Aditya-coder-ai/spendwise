# SpendWise --- UI Design Specification

> **Purpose:** This document defines the visual direction and dashboard
> layout for SpendWise, a personal finance management web application
> built with Python and Streamlit.
>
> **Design reference:** The dashboard screenshot supplied by the team
> (Expensify-style finance dashboard). Use it as the visual reference
> for layout, spacing, hierarchy, cards, charts, and navigation. The
> product name, content, and branding must remain **SpendWise**.

------------------------------------------------------------------------

## 1. Design direction

Create a clean, modern personal-finance dashboard that feels like a
polished SaaS product.

### Visual goals

-   Light, uncluttered interface with a soft off-white / very light grey
    canvas.
-   White cards with subtle borders, rounded corners, and restrained
    shadows.
-   A fixed-looking left sidebar for primary navigation.
-   A spacious top header with a friendly greeting, short supporting
    text, current date/time, and a search field.
-   A card-based dashboard with clear financial summaries and data
    visualizations.
-   Use color to distinguish financial categories and chart series, not
    as decoration everywhere.
-   Keep typography compact but readable, with strong hierarchy between
    page titles, card labels, values, and supporting indicators.

### Overall feel

**Professional · Calm · Minimal · Data-focused · Friendly**

Avoid: - Dark-mode styling for the default dashboard. - Heavy gradients,
large decorative illustrations, or excessive animation. - Dense tables
without spacing. - Bright colors across entire page backgrounds. - Tiny
labels that become unreadable at normal laptop resolution.

------------------------------------------------------------------------

## 2. Application shell and layout

The main dashboard should use a two-column application shell:

1.  **Left sidebar:** persistent navigation.
2.  **Main content area:** header and page content.

### Suggested desktop proportions

-   Sidebar: approximately 190--215 px wide.
-   Main content: remaining available width.
-   Main content horizontal padding: 22--28 px.
-   Main content vertical spacing: 16--22 px.
-   Dashboard cards: consistent gaps of approximately 12--16 px.
-   Use a responsive layout: on narrower screens, collapse or simplify
    the sidebar and stack cards into fewer columns.

The reference is a desktop-first dashboard. Prioritize a polished laptop
layout while ensuring the page remains usable on smaller screens.

------------------------------------------------------------------------

## 3. Branding and color palette

Use a restrained blue-violet brand color with neutral surfaces. The
exact values below are proposed implementation tokens and may be tuned
to match the reference.

  -----------------------------------------------------------------------
  Token                   Suggested value         Usage
  ----------------------- ----------------------- -----------------------
  Brand / primary         `#5965F5`               Primary buttons, active
                                                  navigation, key chart
                                                  series

  Brand dark              `#414BCB`               Hover / pressed states

  Page background         `#F5F6FA`               Main application
                                                  background

  Surface                 `#FFFFFF`               Cards, sidebar, header

  Border                  `#E8EAF1`               Card outlines and
                                                  dividers

  Text primary            `#202333`               Headings and important
                                                  values

  Text secondary          `#777D8D`               Labels, helper text,
                                                  metadata

  Positive                `#27AE78`               Income, savings growth,
                                                  positive change

  Negative                `#E45B67`               Expenses, overspending,
                                                  negative change

  Warning                 `#E9A52A`               Budget warnings and
                                                  goals

  Purple                  `#9B62D9`               Investments / secondary
                                                  data series

  Teal                    `#27BFC4`               Additional category
                                                  series
  -----------------------------------------------------------------------

### Category colors

Keep category colors consistent across charts, legends, filters, and
category labels.

-   Food & Grocery --- blue
-   Investment --- amber
-   Shopping --- green
-   Travelling --- purple
-   Miscellaneous --- orange
-   Bills & Subscription --- teal

Do not rely on color alone to communicate meaning. Include labels,
icons, or text values.

------------------------------------------------------------------------

## 4. Typography

Use a clean sans-serif font. Prefer **Inter** when available; otherwise
use the system sans-serif font.

Suggested hierarchy: - Page title / greeting: 22--26 px, semibold. -
Page subtitle: 12--14 px, regular, secondary color. - Card title: 12--14
px, medium. - Main metric: 22--28 px, semibold. - Chart title: 14--16
px, semibold. - Table body: 12--14 px. - Small metadata / trend labels:
10--12 px, but never below comfortable readability.

Use Indian currency formatting throughout, for example `₹24,093.00`.
Keep number formatting consistent across cards, charts, tables, and
reports.

------------------------------------------------------------------------

## 5. Sidebar navigation

The sidebar should be white, separated from the main canvas by a subtle
vertical border.

### Sidebar structure

**Top** - SpendWise logo / wordmark. - Optional compact tagline such as
"Personal Finance".

**General** - Dashboard - All Expenses - Bills & Subscriptions -
Investments - Cards - Goals

**Tools** - Insights - Analytics

**Other** - Settings - Help Center

### Interaction states

-   Default item: neutral text and a simple line icon.
-   Active item: pale lavender/blue background, brand-colored icon and
    text, rounded corners.
-   Hover: subtle neutral or pale brand background.
-   Use consistent icon size and alignment.
-   Keep section labels small and muted.

For the first working version, navigation can be implemented with
Streamlit sidebar controls or a custom navigation component. The visual
result should resemble a persistent vertical navigation menu.

------------------------------------------------------------------------

## 6. Top header

At the top of the main content area, include:

-   Greeting, e.g. **"Hi, Siddhika 👋"**
-   Supporting line: "Track your income, expenses and financial goals."
-   Current date (and time if practical).
-   Search field with placeholder: "Search expenses, transactions..."
-   Optional profile/avatar control and notification/action icons.

The greeting should be personalized using the current user's display
name if a profile feature is implemented. Otherwise use a neutral
greeting such as "Welcome to SpendWise".

Keep the header compact so that the dashboard cards remain visible
without excessive scrolling.

------------------------------------------------------------------------

## 7. Dashboard page

The dashboard is the primary landing page. Follow the reference's
card-based composition.

### 7.1 Summary metric cards

Place four summary cards in one row on a wide desktop screen:

1.  **Account Balance**
    -   Current available balance.
    -   Optional small trend indicator versus previous month.
    -   Optional visibility toggle for the amount.
2.  **Monthly Expenses**
    -   Total expenses for the selected month.
    -   Show change versus previous month.
    -   Use negative/red styling for an increase in spending and
        positive/green styling for a decrease, with clear wording.
3.  **Total Investments**
    -   Total amount recorded as investments.
    -   Optional small sparkline / trend line if historical data exists.
4.  **Savings Goal**
    -   Goal name, target amount, current saved amount, and progress
        ring.
    -   If no goal exists, show a call to action to create one.

Each card should have: - Small icon and label at the top. - Large,
prominent metric. - Small supporting information below or beside the
metric. - Consistent height, padding, border radius, and spacing. - A
subtle overflow / actions menu only if the actions are functional.

**Data integrity:** Do not display hard-coded sample balances as if they
are real user data. For an empty database, show ₹0.00 and a helpful
empty state, or clearly marked demo data.

### 7.2 Monthly expenses chart

Place a wide chart card below the summary cards.

-   Title: **Monthly Expenses**
-   Bar chart showing monthly expense totals.
-   Use a muted pale brand color for the background/reference bars and a
    stronger brand color for the main values only if the chart design
    supports that distinction.
-   Include month labels and a readable y-axis with rupee formatting.
-   Add a period selector such as "Last 6 months" / "This year".
-   Optional trend label comparing the selected period with the previous
    period.

The chart must use actual transaction data. If no data exists, show a
friendly empty state with a prompt to add the first expense.

### 7.3 Top spending categories chart

Place a category breakdown card alongside the monthly chart on wide
screens.

-   Title: **Top Categories**
-   Donut chart with a hole in the center.
-   Legend on the right or below, depending on available width.
-   Show category name and total amount.
-   Use the shared category color mapping.
-   Include a period selector if supported.

On smaller screens, stack the chart cards vertically.

### 7.4 Recent transactions

Below the charts, include a **Recent Transactions** card/table.

Suggested columns: - Transaction / description - Category - Date - Type
(Income / Expense) - Amount - Optional actions (edit / delete)

Design details: - Use compact rows with generous vertical alignment. -
Use category icons or small colored markers. - Display income and
expense amounts distinctly. - Show the newest transactions first. -
Include a "View all" action that navigates to All Expenses.

### 7.5 Bills and subscriptions preview

Optionally include a card showing upcoming or recently paid bills: -
Bill / subscription name - Due date - Amount - Payment status

Only include this card when the underlying feature and data are
implemented. Otherwise leave it out of the initial dashboard rather than
showing decorative, non-functional content.

------------------------------------------------------------------------

## 8. Other application pages

Use the same shell, typography, colors, card styling, and spacing across
all pages.

### All Expenses / Transactions

-   Page title and short description.
-   Primary "Add Transaction" action.
-   Search and filters: date range, category, type.
-   Table of transactions.
-   Add / edit form with description, amount, category, type, and date.
-   Confirmation before deletion.
-   Clear empty state when there are no records.

### Bills & Subscriptions

-   List of recurring bills or subscriptions.
-   Name, amount, billing cycle, next due date, and status.
-   Add, edit, and delete actions.
-   Upcoming due items should be easy to identify.

### Investments

-   Investment entries with name, amount, date, and type.
-   Summary of total recorded investments.
-   Optional allocation chart if sufficient data exists.
-   Do not imply live market prices or returns unless a real data source
    is integrated.

### Cards

-   A page to record and view payment-card details or card-related
    spending.
-   Never store full card numbers, CVVs, PINs, or other sensitive
    payment credentials.
-   If card tracking is outside the project scope, keep this page out of
    the first release.

### Goals

-   Create a savings goal with a name, target amount, current saved
    amount, and target date.
-   Show progress bars or progress rings.
-   Allow users to update progress.

### Insights / Analytics

-   Monthly and category-based spending summaries.
-   Income versus expense comparisons.
-   Savings trends.
-   Filters for time period.
-   Keep insights descriptive and based on recorded data; avoid
    unsupported financial advice.

### Settings

-   Basic profile / display name.
-   Currency display preference (default: INR / ₹).
-   Optional theme preference if implemented.

------------------------------------------------------------------------

## 9. Streamlit implementation guidance

Use Streamlit as the application framework and keep the code modular.

### Suggested project structure

``` text
SpendWise/
│
├── main.py
├── database.py
├── dashboard.py
├── transactions.py
├── budgets.py
├── reports.py
├── styles.py
│
├── requirements.txt
├── README.md
├── design.md
├── .gitignore
│
└── assets/
    └── logo.png
```

### Responsibilities by module

  -----------------------------------------------------------------------
  File                                Responsibility
  ----------------------------------- -----------------------------------
  `main.py`                           App entry point, page
                                      configuration, navigation and
                                      routing

  `database.py`                       SQLite connection, schema creation,
                                      and database queries

  `dashboard.py`                      Summary cards, monthly chart,
                                      category chart, recent transactions

  `transactions.py`                   Add, view, edit, delete, search,
                                      and filter transactions

  `budgets.py`                        Budget creation, tracking, and
                                      budget status

  `reports.py`                        Aggregations, analytics, and report
                                      visualizations

  `styles.py`                         Shared CSS, design tokens, and
                                      reusable style helpers
  -----------------------------------------------------------------------

### Recommended packages

-   `streamlit` --- web interface.
-   `pandas` --- tabular data processing.
-   `plotly` --- interactive charts.
-   `sqlite3` --- local database (included with Python).

Use `st.set_page_config()` to set the page title, icon, and wide layout.
Use Streamlit columns, containers, metrics, forms, and session state
where appropriate.

### Styling guidance

-   Use a small shared CSS layer for the sidebar, cards, spacing,
    typography, and active states.
-   Avoid scattering one-off CSS across page modules.
-   Keep reusable UI elements in helper functions where practical.
-   Ensure all controls work; do not create visual buttons that have no
    action.
-   Preserve Streamlit's accessibility and keyboard behavior when
    applying custom CSS.

------------------------------------------------------------------------

## 10. Shared component and data contracts

Frontend and backend work must agree on interfaces before parallel
development.

### Suggested transaction fields

  Field                Type      Notes
  -------------------- --------- -------------------------------
  `id`                 Integer   Unique transaction ID
  `title`              Text      Short description
  `amount`             Real      Positive numeric amount
  `category`           Text      Selected category
  `transaction_type`   Text      `Income` or `Expense`
  `date`               Text      ISO date format: `YYYY-MM-DD`

### Suggested backend functions

Agree on exact names and return types before implementation. A starting
contract could be:

``` python
create_tables()
add_transaction(title, amount, category, transaction_type, date)
get_transactions()
update_transaction(transaction_id, title, amount, category, transaction_type, date)
delete_transaction(transaction_id)
get_monthly_summary(year, month)
get_category_totals(start_date, end_date)
```

The backend should validate inputs and use parameterized SQL queries.
The frontend should call these functions rather than writing SQL
directly.

### Important integration rules

-   Keep one agreed database schema.
-   Use the same category names in forms, database records, filters, and
    charts.
-   Store amounts as numeric values, not formatted currency strings.
-   Store dates consistently in ISO format.
-   Keep database access in `database.py`.
-   Do not commit a real user's private financial database to GitHub.
-   Use `.gitignore` to exclude local database files and secrets.
-   Coordinate changes to shared files through Git branches and pull
    requests.

------------------------------------------------------------------------

## 11. Responsive behavior

### Desktop

-   Sidebar visible.
-   Four summary cards in one row.
-   Monthly expenses and category charts side by side.
-   Recent transactions below.

### Tablet

-   Sidebar may collapse or become a compact navigation.
-   Summary cards use two columns.
-   Charts stack or use balanced columns depending on width.

### Mobile

-   Navigation becomes compact.
-   Summary cards stack or use two columns when space permits.
-   Charts stack vertically.
-   Tables should remain readable, using horizontal scrolling or a
    compact list layout.

------------------------------------------------------------------------

## 12. Accessibility and usability

-   Maintain sufficient text/background contrast.
-   Use descriptive labels for inputs and buttons.
-   Show validation messages close to the relevant form fields.
-   Confirm destructive actions such as deleting a transaction.
-   Use readable currency and date formatting.
-   Provide empty, loading, and error states.
-   Do not communicate positive/negative status using color alone.

------------------------------------------------------------------------

## 13. Definition of done

The dashboard design is ready for submission when:

-   [ ] SpendWise branding and sidebar navigation are consistent.
-   [ ] Dashboard summary cards show values from the database.
-   [ ] Users can add, view, edit, and delete transactions.
-   [ ] Search and filters work.
-   [ ] Monthly expense chart uses recorded data.
-   [ ] Category donut chart uses recorded data.
-   [ ] Budget creation and tracking work.
-   [ ] Empty database states are handled cleanly.
-   [ ] The app is usable at laptop and smaller screen widths.
-   [ ] No visible button or navigation item is misleading or
    non-functional.
-   [ ] The project runs from the documented setup instructions.

------------------------------------------------------------------------

## 14. Design reference interpretation

The supplied reference image establishes the following key visual
patterns:

1.  A light finance dashboard with a left vertical navigation rail.
2.  A greeting and search-oriented header.
3.  Four compact financial summary cards across the top.
4.  A monthly expense bar chart.
5.  A category distribution donut chart with a legend.
6.  A recent expenses section and a bills/subscriptions preview below.
7.  Rounded white cards, soft borders, restrained shadows, and small
    colored icons.

Recreate these patterns in SpendWise while using original SpendWise
branding, realistic application data, and functional interactions. The
screenshot is a visual reference, not a requirement to copy another
product's name, logo, or exact content.

------------------------------------------------------------------------

**Product name:** SpendWise\
**Product type:** Personal Finance Management Web Application\
**Framework:** Python + Streamlit\
**Team:** Siddhika Baranwal and Adi\
**Primary design direction:** Light, modern, card-based financial
dashboard
