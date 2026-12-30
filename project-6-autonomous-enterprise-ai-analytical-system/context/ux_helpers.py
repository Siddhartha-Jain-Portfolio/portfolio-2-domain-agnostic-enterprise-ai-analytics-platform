"""Business-user UX presentation helpers for Stage 3 (zero LLM / BigQuery calls).

Pure Python, independent of Streamlit so formatting, follow-up generation,
progressive starter questions, and plain-English validation summaries remain
unit-testable offline. Never alters P1-P5 business logic, SQL, or validation states.
"""

from __future__ import annotations

import html
import math
import re
from dataclasses import dataclass, field
from typing import Any, Literal, Mapping, Optional

FormatKind = Literal["currency", "percent", "weight_mt", "weight_kg", "count", "number", "year", "id", "text"]
ChartKind = Literal["none", "line", "bar"]


@dataclass(frozen=True)
class EnterpriseIntro:
    """Consistent 5-part plain-English business introduction for first-time users."""

    dataset_id: str
    display_name: str
    industry_label: str
    tagline: str
    what_it_does: str
    data_available: str
    questions_you_can_explore: str
    how_it_helps: str
    reporting_note: str


@dataclass(frozen=True)
class StarterQuestionItem:
    """Starter question tagged with its guided discovery stage."""

    stage_label: str
    question: str


@dataclass(frozen=True)
class ValidationSummaryView:
    """Plain-English validation summary preserving technical honesty without fake zeros."""

    headline: str
    tone: Literal["success", "warning", "error", "info"]
    plain_summary_lines: list[str] = field(default_factory=list)
    verified_items: list[str] = field(default_factory=list)
    review_items: list[str] = field(default_factory=list)
    unresolved_items: list[str] = field(default_factory=list)
    formal_p5_summary: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class ChartSuggestion:
    """Safe, deterministic chart suggestion for small tabular results."""

    kind: ChartKind
    title: str
    x_column: Optional[str] = None
    y_columns: list[str] = field(default_factory=list)
    caption: str = ""


@dataclass(frozen=True)
class FailureView:
    """Calm, user-facing failure explanation with safe retry guidance."""

    message: str
    can_retry: bool
    tone: Literal["info", "warning", "error"] = "warning"


ENTERPRISE_INTRODUCTIONS: dict[str, EnterpriseIntro] = {
    "nova_retail": EnterpriseIntro(
        dataset_id="nova_retail",
        display_name="Nova Retail",
        industry_label="Retail",
        tagline="Omnichannel retail sales across physical stores and e-commerce.",
        what_it_does=(
            "Nova Retail sells consumer merchandise in Electronics, Apparel, and Home Goods "
            "through both physical stores and an online e-commerce channel across four regions: "
            "North, South, East, and West."
        ),
        data_available=(
            "Covers stores, products, customers, vendors, orders, order items, returns, "
            "current stock positions, purchase orders, and approved KPI benchmark references "
            "(10 tables in total)."
        ),
        questions_you_can_explore=(
            "Sales and order volume by region, channel, category, or product; customer loyalty "
            "and return trends; current stock availability and replenishment needs; and vendor "
            "delivery performance."
        ),
        how_it_helps=(
            "Helps business users move quickly from high-level sales totals to regional, product, "
            "and return drivers — while clearly flagging where revenue definitions or snapshots "
            "require care."
        ),
        reporting_note=(
            "Currency: INR (₹) · Timezone: IST (Asia/Kolkata; timestamps stored in UTC) · "
            "Calendar: January–December · Inventory is a current snapshot as of 30 June 2026."
        ),
    ),
    "sidra_bank": EnterpriseIntro(
        dataset_id="sidra_bank",
        display_name="Sidra Bank",
        industry_label="Banking",
        tagline="Regional cooperative-style banking across five Uttar Pradesh districts.",
        what_it_does=(
            "Sidra Bank is a synthetic regional cooperative-style bank serving individuals, "
            "households, shopkeepers, and micro-entrepreneurs through five branches: Fatehpur, "
            "Bahraich, Siddharthnagar, Chitrakoot, and Balrampur. It offers basic zero-balance "
            "savings accounts alongside personal and small business loans."
        ),
        data_available=(
            "Covers branches, employees, customers, savings accounts, account transactions, "
            "loan applications, credit assessments, loans, repayments, expenses, capital funding "
            "sources, post-loan observations, and benchmark KPI references (12 operational tables "
            "plus benchmarks)."
        ),
        questions_you_can_explore=(
            "Customer adoption and deposit balances across branches, loan approvals and credit "
            "assessment routes, collected interest income, overdue loans and NPA ratios, "
            "operating expenses, and non-causal borrower satisfaction observations."
        ),
        how_it_helps=(
            "Helps reviewers understand inclusive banking growth, portfolio quality, and cash-basis "
            "sustainability — while keeping capital funding separate from revenue and running "
            "balances non-additive."
        ),
        reporting_note=(
            "Currency: INR (₹) · Timezone: IST (Asia/Kolkata) · Observation period: "
            "1 Jan 2022 – 30 Jun 2026 · Synthetic scenario (not a real RBI-licensed bank)."
        ),
    ),
    "sidra_packaging": EnterpriseIntro(
        dataset_id="sidra_packaging",
        display_name="Sidra Packaging Industries",
        industry_label="Manufacturing",
        tagline="Make-to-order corrugated cardboard box conversion manufacturer (sheet plant).",
        what_it_does=(
            "Sidra Packaging Industries buys pre-manufactured corrugated board sheets and converts "
            "them into custom cardboard boxes for small local, medium, and large commercial "
            "customers. It operates a customer-order-driven (make-to-order) plant with a practical "
            "capacity ceiling of 100 MT of finished output per month."
        ),
        data_available=(
            "Covers suppliers, raw materials, employees, customers, box catalogue, procurement, "
            "raw/sample inventory and dated adjustments, customer orders and line items, production "
            "runs, material usage, quality inspections, dispatches/invoices, payments, expenses, "
            "monthly environmental readings, capital/financing events, and KPI benchmarks (19 tables)."
        ),
        questions_you_can_explore=(
            "Order demand versus dispatch and billed revenue, box output versus monthly tonnage "
            "(MT) capacity utilisation, raw-material stock and supplier quality, defect/rework rates, "
            "cash collections and receivables, operating cash flow, and electricity, water, and scrap recycling."
        ),
        how_it_helps=(
            "Helps owners and analysts connect commercial orders, factory execution, cash flow, and "
            "resource efficiency without mixing box counts with tonnage, or ordered value with billed revenue."
        ),
        reporting_note=(
            "Currency: INR (₹) · Observation period: 1 Jan 2022 – 30 Jun 2026 (54 months; "
            "2026 H1 is a 6-month partial year) · Capacity ceiling: 100 MT/month."
        ),
    ),
}

PROGRESSIVE_STARTER_QUESTIONS: dict[str, list[StarterQuestionItem]] = {
    "nova_retail": [
        StarterQuestionItem(
            "1. Understand the business",
            "What currency, timezone, and fiscal calendar does Nova Retail use for reporting?",
        ),
        StarterQuestionItem(
            "2. Overall data",
            "How many fulfilled orders did each region have during the first half of 2025?",
        ),
        StarterQuestionItem(
            "3. Key business areas",
            "Which product categories generated the highest revenue in the South region in H1 2025?",
        ),
        StarterQuestionItem(
            "4. KPI & analysis",
            "Which five products generated the highest sales revenue in H1 2025?",
        ),
    ],
    "sidra_bank": [
        StarterQuestionItem(
            "1. Understand the business",
            "What benchmark KPIs and caveats are documented for Sidra Bank?",
        ),
        StarterQuestionItem(
            "2. Overall data",
            "How many savings accounts and total active loans exist per branch?",
        ),
        StarterQuestionItem(
            "3. Key business areas",
            "What is the total collected loan interest income across all branches?",
        ),
        StarterQuestionItem(
            "4. KPI & analysis",
            "What is the current Gross NPA Ratio and how many borrowers are in default?",
        ),
    ],
    "sidra_packaging": [
        StarterQuestionItem(
            "1. Understand the business",
            "What is the current usable raw-material stock balance after procurement, usage, and adjustments?",
        ),
        StarterQuestionItem(
            "2. Overall data",
            "How do customer orders and dispatch quantities compare by customer tier in FY 2025?",
        ),
        StarterQuestionItem(
            "3. Key business areas",
            "What was the monthly finished-box output (MT) and capacity utilisation against 100 MT/month?",
        ),
        StarterQuestionItem(
            "4. KPI & analysis",
            "What are the billed revenue, operating cash flow, and closing cash balance across 2022-2026 H1?",
        ),
    ],
}

# Plain-list view preserved for existing callers and tests (4 questions per enterprise).
ENTERPRISE_STARTER_QUESTIONS: dict[str, list[str]] = {
    ds: [item.question for item in items]
    for ds, items in PROGRESSIVE_STARTER_QUESTIONS.items()
}


def get_enterprise_intro(dataset_id: str, display_name: str, industry_label: str = "") -> EnterpriseIntro:
    """Return a consistent 5-part introduction, with a neutral fallback for new enterprises."""
    if dataset_id in ENTERPRISE_INTRODUCTIONS:
        return ENTERPRISE_INTRODUCTIONS[dataset_id]
    return EnterpriseIntro(
        dataset_id=dataset_id,
        display_name=display_name,
        industry_label=industry_label or "Enterprise",
        tagline=f"Connected analytical workspace for {display_name}.",
        what_it_does=f"Provides structured business data and documentation for {display_name}.",
        data_available="Explore the database table guide below to see available tables and fields.",
        questions_you_can_explore="Ask plain-English questions about totals, breakdowns, trends, and documented rules.",
        how_it_helps="Turns operational data into readable business answers while keeping assumptions and caveats visible.",
        reporting_note="Check the enterprise documentation for currency, timezone, and observation period conventions.",
    )


def get_starter_items(dataset_id: str) -> list[StarterQuestionItem]:
    """Return the progressive 4-question starter list for the selected enterprise."""
    if dataset_id in PROGRESSIVE_STARTER_QUESTIONS:
        return list(PROGRESSIVE_STARTER_QUESTIONS[dataset_id])
    return [
        StarterQuestionItem("1. Understand the business", "What are the main tables and documented KPIs in this enterprise?"),
        StarterQuestionItem("2. Overall data", "What benchmark KPIs and caveats are available?"),
    ]


# ---------------------------------------------------------------------------
# Number, currency, percentage, and unit formatting
# ---------------------------------------------------------------------------

_ID_COL_RE = re.compile(r"(^|_)(id|key|code|ref|reference|phone|number|no|num|zip|pin)$", re.IGNORECASE)
_YEAR_COL_RE = re.compile(r"(^|_)(year|fy)$", re.IGNORECASE)
_DATE_COL_RE = re.compile(r"(date|month|period|quarter|timestamp|created_at|updated_at)$", re.IGNORECASE)
_PERCENT_COL_RE = re.compile(
    r"(^|_)(pct|percent|percentage|ratio|rate|share|margin|utili[sz]ation|npa_ratio)(_|$)",
    re.IGNORECASE,
)
_WEIGHT_MT_RE = re.compile(r"(_mt$|^mt$|tonnes|tonnage|output_mt)", re.IGNORECASE)
_WEIGHT_KG_RE = re.compile(r"(_kg$|weight_kg|scrap_.*_kg)", re.IGNORECASE)
_COUNT_COL_RE = re.compile(
    r"(^count$|_count$|^num_|_qty$|_quantity$|^quantity$|orders$|customers$|accounts$|loans$|"
    r"borrowers$|employees$|boxes$|units$|rows$|installments$|days$|dpd)",
    re.IGNORECASE,
)
_CURRENCY_COL_RE = re.compile(
    r"(revenue|sales|amount|cost|price|value|income|expense|salary|refund|discount|"
    r"balance|principal|interest|cash|billed|paid|subtotal|emi|capex|tax|fee|profit|loss|"
    r"recovery|outstanding|gross|net)",
    re.IGNORECASE,
)


def detect_column_format_kind(column_name: str, *, unit_hint: Optional[str] = None) -> FormatKind:
    """Classify a column's display formatting kind conservatively (never adds commas/₹ to IDs or years)."""
    col = (column_name or "").strip()
    low = col.lower()
    if unit_hint:
        u = unit_hint.upper()
        if u == "CURRENCY":
            return "currency"
        if u == "PERCENT":
            return "percent"
        if u == "MT":
            return "weight_mt"
    if _ID_COL_RE.search(low):
        return "id"
    if _YEAR_COL_RE.search(low):
        return "year"
    if _DATE_COL_RE.search(low):
        return "text"
    if _PERCENT_COL_RE.search(low) and not any(
        ex in low
        for ex in (
            "interest_component",
            "interest_paid",
            "unpaid_interest",
            "interest_expense",
            "interest_income",
            "emi_to_income",
            "dscr",
        )
    ):
        return "percent"
    if _WEIGHT_MT_RE.search(low):
        return "weight_mt"
    if _WEIGHT_KG_RE.search(low):
        return "weight_kg"
    if _COUNT_COL_RE.search(low):
        return "count"
    if any(ex in low for ex in ("emi_to_income", "dscr")) or low.endswith("_ratio"):
        return "number"
    if _CURRENCY_COL_RE.search(low) and not low.endswith(("_flag", "_status", "_rate", "_pct")):
        return "currency"
    return "number"


def _to_finite_float(val: Any) -> Optional[float]:
    if isinstance(val, bool) or val is None:
        return None
    try:
        num = float(val)
    except (TypeError, ValueError):
        return None
    return num if math.isfinite(num) else None


def format_business_value(column_name: str, value: Any, *, currency_symbol: str = "₹") -> str:
    """Format a single value cleanly for business-user readability."""
    if value is None:
        return "—"
    if isinstance(value, bool):
        return "Yes" if value else "No"
    kind = detect_column_format_kind(column_name)
    if kind in ("id", "text"):
        return str(value)
    num = _to_finite_float(value)
    if num is None:
        return str(value)
    if kind == "year":
        return str(int(num)) if num.is_integer() else str(value)
    if kind == "currency":
        sign = "-" if num < 0 else ""
        return f"{sign}{currency_symbol}{abs(num):,.2f}"
    if kind == "percent":
        # Display raw decimal ratios like 0.145 only if column is explicitly named ratio/emi_to_income?
        # Keep existing scale honest (never multiply blindly by 100!).
        return f"{num:,.2f}%"
    if kind == "weight_mt":
        return f"{num:,.2f} MT"
    if kind == "weight_kg":
        return f"{num:,.2f} kg"
    if kind == "count":
        return f"{int(round(num)):,}" if abs(num - round(num)) < 1e-6 else f"{num:,.2f}"
    return f"{int(num):,}" if num.is_integer() else f"{num:,.2f}"


def format_rows_for_display(
    rows: list[dict[str, Any]],
    *,
    currency_symbol: str = "₹",
) -> list[dict[str, Any]]:
    """Return a display-formatted copy of result rows (leaves original numeric rows untouched)."""
    formatted: list[dict[str, Any]] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        formatted.append(
            {
                col: format_business_value(col, val, currency_symbol=currency_symbol)
                for col, val in row.items()
            }
        )
    return formatted


def extract_key_metric_cards(
    rows: list[dict[str, Any]],
    *,
    max_cards: int = 4,
    currency_symbol: str = "₹",
) -> list[tuple[str, str]]:
    """Extract clean (label, formatted_value) KPI cards for single-row scalar results."""
    if len(rows) != 1 or not isinstance(rows[0], dict):
        return []
    cards: list[tuple[str, str]] = []
    for col, val in rows[0].items():
        if _to_finite_float(val) is None:
            continue
        kind = detect_column_format_kind(col)
        if kind in ("id", "year", "text"):
            continue
        label = col.replace("_", " ").strip().title()
        cards.append((label, format_business_value(col, val, currency_symbol=currency_symbol)))
        if len(cards) >= max_cards:
            break
    return cards


def infer_reporting_basis(
    dataset_id: str,
    question: str,
    *,
    executed_sql: Optional[str] = None,
    has_rows: bool = False,
) -> str:
    """Summarize visible reporting period & calculation basis from question/enterprise context."""
    parts: list[str] = ["Currency: INR (₹)"]
    q_low = (question or "").lower()
    if dataset_id == "nova_retail":
        parts.append("Timezone: IST (Asia/Kolkata)")
        if "gross" in (executed_sql or "").lower():
            parts.append("Measure: orders.gross_amount (order header after returns)")
        elif "line_net_total" in (executed_sql or "").lower():
            parts.append("Measure: order_items.line_net_total (original order line history)")
        elif "net_amount" in (executed_sql or "").lower():
            parts.append("Measure: orders.net_amount (net sales + tax after returns)")
        if "inventory" in q_low or "stock" in q_low:
            parts.append("Snapshot as of 30 Jun 2026")
    elif dataset_id == "sidra_bank":
        parts.append("Observation window: 2022-01-01 to 2026-06-30")
        if "interest" in q_low and "savings" not in q_low:
            parts.append("Cash-basis interest recognition")
        if "balance" in q_low or "deposit" in q_low:
            parts.append("Non-additive running balances carried forward per account")
    elif dataset_id == "sidra_packaging":
        parts.append("Observation window: 2022-01-01 to 2026-06-30 (2026 H1 = 6 months)")
        if "billed" in q_low or "revenue" in q_low:
            parts.append("Revenue: dispatch-level billed invoices")
        if "mt" in q_low or "capacity" in q_low:
            parts.append("Capacity ceiling: 100 MT/month finished output")
    if not has_rows and not executed_sql:
        parts.append("Based on enterprise documentation")
    return " · ".join(parts)


# ---------------------------------------------------------------------------
# Lightweight deterministic chart suggestion
# ---------------------------------------------------------------------------

def suggest_chart(rows: list[dict[str, Any]], question: str = "") -> ChartSuggestion:
    """Suggest a safe line or bar chart for small tabular results (never charts IDs or single rows)."""
    if not rows or len(rows) < 2 or len(rows) > 60 or not isinstance(rows[0], dict):
        return ChartSuggestion(kind="none", title="")
    columns = list(rows[0].keys())
    time_cols = [c for c in columns if re.search(r"(month|date|quarter|year|period)", c, re.IGNORECASE)]
    numeric_cols = [
        c
        for c in columns
        if detect_column_format_kind(c) not in ("id", "year", "text")
        and any(_to_finite_float(r.get(c)) is not None for r in rows)
    ]
    cat_cols = [
        c
        for c in columns
        if c not in numeric_cols and c not in time_cols and not _ID_COL_RE.search(c)
    ]
    if not numeric_cols:
        return ChartSuggestion(kind="none", title="")
    y_cols = numeric_cols[:2]
    y_label = " & ".join(c.replace("_", " ").title() for c in y_cols)
    if time_cols:
        x_col = time_cols[0]
        return ChartSuggestion(
            kind="line",
            title=f"{y_label} over {x_col.replace('_', ' ').title()}",
            x_column=x_col,
            y_columns=y_cols,
            caption="Time-series view derived directly from returned query rows.",
        )
    if cat_cols and len(rows) <= 20:
        x_col = cat_cols[0]
        return ChartSuggestion(
            kind="bar",
            title=f"{y_label} by {x_col.replace('_', ' ').title()}",
            x_column=x_col,
            y_columns=y_cols,
            caption="Comparison view derived directly from returned query rows.",
        )
    return ChartSuggestion(kind="none", title="")


# ---------------------------------------------------------------------------
# Deterministic follow-up question suggestions (zero LLM / zero BigQuery calls)
# ---------------------------------------------------------------------------

def generate_follow_up_questions(
    dataset_id: str,
    question: str,
    *,
    rows: Optional[list[dict[str, Any]]] = None,
    intent: str = "analytical",
    existing_follow_ups: Optional[list[str]] = None,
    limit: int = 3,
) -> list[str]:
    """Generate concise, enterprise-relevant next questions without LLM or BigQuery calls."""
    suggestions: list[str] = []
    seen: set[str] = {re.sub(r"\s+", " ", (question or "").strip().lower())}

    def _add(item: str) -> None:
        cleaned = (item or "").strip()
        norm = re.sub(r"\s+", " ", cleaned.lower())
        if cleaned and norm not in seen and len(suggestions) < limit:
            seen.add(norm)
            suggestions.append(cleaned)

    for ex in existing_follow_ups or []:
        _add(ex)

    q_low = (question or "").lower()
    row_list = rows or []
    cols_low = {c.lower() for c in (row_list[0].keys() if row_list and isinstance(row_list[0], dict) else [])}

    # Empty result -> help recover safely without unsupported capabilities
    if intent == "analytical" and row_list == [] and existing_follow_ups is None:
        _add("What time period is covered in this enterprise dataset?")
        _add("Show the same measure without date or status filters.")
        return suggestions

    if dataset_id == "nova_retail":
        if intent == "knowledge":
            _add("How many fulfilled orders did each region have during the first half of 2025?")
            _add("Which product categories generated the highest revenue in the South region in H1 2025?")
            _add("How are orders, order items, and returns related in Nova Retail?")
        elif "region" in cols_low or "region" in q_low:
            _add("Which product categories led revenue inside each region in H1 2025?")
            _add("How did monthly sales performance change across the observation period?")
            _add("What is the return ticket count by return reason?")
        elif "product" in q_low or "category" in q_low or "category" in cols_low:
            _add("How do return requests compare across product categories?")
            _add("Which stores or channels contributed the most to fulfilled orders?")
            _add("What is the current available stock for items near their reorder point?")
        else:
            _add("Break this down by region and selling channel.")
            _add("How did sales performance change month by month?")
            _add("What are the top five products by line net value in H1 2025?")

    elif dataset_id == "sidra_bank":
        if intent == "knowledge":
            _add("How many savings accounts and total active loans exist per branch?")
            _add("What is the total collected loan interest income across all branches?")
            _add("What is the current Gross NPA Ratio and how many borrowers are in default?")
        elif "npa" in q_low or "default" in q_low or "dpd" in q_low:
            _add("How do NPA loans compare across the five branches?")
            _add("Compare asset classification counts between Personal and Small Business loans.")
            _add("What is the total overdue uncollected interest across missed installments?")
        elif "branch" in cols_low or "branch" in q_low:
            _add("How did total savings deposit balances change month by month?")
            _add("Compare total disbursed principal and ending outstanding principal by loan type.")
            _add("What are the operating expenses by category across branches?")
        else:
            _add("Break this down by branch and loan type.")
            _add("How did total deposit balances change over time?")
            _add("What is the average satisfaction score recorded in loan outcomes?")

    elif dataset_id == "sidra_packaging":
        if intent == "knowledge":
            _add("What was the monthly finished-box output (MT) and capacity utilisation against 100 MT/month?")
            _add("How do customer orders and dispatch quantities compare by customer tier in FY 2025?")
            _add("What are the billed revenue, operating cash flow, and closing cash balance across 2022-2026 H1?")
        elif "capacity" in q_low or "mt" in q_low or "production" in q_low:
            _add("How do electricity (kWh) and freshwater use trend per MT of finished output?")
            _add("What are the accepted, rejected, and pending rework box quantities by year?")
            _add("Which customer tiers drove the highest dispatched boxes in FY 2025?")
        elif "revenue" in q_low or "cash" in q_low or "payment" in q_low:
            _add("Compare customer order value against dispatched billed revenue by year.")
            _add("How do customer payments split across ADVANCE, PARTIAL, and FINAL_SETTLEMENT?")
            _add("What is the total SCRAP_RECOVERY credit compared against operating expenses?")
        else:
            _add("Break this down by customer tier (SMALL_LOCAL, MEDIUM, LARGE_COMMERCIAL).")
            _add("How did monthly billed revenue trend across 2022-2026 H1?")
            _add("What is the scrap recycled percentage compared against scrap generated?")

    else:
        _add("Break this result down by the main business category or period.")
        _add("What documented KPIs and caveats apply to this dataset?")

    return suggestions


# ---------------------------------------------------------------------------
# Plain-English DQF / RV / Validation Findings Translator (no fake zeros!)
# ---------------------------------------------------------------------------

def format_validation_summary_for_business(view: Mapping[str, Any]) -> ValidationSummaryView:
    """Translate technical validation payloads into 3 honest business-facing buckets.

    Strictly preserves 'Unavailable' whenever P5 DQF, RV, or confidence values are None.
    Never invents zeros or fabricated confidence scores.
    """
    verified: list[str] = []
    review: list[str] = []
    unresolved: list[str] = []

    val = view.get("validation") if isinstance(view.get("validation"), Mapping) else {}
    formal_applicable = bool(view.get("formal_p5_applicable", False))
    release_state = str(val.get("release_state") or "HELD_UNRESOLVED")
    dqf_str = str(val.get("dqf_count") or "Unavailable")
    rv_str = str(val.get("rv_count") or "Unavailable")
    conf_str = str(val.get("confidence_score") or "Unavailable")
    corr_str = str(val.get("correction_status") or "Unavailable")

    formal_summary = {
        "Formal P5 Release State": release_state if formal_applicable else "Not applicable (ad-hoc query — no pre-approved MQ2 benchmark)",
        "DQF Count": dqf_str,
        "RV Count": rv_str,
        "Confidence Score": conf_str,
        "Correction Status": corr_str,
    }

    # Layer 1 — Deterministic ad-hoc checks
    ad_hoc = view.get("ad_hoc_validation")
    if isinstance(ad_hoc, Mapping):
        for chk in ad_hoc.get("checks") or []:
            if not isinstance(chk, Mapping):
                continue
            status = str(chk.get("status") or "").upper()
            label = str(chk.get("label") or chk.get("check_id") or "Check")
            summary = str(chk.get("summary") or "")
            line = f"{label}: {summary}" if summary else label
            if status == "PASS":
                verified.append(line)
            elif status == "WARN":
                review.append(line)
            elif status == "FAIL":
                unresolved.append(line)

    # Enterprise business-rule alignment
    ra = view.get("rule_alignment")
    if isinstance(ra, Mapping):
        ra_state = str(ra.get("overall_state") or "")
        if ra_state == "RULE_ALIGNED":
            verified.append("Enterprise business rules: matched the executed SQL.")
        elif ra_state == "RULE_MISMATCH":
            unresolved.append("Enterprise business rules: one or more mandatory rules did not match the executed SQL.")
        elif ra_state == "RULE_UNVERIFIED":
            review.append("Enterprise business rules: could not be fully verified automatically (prose-only, missing, or incomplete rule coverage).")
        for finding in ra.get("findings") or []:
            if not isinstance(finding, Mapping):
                continue
            fst = str(finding.get("status") or "")
            rid = str(finding.get("rule_id") or "Rule")
            msg = str(finding.get("message") or "")
            if fst == "RULE_MISMATCH":
                unresolved.append(f"{rid}: {msg}")
            elif fst == "RULE_UNVERIFIED":
                review.append(f"{rid}: {msg}")

    # Formal P5 release state (honest — never fabricate 0/100%!)
    if formal_applicable:
        if release_state == "RELEASE_VERIFIED":
            verified.append(f"Formal benchmark verification: RELEASE_VERIFIED (Confidence: {conf_str}).")
        else:
            unresolved.append(
                f"Formal benchmark verification: {release_state} (DQF: {dqf_str}, RV: {rv_str}, Confidence: {conf_str})."
            )
    else:
        review.append(
            "Formal benchmark check (DQF/RV): Not applicable for ad-hoc questions without a pre-approved benchmark "
            "(scores remain Unavailable — not treated as zero issues)."
        )

    # Advisory review status (Layer 2)
    adv = view.get("advisory_review")
    if isinstance(adv, Mapping):
        astat = str(adv.get("alignment_status") or "")
        if astat == "ALIGNED":
            verified.append("AI advisory review: consistent with the returned data.")
        elif astat == "CONCERNS_FOUND":
            unresolved.append("AI advisory review: raised concerns that warrant manual review.")
        elif astat == "INCONCLUSIVE":
            review.append("AI advisory review: inconclusive.")
        for c in adv.get("concerns") or []:
            unresolved.append(f"Review note: {c}")

    # Errors
    for err in view.get("errors") or []:
        if isinstance(err, Mapping):
            unresolved.append(f"[{err.get('stage', 'System')}] {err.get('message', '')}")

    # Concise plain-English reliability lines for business users (zero technical jargon)
    exec_meta = view.get("execution_meta") if isinstance(view.get("execution_meta"), Mapping) else {}
    p4_status = str(exec_meta.get("p4_status") or "Not Started")
    gen_line = (
        "Answer generated: Yes — query completed successfully."
        if p4_status == "Completed"
        else "Answer generated: No — execution did not complete."
    )
    checks_line = (
        f"Checks completed: {len(verified)} passed"
        + (f", {len(review)} note(s) to keep in mind" if review else "")
        + (f", {len(unresolved)} issue(s) flagged" if unresolved else "")
        + "."
    )
    review_line = (
        "Further review needed: Yes — see flagged items in technical details."
        if unresolved
        else (
            "Further review needed: Optional — ad-hoc results are not formally benchmarked."
            if not formal_applicable
            else "Further review needed: No."
        )
    )
    plain_lines = [gen_line, checks_line, review_line]

    if unresolved:
        return ValidationSummaryView(
            headline="Attention needed — please review the flagged notes below.",
            tone="error",
            plain_summary_lines=plain_lines,
            verified_items=verified,
            review_items=review,
            unresolved_items=unresolved,
            formal_p5_summary=formal_summary,
        )
    if review:
        return ValidationSummaryView(
            headline="Result ready — some notes or limitations apply.",
            tone="warning",
            plain_summary_lines=plain_lines,
            verified_items=verified,
            review_items=review,
            unresolved_items=unresolved,
            formal_p5_summary=formal_summary,
        )
    return ValidationSummaryView(
        headline="Result ready — all executed checks passed.",
        tone="success",
        plain_summary_lines=plain_lines,
        verified_items=verified,
        review_items=review,
        unresolved_items=unresolved,
        formal_p5_summary=formal_summary,
    )


_ACRONYM_MAP: dict[str, str] = {
    "id": "ID",
    "kpi": "KPI",
    "kpis": "KPIs",
    "npa": "NPA",
    "mt": "MT",
    "kg": "kg",
    "kwh": "kWh",
    "inr": "INR",
    "fy": "FY",
    "h1": "H1",
    "h2": "H2",
    "q1": "Q1",
    "q2": "Q2",
    "q3": "Q3",
    "q4": "Q4",
    "emi": "EMI",
    "dpd": "DPD",
    "qc": "QC",
    "po": "PO",
    "sku": "SKU",
    "pct": "%",
    "avg": "Average",
    "txn": "Transaction",
    "num": "Number",
    "yoy": "YoY",
    "mom": "MoM",
    "aov": "AOV",
    "cibil": "CIBIL",
    "sma": "SMA",
}

_INTERNAL_CAVEAT_RE = re.compile(
    r"(ai[- ]assisted|advisory review|inconclusive|rule_unverified|formal p5|"
    r"dqf|rv\b|confidence score|deterministic check|mq2|some checks raised notes|"
    r"p4 execution|not formally benchmarked|release_verified|held_unresolved)",
    re.IGNORECASE,
)


def humanize_column_name(column_name: str) -> str:
    """Convert raw snake_case column names into readable business labels."""
    raw = (column_name or "").strip()
    if not raw:
        return ""
    tokens = [t for t in raw.split("_") if t]
    out: list[str] = []
    for tok in tokens:
        low = tok.lower()
        if low in _ACRONYM_MAP:
            out.append(_ACRONYM_MAP[low])
        else:
            out.append(tok.capitalize())
    label = " ".join(out)
    label = label.replace(" %", " (%)").replace(" MT", " (MT)").replace(" kg", " (kg)").replace(" kWh", " (kWh)")
    return label.strip()


def format_table_for_business(
    rows: list[dict[str, Any]],
    *,
    currency_symbol: str = "₹",
) -> list[dict[str, Any]]:
    """Return display rows with human-readable column names and formatted values (non-mutating)."""
    formatted: list[dict[str, Any]] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        formatted.append(
            {
                humanize_column_name(col): format_business_value(col, val, currency_symbol=currency_symbol)
                for col, val in row.items()
            }
        )
    return formatted


def extract_business_caveats(raw_caveats: list[str], *, usability_status: Optional[str] = None) -> list[str]:
    """Filter out internal technical diagnostics, keeping only genuine business caveats."""
    kept: list[str] = []
    seen: set[str] = set()
    for c in raw_caveats or []:
        txt = (c or "").strip()
        if not txt or _INTERNAL_CAVEAT_RE.search(txt):
            continue
        norm = txt.lower()
        if norm not in seen:
            seen.add(norm)
            kept.append(txt)
    if usability_status == "ANSWERED_WITH_CONCERNS" and not kept:
        kept.append("Please review these figures carefully against the underlying calculation note.")
    return kept


def classify_failure_for_business(raw_error: str, *, live_mode: bool) -> FailureView:
    """Return a calm, plain-English failure message and whether one-click retry makes sense."""
    if not live_mode:
        return FailureView(
            message=(
                "Live data queries are currently turned off. Enable **Live Mode** in the sidebar "
                "to run this question against the database, or ask about available data and reporting definitions."
            ),
            can_retry=False,
            tone="info",
        )
    low = (raw_error or "").lower()
    if any(tok in low for tok in ("unsupported_by_data", "data_unavailable")):
        return FailureView(
            message=(
                "The requested information is not available in the connected data or approved business documentation. "
                "Try asking a different question about the available records, or check the **Explore Data** tab to see what is tracked."
            ),
            can_retry=False,
            tone="info",
        )
    if any(tok in low for tok in ("503", "unavailable", "high demand", "timeout", "timed out", "connection", "eof")):
        return FailureView(
            message=(
                "The analytics assistant is temporarily busy right now. Your previous conversation is preserved — "
                "you can try this question again in a moment."
            ),
            can_retry=True,
            tone="warning",
        )
    if any(tok in low for tok in ("quota", "429", "rate limit")):
        return FailureView(
            message=(
                "The temporary usage limit has been reached. Please wait a short while before trying again."
            ),
            can_retry=True,
            tone="warning",
        )
    if any(
        tok in low
        for tok in (
            "public live queries are currently paused",
            "daily shared live-question limit",
            "daily ai request allowance",
            "gemini usage guard unavailable",
            "per-minute limit",
            "token limit",
        )
    ):
        return FailureView(
            message=raw_error,
            can_retry=False,
            tone="info" if "paused" in low or "allowance" in low or "daily" in low else "warning",
        )
    if any(
        tok in low
        for tok in (
            "daily analytics allowance",
            "remaining daily budget",
            "budget_exhausted",
            "insufficient_budget",
        )
    ):
        return FailureView(
            message=(
                "The shared daily analytics allowance has been reached for today. "
                "New database queries are paused until the daily reset at 00:00 UTC. "
                "You can still ask questions about company documentation, definitions, and tables."
            ),
            can_retry=False,
            tone="info",
        )
    if "daily budget check failed safely" in low:
        return FailureView(
            message=(
                "The analytics safety check is temporarily unavailable, so this query was paused "
                "before running. Please try again later or contact the workspace administrator."
            ),
            can_retry=False,
            tone="warning",
        )
    if any(tok in low for tok in ("max_bytes_billed", "exceeds", "safety limit")):
        return FailureView(
            message=(
                "This question would scan more data than the current safety limit allows. "
                "Try narrowing the time period or adding a specific filter."
            ),
            can_retry=False,
            tone="warning",
        )
    if any(tok in low for tok in ("api_key", "credential", "unauthenticated")):
        return FailureView(
            message="The required connection settings are not configured right now. Please contact the workspace administrator.",
            can_retry=False,
            tone="error",
        )
    return FailureView(
        message="This question could not be completed just now. Try rephrasing it slightly, or try again below.",
        can_retry=True,
        tone="warning",
    )


_EMBEDDED_FOLLOWUP_HEADING_RE = re.compile(
    r"(?:^|\n)\s*(?:#{1,4}\s*|\*\*)?(?:\d+\.\s*)?(?:suggested\s+)?follow[- ]?up\s+(?:questions?|checks?|steps?)(?:\s*:)?\s*(?:\*\*)?\s*(?:\n|$)",
    re.IGNORECASE,
)


def strip_embedded_follow_ups(markdown_text: str) -> str:
    """Remove any embedded Follow-Up Questions section from main answer text.

    Ensures follow-up questions ALWAYS appear strictly at the end of the full answer
    (after observations, chart/table, caveats, and reporting basis).
    """
    text = (markdown_text or "").strip()
    if not text:
        return ""
    m = _EMBEDDED_FOLLOWUP_HEADING_RE.search(text)
    if not m:
        return text
    return text[: m.start()].rstrip()


def _is_additive_column(column_name: str) -> bool:
    low = (column_name or "").lower()
    if detect_column_format_kind(column_name) in ("id", "year", "text", "percent"):
        return False
    if any(tok in low for tok in ("ratio", "rate", "pct", "percent", "share", "margin", "avg", "average", "mean", "balance_after", "dpd", "score", "price", "cost_per")):
        return False
    return True


def compute_verified_column_totals(rows: list[dict[str, Any]]) -> dict[str, dict[str, str]]:
    """Compute exact Decimal sums for additive numeric columns across ALL returned rows.

    Prevents LLM prose arithmetic errors when summarizing grouped SQL output.
    Returns ``{column_name: {"raw": "351856000.00", "formatted": "₹351,856,000.00"}}``.
    """
    from decimal import Decimal, InvalidOperation

    if not rows or not isinstance(rows[0], dict):
        return {}
    totals: dict[str, dict[str, str]] = {}
    for col in rows[0].keys():
        if not _is_additive_column(col):
            continue
        acc = Decimal("0")
        has_num = False
        for r in rows:
            val = r.get(col) if isinstance(r, dict) else None
            if val is None or isinstance(val, bool):
                continue
            try:
                dec = Decimal(str(val))
            except (InvalidOperation, ValueError):
                has_num = False
                break
            if not dec.is_finite():
                has_num = False
                break
            acc += dec
            has_num = True
        if has_num:
            totals[col] = {
                "raw": str(acc),
                "formatted": format_business_value(col, float(acc)),
            }
    return totals


def summarize_rows_plain_english(rows: list[dict[str, Any]], question: str = "") -> str:
    """Generate a concise, strictly data-grounded natural-language explanation of rows.

    Used whenever an AI narrative is unavailable or blank so business users never see
    a bare table without an explanation. Zero LLM calls and zero invented conclusions.
    """
    if not rows or not isinstance(rows[0], dict):
        return ""
    cols = list(rows[0].keys())
    numeric_cols = [
        c
        for c in cols
        if detect_column_format_kind(c) not in ("id", "year", "text")
        and any(_to_finite_float(r.get(c)) is not None for r in rows)
    ]
    time_cols = [c for c in cols if re.search(r"(month|date|quarter|year|period)", c, re.IGNORECASE)]
    cat_cols = [
        c
        for c in cols
        if c not in numeric_cols and c not in time_cols and not _ID_COL_RE.search(c)
    ]

    # 1. Single-row scalar summary
    if len(rows) == 1 and numeric_cols:
        pairs = [
            f"**{humanize_column_name(c)}**: **{format_business_value(c, rows[0].get(c))}**"
            for c in numeric_cols[:3]
            if rows[0].get(c) is not None
        ]
        if pairs:
            return "The result shows " + ", ".join(pairs) + "."
        return "A single summary row was returned, with no populated numeric values."

    # 2. Time-series summary
    if len(rows) >= 2 and time_cols and numeric_cols:
        t_col = time_cols[0]
        m_col = numeric_cols[0]
        t_vals = [str(r.get(t_col)) for r in rows if r.get(t_col) is not None]
        scored = [
            (str(r.get(t_col)), _to_finite_float(r.get(m_col)))
            for r in rows
            if r.get(t_col) is not None and _to_finite_float(r.get(m_col)) is not None
        ]
        if t_vals and scored:
            peak_t, peak_v = max(scored, key=lambda x: x[1] if x[1] is not None else float("-inf"))
            low_t, low_v = min(scored, key=lambda x: x[1] if x[1] is not None else float("inf"))
            m_lbl = humanize_column_name(m_col)
            return (
                f"Across **{len(rows)}** periods ({t_vals[0]} to {t_vals[-1]}), **{m_lbl}** peaked in "
                f"**{peak_t}** (**{format_business_value(m_col, peak_v)}**) and was lowest in "
                f"**{low_t}** (**{format_business_value(m_col, low_v)}**)."
            )

    # 3. Small categorical comparison (e.g., Physical POS: 18, E-Commerce: 1)
    if 2 <= len(rows) <= 12 and cat_cols and numeric_cols:
        c_col = cat_cols[0]
        m_col = numeric_cols[0]
        scored = [
            (str(r.get(c_col)), _to_finite_float(r.get(m_col)))
            for r in rows
            if r.get(c_col) is not None and _to_finite_float(r.get(m_col)) is not None
        ]
        if scored:
            ordered = sorted(scored, key=lambda x: x[1] if x[1] is not None else float("-inf"), reverse=True)
            m_lbl = humanize_column_name(m_col)
            c_lbl = humanize_column_name(c_col)
            top_name, top_val = ordered[0]
            if len(ordered) == 2:
                second_name, second_val = ordered[1]
                sentence = (
                    f"By **{c_lbl}**, **{top_name}** has the higher **{m_lbl}** (**{format_business_value(m_col, top_val)}**) "
                    f"compared with **{second_name}** (**{format_business_value(m_col, second_val)}**)."
                )
            else:
                low_name, low_val = ordered[-1]
                sentence = (
                    f"Across **{len(ordered)}** {c_lbl.lower()} groups, **{top_name}** leads in **{m_lbl}** "
                    f"(**{format_business_value(m_col, top_val)}**), while **{low_name}** is lowest "
                    f"(**{format_business_value(m_col, low_val)}**)."
                )
            if _is_additive_column(m_col) and all(v is not None for _, v in ordered):
                total_val = sum(v for _, v in ordered if v is not None)
                sentence += f" Combined total: **{format_business_value(m_col, total_val)}**."
            return sentence

    col_names = ", ".join(humanize_column_name(c) for c in cols[:4])
    extra = f" (and {len(cols) - 4} more)" if len(cols) > 4 else ""
    return f"The query returned **{len(rows)}** record(s) covering **{col_names}**{extra}."


def build_altair_chart(rows: list[dict[str, Any]], question: str = "") -> Optional[Any]:
    """Build a crisp, readable Altair/Vega-Lite chart (bundled with Streamlit; zero new deps).

    Uses horizontal bars sorted descending for categorical comparisons so long labels never
    collide or rotate, and a clean point-line chart for time-series data.
    """
    suggestion = suggest_chart(rows, question)
    if suggestion.kind == "none" or not suggestion.x_column or not suggestion.y_columns:
        return None
    try:
        import altair as alt
        import pandas as pd
    except ImportError:
        return None

    x_col = suggestion.x_column
    y_col = suggestion.y_columns[0]
    df = pd.DataFrame(rows).copy()
    if x_col not in df.columns or y_col not in df.columns:
        return None

    df["_y_num"] = pd.to_numeric(df[y_col], errors="coerce")
    df = df.dropna(subset=["_y_num"])
    if len(df) < 2:
        return None

    x_label = humanize_column_name(x_col)
    y_label = humanize_column_name(y_col)
    kind_y = detect_column_format_kind(y_col)
    df["_x_disp"] = df[x_col].astype(str)
    df["_y_fmt"] = [format_business_value(y_col, v) for v in df["_y_num"].tolist()]

    if kind_y == "currency":
        axis_fmt = "~s"
        axis_title = f"{y_label} (₹)"
    elif kind_y == "percent":
        axis_fmt = ".1f"
        axis_title = f"{y_label} (%)"
    elif kind_y == "weight_mt":
        axis_fmt = ",.1f"
        axis_title = f"{y_label} (MT)"
    else:
        axis_fmt = "~s"
        axis_title = y_label

    if suggestion.kind == "line":
        chart = (
            alt.Chart(df)
            .mark_line(point=alt.OverlayMarkDef(size=55, filled=True), strokeWidth=2.5)
            .encode(
                x=alt.X("_x_disp:N", title=x_label, sort=None, axis=alt.Axis(labelAngle=-30 if len(df) > 8 else 0)),
                y=alt.Y("_y_num:Q", title=axis_title, axis=alt.Axis(format=axis_fmt)),
                tooltip=[
                    alt.Tooltip("_x_disp:N", title=x_label),
                    alt.Tooltip("_y_fmt:N", title=y_label),
                ],
            )
            .properties(title=suggestion.title, height=300)
            .configure_axis(grid=True, gridOpacity=0.25)
            .configure_view(strokeWidth=0)
        )
        return chart

    # Horizontal bar chart sorted descending — labels always flat and readable!
    chart_height = max(220, min(460, 34 * len(df) + 60))
    chart = (
        alt.Chart(df)
        .mark_bar(cornerRadiusTopRight=4, cornerRadiusBottomRight=4)
        .encode(
            y=alt.Y("_x_disp:N", title=None, sort=alt.EncodingSortField(field="_y_num", order="descending")),
            x=alt.X("_y_num:Q", title=axis_title, axis=alt.Axis(format=axis_fmt)),
            tooltip=[
                alt.Tooltip("_x_disp:N", title=x_label),
                alt.Tooltip("_y_fmt:N", title=y_label),
            ],
        )
        .properties(title=suggestion.title, height=chart_height)
        .configure_axis(grid=True, gridOpacity=0.25)
        .configure_view(strokeWidth=0)
    )
    return chart


def build_simple_table_guide_html(table_details: list[dict[str, Any]]) -> str:
    """Build a clean, full-width 3-column HTML table guide using business-storytelling metadata.

    Shows only Table, Area (business category), and How It Helps (business purpose).
    Omits database grain and primary keys from the business-user overview.
    """
    rows_html: list[str] = []
    for d in table_details:
        tname = html.escape(str(d.get("table_name") or ""))
        cat_raw = (
            str(d.get("business_category") or "").strip()
            or ("Snapshot" if d.get("is_snapshot") else (str(d.get("entity_class") or "").strip() or "Core Data"))
        )
        ttype = html.escape(cat_raw)
        desc = html.escape(str(d.get("business_purpose") or d.get("description") or ""))
        rows_html.append(
            "<tr>"
            f"<td style='padding:0.55rem 0.65rem;border-bottom:1px solid rgba(128,128,128,0.2);font-family:monospace;font-size:0.83rem;vertical-align:top;overflow-wrap:break-word;'>{tname}</td>"
            f"<td style='padding:0.55rem 0.65rem;border-bottom:1px solid rgba(128,128,128,0.2);font-size:0.85rem;vertical-align:top;opacity:0.88;'>{ttype}</td>"
            f"<td style='padding:0.55rem 0.65rem;border-bottom:1px solid rgba(128,128,128,0.2);font-size:0.9rem;line-height:1.45;vertical-align:top;overflow-wrap:break-word;'>{desc}</td>"
            "</tr>"
        )
    return (
        "<table style='width:100%;table-layout:fixed;border-collapse:collapse;margin:0.4rem 0 1rem 0;'>"
        "<colgroup>"
        "<col style='width:30%;'>"
        "<col style='width:20%;'>"
        "<col style='width:50%;'>"
        "</colgroup>"
        "<thead><tr>"
        "<th style='text-align:left;padding:0.55rem 0.65rem;border-bottom:1px solid rgba(128,128,128,0.45);font-size:0.84rem;opacity:0.78;'>Table</th>"
        "<th style='text-align:left;padding:0.55rem 0.65rem;border-bottom:1px solid rgba(128,128,128,0.45);font-size:0.84rem;opacity:0.78;'>Business Area</th>"
        "<th style='text-align:left;padding:0.55rem 0.65rem;border-bottom:1px solid rgba(128,128,128,0.45);font-size:0.84rem;opacity:0.78;'>How It Helps</th>"
        "</tr></thead>"
        f"<tbody>{''.join(rows_html)}</tbody>"
        "</table>"
    )
