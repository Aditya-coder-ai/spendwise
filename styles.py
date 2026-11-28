"""Design tokens, shared CSS, Indian currency formatters, and reusable UI helpers for SpendWise."""

from __future__ import annotations

from datetime import date, datetime
import html
import math
from typing import Any

import streamlit as st

from backend.money import format_inr, paise_to_rupees

# ---------------------------------------------------------------------------
# Design Tokens
# ---------------------------------------------------------------------------

COLORS: dict[str, str] = {
    "primary": "#5965F5",
    "primary_dark": "#414BCB",
    "primary_tint": "#EEF0FE",
    "page_bg": "#F5F6FA",
    "surface": "#FFFFFF",
    "border": "#E8EAF1",
    "text_primary": "#202333",
    "text_secondary": "#777D8D",
    "positive": "#27AE78",
    "positive_bg": "#EAF8F2",
    "negative": "#E45B67",
    "negative_bg": "#FDEEEF",
    "warning": "#E9A52A",
    "warning_bg": "#FEF6E6",
    "purple": "#9B62D9",
    "purple_bg": "#F4EEFC",
    "teal": "#27BFC4",
    "teal_bg": "#E9F9FA",
    "blue": "#3B82F6",
    "blue_bg": "#EDF4FF",
    "orange": "#F97316",
    "orange_bg": "#FFF1E7",
}

CATEGORY_META: dict[str, dict[str, str]] = {
    # Expense categories (backend defaults + aliases)
    "Food": {"color": "#3B82F6", "bg": "#EDF4FF", "icon": "🛒"},
    "Food & Grocery": {"color": "#3B82F6", "bg": "#EDF4FF", "icon": "🛒"},
    "Shopping": {"color": "#27AE78", "bg": "#EAF8F2", "icon": "🛍"},
    "Transportation": {"color": "#9B62D9", "bg": "#F4EEFC", "icon": "✈"},
    "Travelling": {"color": "#9B62D9", "bg": "#F4EEFC", "icon": "✈"},
    "Bills": {"color": "#27BFC4", "bg": "#E9F9FA", "icon": "🧾"},
    "Bills & Subscription": {"color": "#27BFC4", "bg": "#E9F9FA", "icon": "🧾"},
    "Rent": {"color": "#5965F5", "bg": "#EEF0FE", "icon": "🏠"},
    "Healthcare": {"color": "#E45B67", "bg": "#FDEEEF", "icon": "🏥"},
    "Education": {"color": "#0EA5E9", "bg": "#EBF7FE", "icon": "📚"},
    "Entertainment": {"color": "#EC4899", "bg": "#FDF0F6", "icon": "🎬"},
    "Other Expense": {"color": "#F97316", "bg": "#FFF1E7", "icon": "📦"},
    "Miscellaneous": {"color": "#F97316", "bg": "#FFF1E7", "icon": "📦"},
    # Income categories (backend defaults)
    "Salary": {"color": "#27AE78", "bg": "#EAF8F2", "icon": "💼"},
    "Business": {"color": "#3B82F6", "bg": "#EDF4FF", "icon": "🏢"},
    "Freelance": {"color": "#9B62D9", "bg": "#F4EEFC", "icon": "💻"},
    "Investment": {"color": "#E9A52A", "bg": "#FEF6E6", "icon": "📈"},
    "Other Income": {"color": "#27BFC4", "bg": "#E9F9FA", "icon": "💰"},
}

_FALLBACK_PALETTE: tuple[tuple[str, str, str], ...] = (
    ("#5965F5", "#EEF0FE", "🏷"),
    ("#3B82F6", "#EDF4FF", "🏷"),
    ("#27AE78", "#EAF8F2", "🏷"),
    ("#9B62D9", "#F4EEFC", "🏷"),
    ("#27BFC4", "#E9F9FA", "🏷"),
    ("#E9A52A", "#FEF6E6", "🏷"),
    ("#F97316", "#FFF1E7", "🏷"),
)


def get_category_meta(category: str) -> dict[str, str]:
    """Return consistent color, badge tint, and icon for default or custom categories."""
    if category in CATEGORY_META:
        return CATEGORY_META[category]
    idx = sum(ord(ch) for ch in str(category)) % len(_FALLBACK_PALETTE)
    color, bg, icon = _FALLBACK_PALETTE[idx]
    return {"color": color, "bg": bg, "icon": icon}


CATEGORY_COLORS: dict[str, str] = {cat: meta["color"] for cat, meta in CATEGORY_META.items()}

CURRENCY_SYMBOLS: dict[str, str] = {
    "INR": "₹",
    "USD": "$",
    "EUR": "€",
    "GBP": "£",
}

FONT_STACK = "'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif"


# ---------------------------------------------------------------------------
# Formatting Helpers
# ---------------------------------------------------------------------------


def _format_indian_grouping(int_part: str) -> str:
    """Group digits using the Indian numbering system (xx,xx,xxx)."""
    if len(int_part) <= 3:
        return int_part
    last_three = int_part[-3:]
    rest = int_part[:-3]
    groups: list[str] = []
    while len(rest) > 2:
        groups.append(rest[-2:])
        rest = rest[:-2]
    if rest:
        groups.append(rest)
    return ",".join(reversed(groups)) + "," + last_three


def _format_western_grouping(int_part: str) -> str:
    """Group digits using standard 3-digit grouping."""
    return f"{int(int_part):,}"


def format_currency(
    amount: float | int | None,
    currency: str = "INR",
    show_sign: bool = False,
    masked: bool = False,
    decimals: int = 2,
) -> str:
    """Format a numeric amount using Indian currency conventions by default."""
    symbol = CURRENCY_SYMBOLS.get(currency, "₹")
    if masked:
        return f"{symbol} ••••••"

    val = 0.0 if amount is None else float(amount)
    if not math.isfinite(val):
        val = 0.0

    rounded = round(val, decimals)
    if abs(rounded) < 10 ** (-decimals - 1):
        rounded = 0.0

    sign = ""
    if rounded < 0:
        sign = "-"
    elif show_sign and rounded > 0:
        sign = "+"

    abs_val = abs(rounded)
    fixed = f"{abs_val:.{decimals}f}"
    if "." in fixed:
        int_part, dec_part = fixed.split(".")
        dec_suffix = f".{dec_part}"
    else:
        int_part = fixed
        dec_suffix = ""

    grouped = (
        _format_indian_grouping(int_part)
        if currency == "INR"
        else _format_western_grouping(int_part)
    )
    return f"{sign}{symbol}{grouped}{dec_suffix}"


def format_paise(
    paise: int,
    currency: str = "INR",
    show_sign: bool = False,
    masked: bool = False,
) -> str:
    """Format backend integer paise cleanly using backend.money helpers."""
    if masked:
        symbol = CURRENCY_SYMBOLS.get(currency, "₹")
        return f"{symbol} ••••••"
    if currency == "INR":
        formatted = format_inr(paise)
        if show_sign and paise > 0:
            return f"+{formatted}"
        return formatted
    rupees = float(paise_to_rupees(paise))
    return format_currency(rupees, currency=currency, show_sign=show_sign, masked=False)


def format_date_display(iso_date: str | date | datetime) -> str:
    """Format an ISO YYYY-MM-DD date string into a readable short label."""
    if isinstance(iso_date, datetime):
        dt = iso_date.date()
    elif isinstance(iso_date, date):
        dt = iso_date
    else:
        try:
            dt = date.fromisoformat(str(iso_date)[:10])
        except ValueError:
            return str(iso_date)
    return dt.strftime("%d %b %Y")


def build_indian_y_ticks(max_value: float, currency: str = "INR", tick_count: int = 5) -> tuple[list[float], list[str]]:
    """Compute crisp rounded y-axis tick values and formatted currency labels."""
    ceiling = max(float(max_value), 100.0)
    raw_step = ceiling / max(tick_count - 1, 1)
    magnitude = 10 ** math.floor(math.log10(raw_step))
    residual = raw_step / magnitude
    if residual <= 1.0:
        nice = 1.0
    elif residual <= 2.0:
        nice = 2.0
    elif residual <= 2.5:
        nice = 2.5
    elif residual <= 5.0:
        nice = 5.0
    else:
        nice = 10.0
    step = nice * magnitude
    vals = [round(step * i, 2) for i in range(tick_count)]
    labels = [format_currency(v, currency=currency, decimals=0) for v in vals]
    return vals, labels


# ---------------------------------------------------------------------------
# Global CSS Layer
# ---------------------------------------------------------------------------


def inject_global_styles() -> None:
    """Inject SpendWise's single centralized stylesheet."""
    css = f"""
    <style>
    @import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap');

    :root {{
        --sw-primary: {COLORS['primary']};
        --sw-primary-dark: {COLORS['primary_dark']};
        --sw-primary-tint: {COLORS['primary_tint']};
        --sw-bg: {COLORS['page_bg']};
        --sw-surface: {COLORS['surface']};
        --sw-border: {COLORS['border']};
        --sw-text: {COLORS['text_primary']};
        --sw-muted: {COLORS['text_secondary']};
        --sw-positive: {COLORS['positive']};
        --sw-negative: {COLORS['negative']};
        --sw-warning: {COLORS['warning']};
    }}

    html, body, [data-testid="stAppViewContainer"], .stApp {{
        background-color: {COLORS['page_bg']} !important;
        color: {COLORS['text_primary']} !important;
        font-family: {FONT_STACK} !important;
    }}

    /* Keep Streamlit's top bar minimal while preserving sidebar collapse button on narrow widths */
    [data-testid="stHeader"] {{
        background: transparent !important;
        height: 2.75rem !important;
    }}
    [data-testid="stToolbar"] {{
        right: 1rem;
    }}
    #MainMenu, footer {{
        visibility: hidden;
    }}

    /* Main content spacing */
    [data-testid="stMainBlockContainer"], .main .block-container {{
        padding: 18px 26px 36px 26px !important;
        max-width: 1440px !important;
    }}

    /* Sidebar shell */
    [data-testid="stSidebar"] {{
        background-color: {COLORS['surface']} !important;
        border-right: 1px solid {COLORS['border']} !important;
        min-width: 205px !important;
        max-width: 220px !important;
    }}
    [data-testid="stSidebarContent"] {{
        padding: 16px 12px 20px 12px !important;
    }}
    [data-testid="stSidebar"] .stMarkdown p {{
        font-family: {FONT_STACK};
    }}

    .sw-brand-wrap {{
        display: flex;
        align-items: center;
        gap: 10px;
        padding: 4px 6px 14px 6px;
        margin-bottom: 6px;
        border-bottom: 1px solid {COLORS['border']};
    }}
    .sw-brand-title {{
        font-size: 16px;
        font-weight: 700;
        color: {COLORS['text_primary']};
        line-height: 1.15;
        letter-spacing: -0.02em;
    }}
    .sw-brand-tag {{
        font-size: 11px;
        font-weight: 500;
        color: {COLORS['text_secondary']};
        line-height: 1.2;
    }}
    .sw-nav-label {{
        font-size: 11px;
        font-weight: 600;
        text-transform: uppercase;
        letter-spacing: 0.06em;
        color: {COLORS['text_secondary']};
        padding: 12px 10px 4px 10px;
        margin: 0;
    }}

    /* Sidebar navigation button styling */
    [data-testid="stSidebar"] button {{
        justify-content: flex-start !important;
        text-align: left !important;
        border-radius: 10px !important;
        padding: 7px 12px !important;
        min-height: 36px !important;
        font-size: 13px !important;
        font-family: {FONT_STACK} !important;
        box-shadow: none !important;
        transition: background-color 0.14s ease, color 0.14s ease !important;
    }}
    [data-testid="stSidebar"] button[kind="secondary"],
    [data-testid="stSidebar"] [data-testid="stBaseButton-secondary"] {{
        background-color: transparent !important;
        border: 1px solid transparent !important;
        color: #495064 !important;
        font-weight: 500 !important;
    }}
    [data-testid="stSidebar"] button[kind="secondary"]:hover,
    [data-testid="stSidebar"] [data-testid="stBaseButton-secondary"]:hover {{
        background-color: {COLORS['page_bg']} !important;
        color: {COLORS['text_primary']} !important;
        border-color: transparent !important;
    }}
    [data-testid="stSidebar"] button[kind="primary"],
    [data-testid="stSidebar"] [data-testid="stBaseButton-primary"] {{
        background-color: {COLORS['primary_tint']} !important;
        border: 1px solid #DDE1FC !important;
        color: {COLORS['primary']} !important;
        font-weight: 600 !important;
    }}
    [data-testid="stSidebar"] button[kind="primary"]:hover,
    [data-testid="stSidebar"] [data-testid="stBaseButton-primary"]:hover {{
        background-color: #E4E7FD !important;
        color: {COLORS['primary_dark']} !important;
    }}
    [data-testid="stSidebar"] .stButton {{
        margin-bottom: -6px !important;
    }}

    /* Primary & secondary buttons in main area */
    [data-testid="stMain"] button[kind="primary"],
    [data-testid="stMain"] [data-testid="stBaseButton-primary"] {{
        background-color: {COLORS['primary']} !important;
        border-color: {COLORS['primary']} !important;
        color: #FFFFFF !important;
        border-radius: 10px !important;
        font-weight: 500 !important;
        font-size: 13px !important;
    }}
    [data-testid="stMain"] button[kind="primary"]:hover,
    [data-testid="stMain"] [data-testid="stBaseButton-primary"]:hover {{
        background-color: {COLORS['primary_dark']} !important;
        border-color: {COLORS['primary_dark']} !important;
    }}
    [data-testid="stMain"] button[kind="secondary"],
    [data-testid="stMain"] [data-testid="stBaseButton-secondary"] {{
        background-color: {COLORS['surface']} !important;
        border: 1px solid {COLORS['border']} !important;
        color: {COLORS['text_primary']} !important;
        border-radius: 10px !important;
        font-weight: 500 !important;
        font-size: 13px !important;
    }}
    [data-testid="stMain"] button[kind="secondary"]:hover,
    [data-testid="stMain"] [data-testid="stBaseButton-secondary"]:hover {{
        background-color: {COLORS['page_bg']} !important;
        border-color: #D6DAE6 !important;
    }}

    /* Preserve accessible focus ring */
    button:focus-visible, input:focus-visible, select:focus-visible, textarea:focus-visible {{
        outline: 2px solid {COLORS['primary']} !important;
        outline-offset: 2px !important;
    }}

    /* Hide empty markdown wrapper produced by CSS injection */
    [data-testid="stElementContainer"]:has(style) {{
        display: none !important;
    }}

    /* Native Streamlit bordered containers -> crisp SpendWise white cards */
    [data-testid="stVerticalBlockBorderWrapper"],
    [class*="st-key-sw_card_"] {{
        background-color: {COLORS['surface']} !important;
        border: 1px solid {COLORS['border']} !important;
        border-radius: 14px !important;
        box-shadow: 0 1px 3px rgba(32, 35, 51, 0.04) !important;
        padding: 18px 20px !important;
    }}

    /* Inputs */
    [data-testid="stTextInput"] input,
    [data-testid="stNumberInput"] input,
    [data-testid="stDateInput"] input,
    [data-testid="stSelectbox"] div[data-baseweb="select"] > div {{
        background-color: {COLORS['surface']} !important;
        border-color: {COLORS['border']} !important;
        border-radius: 10px !important;
        font-size: 13px !important;
        color: {COLORS['text_primary']} !important;
    }}

    /* Header card */
    .sw-header-card {{
        background: {COLORS['surface']};
        border: 1px solid {COLORS['border']};
        border-radius: 14px;
        padding: 16px 20px;
        box-shadow: 0 1px 3px rgba(32, 35, 51, 0.04);
        margin-bottom: 14px;
    }}
    .sw-greeting {{
        font-size: 24px;
        font-weight: 600;
        color: {COLORS['text_primary']};
        margin: 0;
        line-height: 1.25;
        letter-spacing: -0.02em;
    }}
    .sw-subtitle {{
        font-size: 13px;
        font-weight: 400;
        color: {COLORS['text_secondary']};
        margin: 4px 0 0 0;
    }}
    .sw-date-pill {{
        display: inline-flex;
        align-items: center;
        gap: 6px;
        font-size: 12px;
        font-weight: 500;
        color: {COLORS['text_secondary']};
        background: {COLORS['page_bg']};
        border: 1px solid {COLORS['border']};
        border-radius: 999px;
        padding: 5px 11px;
        white-space: nowrap;
    }}

    /* Page title header */
    .sw-page-head {{
        display: flex;
        justify-content: space-between;
        align-items: flex-end;
        flex-wrap: wrap;
        gap: 10px;
        margin-bottom: 14px;
    }}
    .sw-page-title {{
        font-size: 22px;
        font-weight: 600;
        color: {COLORS['text_primary']};
        margin: 0;
        line-height: 1.25;
    }}
    .sw-page-desc {{
        font-size: 13px;
        color: {COLORS['text_secondary']};
        margin: 3px 0 0 0;
    }}

    /* Metric cards */
    .sw-metrics-grid {{
        display: grid;
        grid-template-columns: repeat(4, minmax(0, 1fr));
        gap: 14px;
        margin-bottom: 14px;
        align-items: stretch;
    }}
    .sw-metrics-grid-3 {{
        display: grid;
        grid-template-columns: repeat(3, minmax(0, 1fr));
        gap: 14px;
        margin-bottom: 14px;
        align-items: stretch;
    }}
    .sw-metric-card {{
        background: {COLORS['surface']};
        border: 1px solid {COLORS['border']};
        border-radius: 14px;
        padding: 16px 18px;
        box-shadow: 0 1px 3px rgba(32, 35, 51, 0.04);
        display: flex;
        flex-direction: column;
        justify-content: space-between;
        min-height: 132px;
        height: 100%;
        box-sizing: border-box;
    }}
    .sw-metric-top {{
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: 8px;
        margin-bottom: 8px;
    }}
    .sw-metric-label-row {{
        display: flex;
        align-items: center;
        gap: 8px;
    }}
    .sw-icon-pill {{
        width: 30px;
        height: 30px;
        border-radius: 9px;
        display: inline-flex;
        align-items: center;
        justify-content: center;
        font-size: 14px;
        flex-shrink: 0;
    }}
    .sw-card-title {{
        font-size: 13px;
        font-weight: 500;
        color: {COLORS['text_secondary']};
        margin: 0;
    }}
    .sw-metric-value {{
        font-size: 24px;
        font-weight: 600;
        color: {COLORS['text_primary']};
        font-variant-numeric: tabular-nums;
        letter-spacing: -0.02em;
        line-height: 1.2;
        margin: 2px 0 8px 0;
        word-break: break-word;
    }}
    .sw-trend {{
        display: inline-flex;
        align-items: center;
        gap: 5px;
        font-size: 12px;
        font-weight: 500;
        padding: 3px 8px;
        border-radius: 999px;
        width: fit-content;
    }}
    .sw-trend-pos {{
        color: #1D865B;
        background: {COLORS['positive_bg']};
    }}
    .sw-trend-neg {{
        color: #C43E4B;
        background: {COLORS['negative_bg']};
    }}
    .sw-trend-warn {{
        color: #B47911;
        background: {COLORS['warning_bg']};
    }}
    .sw-trend-neutral {{
        color: {COLORS['text_secondary']};
        background: {COLORS['page_bg']};
    }}

    /* Section titles inside cards */
    .sw-section-title {{
        font-size: 15px;
        font-weight: 600;
        color: {COLORS['text_primary']};
        margin: 0 0 2px 0;
    }}
    .sw-section-sub {{
        font-size: 12px;
        color: {COLORS['text_secondary']};
        margin: 0 0 10px 0;
    }}

    /* Category & status badges */
    .sw-badge {{
        display: inline-flex;
        align-items: center;
        gap: 6px;
        font-size: 12px;
        font-weight: 500;
        padding: 3px 9px;
        border-radius: 999px;
        white-space: nowrap;
    }}
    .sw-dot {{
        width: 8px;
        height: 8px;
        border-radius: 50%;
        display: inline-block;
        flex-shrink: 0;
    }}

    /* Clean HTML tables inside cards */
    .sw-table-wrap {{
        width: 100%;
        overflow-x: auto;
        -webkit-overflow-scrolling: touch;
    }}
    table.sw-table {{
        width: 100%;
        border-collapse: collapse;
        min-width: 520px;
    }}
    table.sw-table th {{
        text-align: left;
        font-size: 11px;
        font-weight: 600;
        text-transform: uppercase;
        letter-spacing: 0.04em;
        color: {COLORS['text_secondary']};
        padding: 8px 10px;
        border-bottom: 1px solid {COLORS['border']};
    }}
    table.sw-table td {{
        font-size: 13px;
        color: {COLORS['text_primary']};
        padding: 11px 10px;
        border-bottom: 1px solid #F1F3F8;
        vertical-align: middle;
    }}
    table.sw-table tr:last-child td {{
        border-bottom: none;
    }}
    table.sw-table tr:hover td {{
        background-color: #FAFBFD;
    }}
    .sw-amount-pos {{
        color: #1D865B;
        font-weight: 600;
        font-variant-numeric: tabular-nums;
        white-space: nowrap;
    }}
    .sw-amount-neg {{
        color: #C43E4B;
        font-weight: 600;
        font-variant-numeric: tabular-nums;
        white-space: nowrap;
    }}

    /* Legend list for donut chart */
    .sw-legend-row {{
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: 10px;
        padding: 6px 2px;
        border-bottom: 1px solid #F3F4F9;
        font-size: 12px;
    }}
    .sw-legend-row:last-child {{
        border-bottom: none;
    }}
    .sw-legend-left {{
        display: flex;
        align-items: center;
        gap: 8px;
        color: {COLORS['text_primary']};
        font-weight: 500;
    }}
    .sw-legend-val {{
        color: {COLORS['text_primary']};
        font-weight: 600;
        font-variant-numeric: tabular-nums;
        white-space: nowrap;
    }}

    /* Progress bar for budgets & goals */
    .sw-progress-track {{
        width: 100%;
        height: 8px;
        background: #EEF0F6;
        border-radius: 999px;
        overflow: hidden;
        margin: 8px 0 6px 0;
    }}
    .sw-progress-fill {{
        height: 100%;
        border-radius: 999px;
        transition: width 0.25s ease;
    }}

    /* Empty & alert states */
    .sw-empty-state {{
        text-align: center;
        padding: 26px 18px;
        background: #FAFBFD;
        border: 1px dashed #D8DCE9;
        border-radius: 12px;
        margin: 6px 0;
    }}
    .sw-empty-icon {{
        font-size: 24px;
        margin-bottom: 6px;
    }}
    .sw-empty-title {{
        font-size: 14px;
        font-weight: 600;
        color: {COLORS['text_primary']};
        margin: 0 0 4px 0;
    }}
    .sw-empty-desc {{
        font-size: 12px;
        color: {COLORS['text_secondary']};
        margin: 0;
        max-width: 420px;
        margin-inline: auto;
    }}

    .sw-demo-pill {{
        display: inline-flex;
        align-items: center;
        gap: 6px;
        background: {COLORS['warning_bg']};
        color: #9A670B;
        border: 1px solid #F7DFAC;
        border-radius: 999px;
        font-size: 11px;
        font-weight: 600;
        padding: 4px 10px;
    }}

    .sw-card-tile {{
        background: linear-gradient(135deg, #FFFFFF 0%, #F7F8FD 100%);
        border: 1px solid {COLORS['border']};
        border-radius: 14px;
        padding: 16px 18px;
        box-shadow: 0 1px 3px rgba(32, 35, 51, 0.04);
    }}

    /* Responsive breakpoints: Tablet (2-col) and Mobile (1-col) */
    @media (max-width: 1080px) {{
        .sw-metrics-grid {{
            grid-template-columns: repeat(2, minmax(0, 1fr));
        }}
        .sw-metrics-grid-3 {{
            grid-template-columns: repeat(2, minmax(0, 1fr));
        }}
        [data-testid="stMainBlockContainer"], .main .block-container {{
            padding: 16px 18px 28px 18px !important;
        }}
    }}

    @media (max-width: 640px) {{
        .sw-metrics-grid, .sw-metrics-grid-3 {{
            grid-template-columns: 1fr;
        }}
        [data-testid="stMainBlockContainer"], .main .block-container {{
            padding: 12px 12px 24px 12px !important;
        }}
        .sw-greeting {{
            font-size: 20px;
        }}
        .sw-metric-value {{
            font-size: 22px;
        }}
    }}
    </style>
    """
    st.markdown(clean_html(css), unsafe_allow_html=True)


# ---------------------------------------------------------------------------
# Reusable HTML Component Helpers
# ---------------------------------------------------------------------------


def clean_html(markup: str) -> str:
    """Strip indentation and blank lines so CommonMark never parses HTML as <pre><code>."""
    return "\n".join(line.strip() for line in markup.splitlines() if line.strip())


def card(key: str) -> Any:
    """Return a white bordered SpendWise card container."""
    return st.container(border=True, key=f"sw_card_{key}")


def render_html(markup: str) -> None:
    """Render normalized HTML safely without triggering Markdown code-block rules."""
    cleaned = clean_html(markup)
    if not cleaned:
        return
    if not cleaned.lstrip().startswith(("<div", "<p", "<h", "<table", "<ul", "<ol", "<section", "<style")):
        cleaned = f"<div>{cleaned}</div>"
    st.markdown(cleaned, unsafe_allow_html=True)


def esc(value: Any) -> str:
    """Safely HTML-escape any dynamic text before rendering in markup."""
    return html.escape("" if value is None else str(value), quote=True)


def render_page_header(title: str, subtitle: str, right_badge: str = "") -> None:
    """Render a consistent sub-page title and subtitle row."""
    badge_html = (
        f'<span class="sw-date-pill">{esc(right_badge)}</span>' if right_badge else ""
    )
    render_html(
        f"""
        <div class="sw-page-head">
            <div>
                <h2 class="sw-page-title">{esc(title)}</h2>
                <p class="sw-page-desc">{esc(subtitle)}</p>
            </div>
            {badge_html}
        </div>
        """
    )


def metric_card_html(
    title: str,
    value: str,
    icon: str,
    icon_bg: str,
    icon_color: str,
    trend_text: str,
    trend_tone: str = "neutral",
    sub_note: str = "",
) -> str:
    """Build a single metric card HTML block for responsive grid layout."""
    tone_class = {
        "positive": "sw-trend-pos",
        "negative": "sw-trend-neg",
        "warning": "sw-trend-warn",
        "neutral": "sw-trend-neutral",
    }.get(trend_tone, "sw-trend-neutral")

    sub_html = (
        f'<div style="font-size:11px;color:{COLORS["text_secondary"]};margin-top:6px;">{esc(sub_note)}</div>'
        if sub_note
        else ""
    )
    return clean_html(
        f"""
        <div class="sw-metric-card">
            <div>
                <div class="sw-metric-top">
                    <div class="sw-metric-label-row">
                        <span class="sw-icon-pill" style="background:{icon_bg};color:{icon_color};">{esc(icon)}</span>
                        <span class="sw-card-title">{esc(title)}</span>
                    </div>
                </div>
                <div class="sw-metric-value">{esc(value)}</div>
            </div>
            <div>
                <span class="sw-trend {tone_class}">{esc(trend_text)}</span>
                {sub_html}
            </div>
        </div>
        """
    )


def category_badge_html(category: str) -> str:
    """Render an accessible category badge with color dot, icon, and label."""
    meta = get_category_meta(category)
    return (
        f'<span class="sw-badge" style="background:{meta["bg"]};color:{COLORS["text_primary"]};">'
        f'<span class="sw-dot" style="background:{meta["color"]};"></span>'
        f'{esc(category)}'
        f"</span>"
    )


def type_badge_html(tx_type: str) -> str:
    """Render an Income/Expense pill using both icon, label, and color."""
    if str(tx_type).lower() == "income":
        return (
            f'<span class="sw-badge" style="background:{COLORS["positive_bg"]};color:#1D865B;">'
            "↗ Income</span>"
        )
    return (
        f'<span class="sw-badge" style="background:{COLORS["negative_bg"]};color:#C43E4B;">'
        "↙ Expense</span>"
    )


def status_badge_html(status: str) -> str:
    """Render a semantic status pill with descriptive icon + text."""
    styles_map = {
        "On track": (COLORS["positive_bg"], "#1D865B", "✓ On track"),
        "Near limit": (COLORS["warning_bg"], "#B47911", "⚠ Near limit"),
        "Over budget": (COLORS["negative_bg"], "#C43E4B", "! Over budget"),
        "Paid": (COLORS["positive_bg"], "#1D865B", "✓ Paid"),
        "Upcoming": (COLORS["primary_tint"], COLORS["primary"], "◷ Upcoming"),
        "Overdue": (COLORS["negative_bg"], "#C43E4B", "! Overdue"),
    }
    bg, fg, label = styles_map.get(status, (COLORS["page_bg"], COLORS["text_secondary"], esc(status)))
    return f'<span class="sw-badge" style="background:{bg};color:{fg};">{label}</span>'


def render_empty_state(title: str, description: str, icon: str = "📭") -> None:
    """Render a friendly, clean empty state card."""
    render_html(
        f"""
        <div class="sw-empty-state">
            <div class="sw-empty-icon">{esc(icon)}</div>
            <p class="sw-empty-title">{esc(title)}</p>
            <p class="sw-empty-desc">{esc(description)}</p>
        </div>
        """
    )


def apply_plotly_layout(fig: Any, height: int = 300, show_legend: bool = False) -> Any:
    """Apply consistent SpendWise typography, light background, and grid styling to Plotly figures."""
    fig.update_layout(
        height=height,
        margin=dict(l=8, r=8, t=12, b=10),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font=dict(family=FONT_STACK, size=12, color=COLORS["text_secondary"]),
        showlegend=show_legend,
        hoverlabel=dict(
            bgcolor=COLORS["surface"],
            bordercolor=COLORS["border"],
            font=dict(family=FONT_STACK, size=12, color=COLORS["text_primary"]),
        ),
    )
    fig.update_xaxes(
        showgrid=False,
        linecolor=COLORS["border"],
        tickfont=dict(size=11, color=COLORS["text_secondary"]),
    )
    fig.update_yaxes(
        gridcolor="#EFF1F6",
        zeroline=False,
        tickfont=dict(size=11, color=COLORS["text_secondary"]),
    )
    return fig
