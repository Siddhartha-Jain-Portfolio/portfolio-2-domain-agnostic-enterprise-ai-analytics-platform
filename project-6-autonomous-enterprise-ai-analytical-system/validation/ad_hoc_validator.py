"""Layer 1 — Deterministic technical & data checks for ad-hoc analytical queries.

Pure Python, independent of Streamlit, Gemini, and BigQuery. Does not fabricate missing
evidence or replace formal P5 v1.3 DQF/RV benchmark governance.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from typing import Any, Literal, Optional

from projects.contracts import StageResult

CheckOutcome = Literal["PASS", "WARN", "FAIL", "NOT_APPLICABLE"]
DEFAULT_MAX_BYTES_BILLED = 100 * 1024 * 1024  # 100 MB

_POSITIVE_METRIC_HINT = re.compile(
    r"(revenue|sales|amount|total|count|orders|customers|quantity|units|price|cost)",
    re.IGNORECASE,
)
_SHARE_COL_HINT = re.compile(r"(share|pct|percent|contribution)", re.IGNORECASE)
_NON_ADDITIVE_PCT_HINT = re.compile(
    r"(margin|rate|ratio|growth|change|variance|diff|avg|average|mean|compliance|fulfillment|stockout)",
    re.IGNORECASE,
)
_SUBSET_QUESTION_HINT = re.compile(
    r"\b(top\s+\d+|first\s+\d+|bottom\s+\d+|highest\s+\d+|lowest\s+\d+|sample|subset)\b",
    re.IGNORECASE,
)
_KEY_COL_HINT = re.compile(
    r"(^|_)(id|key|code|name|region|category|month|quarter|year|date|status)$",
    re.IGNORECASE,
)


@dataclass
class AdHocCheckItem:
    """Single deterministic check result for an ad-hoc query execution."""

    check_id: str
    label: str
    status: CheckOutcome
    summary: str
    details: dict[str, Any] = field(default_factory=dict)


@dataclass
class AdHocValidationReport:
    """Aggregated Layer 1 deterministic validation report (no LLM or MQ2 required)."""

    checks: list[AdHocCheckItem] = field(default_factory=list)
    row_count: Optional[int] = None
    has_failures: bool = False
    has_warnings: bool = False
    limitations: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "row_count": self.row_count,
            "has_failures": self.has_failures,
            "has_warnings": self.has_warnings,
            "limitations": list(self.limitations),
            "checks": [
                {
                    "check_id": c.check_id,
                    "label": c.label,
                    "status": c.status,
                    "summary": c.summary,
                    "details": c.details,
                }
                for c in self.checks
            ],
        }


def _to_float(value: Any) -> Optional[float]:
    if isinstance(value, bool) or value is None:
        return None
    try:
        num = float(value)
    except (TypeError, ValueError):
        return None
    return num if math.isfinite(num) else None


def reconcile_total_and_breakdown(
    reference_total: Any,
    breakdown_rows: list[dict[str, Any]],
    metric_column: str,
    *,
    tolerance: float = 0.01,
    label: str = "total_vs_breakdown",
) -> AdHocCheckItem:
    """Deterministically compare a reference total against the sum of breakdown rows."""
    ref = _to_float(reference_total)
    if ref is None:
        return AdHocCheckItem(
            check_id="ADHOC-RECON",
            label=label,
            status="NOT_APPLICABLE",
            summary="Reference total unavailable; reconciliation not performed.",
        )
    values = [_to_float(r.get(metric_column)) for r in breakdown_rows if isinstance(r, dict)]
    numeric_vals = [v for v in values if v is not None]
    if not breakdown_rows or len(numeric_vals) != len(breakdown_rows):
        return AdHocCheckItem(
            check_id="ADHOC-RECON",
            label=label,
            status="WARN",
            summary=f"Incomplete numeric values in column '{metric_column}'; reconciliation inconclusive.",
            details={"reference_total": ref, "valid_rows": len(numeric_vals), "total_rows": len(breakdown_rows)},
        )
    breakdown_sum = sum(numeric_vals)
    diff = breakdown_sum - ref
    if abs(diff) <= tolerance:
        return AdHocCheckItem(
            check_id="ADHOC-RECON",
            label=label,
            status="PASS",
            summary=f"Breakdown sum ({breakdown_sum:,.2f}) reconciles with reference total ({ref:,.2f}).",
            details={"reference_total": ref, "breakdown_sum": breakdown_sum, "difference": diff, "tolerance": tolerance},
        )
    return AdHocCheckItem(
        check_id="ADHOC-RECON",
        label=label,
        status="FAIL",
        summary=(
            f"Reconciliation mismatch: breakdown sum ({breakdown_sum:,.2f}) differs from "
            f"reference total ({ref:,.2f}) by {diff:+,.2f}."
        ),
        details={"reference_total": ref, "breakdown_sum": breakdown_sum, "difference": diff, "tolerance": tolerance},
    )


def run_ad_hoc_checks(
    question: str,
    p4_result: StageResult,
    *,
    max_bytes_billed: int = DEFAULT_MAX_BYTES_BILLED,
    key_columns: Optional[list[str]] = None,
    reconciliation_total: Optional[float] = None,
    reconciliation_column: Optional[str] = None,
    reconciliation_tolerance: float = 0.01,
) -> AdHocValidationReport:
    """Run deterministic Layer 1 checks on an actual P4 StageResult."""
    checks: list[AdHocCheckItem] = []
    limitations: list[str] = []
    p4_out = p4_result.output if (isinstance(p4_result, StageResult) and isinstance(p4_result.output, dict)) else {}

    # 1. Execution status
    p4_status = getattr(p4_result, "execution_status", None)
    if p4_status == "Completed":
        checks.append(AdHocCheckItem("ADHOC-EXEC", "SQL execution status", "PASS", "P4 completed SQL execution."))
    else:
        checks.append(
            AdHocCheckItem(
                "ADHOC-EXEC",
                "SQL execution status",
                "FAIL",
                f"P4 execution status is '{p4_status}'; downstream data checks not run.",
            )
        )
        return AdHocValidationReport(
            checks=checks,
            row_count=None,
            has_failures=True,
            has_warnings=False,
            limitations=["Execution did not complete; missing data is not treated as zero rows."],
        )

    # 2. Cost cap compliance
    bytes_billed = _to_float(p4_out.get("bytes_billed"))
    if bytes_billed is None:
        checks.append(
            AdHocCheckItem(
                "ADHOC-COST",
                "BigQuery cost-cap compliance",
                "NOT_APPLICABLE",
                "bytes_billed not reported; cannot verify cost cap.",
            )
        )
    elif bytes_billed <= max_bytes_billed:
        checks.append(
            AdHocCheckItem(
                "ADHOC-COST",
                "BigQuery cost-cap compliance",
                "PASS",
                f"bytes_billed ({int(bytes_billed)}) is within cap ({max_bytes_billed}).",
                details={"bytes_billed": int(bytes_billed), "max_bytes_billed": max_bytes_billed},
            )
        )
    else:
        checks.append(
            AdHocCheckItem(
                "ADHOC-COST",
                "BigQuery cost-cap compliance",
                "FAIL",
                f"bytes_billed ({int(bytes_billed)}) exceeds cap ({max_bytes_billed}).",
                details={"bytes_billed": int(bytes_billed), "max_bytes_billed": max_bytes_billed},
            )
        )

    # 3. Row count & output structure
    rows = p4_out.get("rows")
    if not isinstance(rows, list):
        checks.append(
            AdHocCheckItem(
                "ADHOC-STRUCT",
                "Output structure",
                "FAIL",
                "P4 output 'rows' is missing or not a list.",
            )
        )
        return AdHocValidationReport(
            checks=checks,
            row_count=None,
            has_failures=True,
            has_warnings=any(c.status == "WARN" for c in checks),
            limitations=["Result rows unavailable."],
        )

    row_count = len(rows)
    if row_count == 0:
        checks.append(
            AdHocCheckItem(
                "ADHOC-ROWS",
                "Returned row count",
                "WARN",
                "Query executed successfully and returned 0 rows.",
                details={"row_count": 0},
            )
        )
        return AdHocValidationReport(
            checks=checks,
            row_count=0,
            has_failures=any(c.status == "FAIL" for c in checks),
            has_warnings=True,
            limitations=["Zero rows returned; data-quality checks requiring rows are NOT_APPLICABLE."],
        )

    all_dicts = all(isinstance(r, dict) for r in rows)
    if not all_dicts:
        checks.append(
            AdHocCheckItem(
                "ADHOC-STRUCT",
                "Output structure",
                "FAIL",
                "One or more returned rows are not dict records.",
                details={"row_count": row_count},
            )
        )
        return AdHocValidationReport(
            checks=checks,
            row_count=row_count,
            has_failures=True,
            has_warnings=any(c.status == "WARN" for c in checks),
            limitations=limitations,
        )

    checks.append(
        AdHocCheckItem(
            "ADHOC-ROWS",
            "Returned row count",
            "PASS",
            f"Query returned {row_count} row(s).",
            details={"row_count": row_count},
        )
    )

    columns = list(rows[0].keys())
    inconsistent_keys = sum(1 for r in rows if set(r.keys()) != set(columns))
    if inconsistent_keys:
        checks.append(
            AdHocCheckItem(
                "ADHOC-STRUCT",
                "Consistent output columns",
                "WARN",
                f"{inconsistent_keys} row(s) have different column keys than the first row.",
            )
        )

    # 4. Null values per column (distinguish single-row all-NULL aggregate from genuine 0 / empty dataset)
    null_counts = {
        col: sum(1 for r in rows if r.get(col) is None)
        for col in columns
    }
    cols_with_nulls = {c: n for c, n in null_counts.items() if n > 0}
    all_null_single_row = row_count == 1 and bool(columns) and all(rows[0].get(c) is None for c in columns)
    if all_null_single_row:
        checks.append(
            AdHocCheckItem(
                "ADHOC-NULLS",
                "Missing / null values",
                "WARN",
                "Single-row result contains only NULL measure(s); check whether filters matched no rows or source values are NULL (do not treat NULL as 0 or assume the dataset is empty).",
                details={"null_counts": cols_with_nulls, "all_null_aggregate": True},
            )
        )
    elif cols_with_nulls:
        checks.append(
            AdHocCheckItem(
                "ADHOC-NULLS",
                "Missing / null values",
                "WARN",
                f"Null values detected in column(s): {cols_with_nulls}.",
                details={"null_counts": cols_with_nulls},
            )
        )
    else:
        checks.append(
            AdHocCheckItem(
                "ADHOC-NULLS",
                "Missing / null values",
                "PASS",
                "No null values detected in returned rows.",
            )
        )

    # 5. Grain-aware duplicate check (only when an explicit or identifiable key column exists)
    eff_keys: list[str]
    if key_columns is not None:
        eff_keys = [k for k in key_columns if k in columns]
    else:
        eff_keys = [c for c in columns if _KEY_COL_HINT.search(c)]
    if eff_keys:
        seen_keys: set[tuple[Any, ...]] = set()
        dup_count = 0
        for r in rows:
            key_tuple = tuple(r.get(k) for k in eff_keys)
            if key_tuple in seen_keys:
                dup_count += 1
            else:
                seen_keys.add(key_tuple)
        if dup_count > 0:
            checks.append(
                AdHocCheckItem(
                    "ADHOC-DUP",
                    "Grain-aware duplicate check",
                    "WARN",
                    f"{dup_count} duplicate key combination(s) detected on {eff_keys}.",
                    details={"key_columns": eff_keys, "duplicate_count": dup_count},
                )
            )
        else:
            checks.append(
                AdHocCheckItem(
                    "ADHOC-DUP",
                    "Grain-aware duplicate check",
                    "PASS",
                    f"No duplicate key combinations on {eff_keys}.",
                    details={"key_columns": eff_keys, "duplicate_count": 0},
                )
            )
    else:
        checks.append(
            AdHocCheckItem(
                "ADHOC-DUP",
                "Grain-aware duplicate check",
                "NOT_APPLICABLE",
                "No obvious business/dimension key column identified; duplicate check skipped to avoid false positives.",
            )
        )

    # 6. Numeric sanity (negative values on positive-oriented metrics, unless question mentions decline/diff/net/change)
    allow_negative = bool(re.search(r"(decline|drop|change|diff|variance|loss|profit|margin|delta|growth)", question or "", re.IGNORECASE))
    negative_cols: dict[str, int] = {}
    for col in columns:
        if not _POSITIVE_METRIC_HINT.search(col) or allow_negative:
            continue
        neg = sum(1 for r in rows if (_to_float(r.get(col)) is not None and _to_float(r.get(col)) < 0))
        if neg > 0:
            negative_cols[col] = neg
    if negative_cols:
        checks.append(
            AdHocCheckItem(
                "ADHOC-NEG",
                "Numeric sign sanity",
                "WARN",
                f"Negative values found in positive-oriented metric column(s): {negative_cols}.",
                details={"negative_counts": negative_cols},
            )
        )
    elif not allow_negative and any(_POSITIVE_METRIC_HINT.search(c) for c in columns):
        checks.append(
            AdHocCheckItem(
                "ADHOC-NEG",
                "Numeric sign sanity",
                "PASS",
                "No unexpected negative values in positive-oriented metric columns.",
            )
        )
    else:
        checks.append(
            AdHocCheckItem(
                "ADHOC-NEG",
                "Numeric sign sanity",
                "NOT_APPLICABLE",
                "Negative values may be valid for this question or no positive-oriented metric columns found.",
            )
        )

    # 7. Share / percentage sum reconciliation (complete-population breakdowns ONLY — skips margins/rates/ratios/Top-N subsets)
    share_cols = [
        c
        for c in columns
        if _SHARE_COL_HINT.search(c) and not _NON_ADDITIVE_PCT_HINT.search(c)
    ]
    is_subset_query = bool(_SUBSET_QUESTION_HINT.search(question or ""))
    if share_cols and row_count >= 2:
        col = share_cols[0]
        if is_subset_query:
            checks.append(
                AdHocCheckItem(
                    "ADHOC-SHARE",
                    "Percentage / share reconciliation",
                    "NOT_APPLICABLE",
                    f"Column '{col}' appears to be a selected-subset/Top-N result; 100% sum check skipped.",
                    details={"column": col},
                )
            )
        else:
            nums = [_to_float(r.get(col)) for r in rows]
            if all(v is not None for v in nums):
                total_share = sum(v for v in nums if v is not None)
                if abs(total_share - 100.0) <= 1.0 or abs(total_share - 1.0) <= 0.01:
                    checks.append(
                        AdHocCheckItem(
                            "ADHOC-SHARE",
                            "Percentage / share reconciliation",
                            "PASS",
                            f"Column '{col}' sums to {total_share:.2f} (consistent with complete share breakdown).",
                            details={"column": col, "sum": total_share},
                        )
                    )
                else:
                    checks.append(
                        AdHocCheckItem(
                            "ADHOC-SHARE",
                            "Percentage / share reconciliation",
                            "WARN",
                            f"Column '{col}' sums to {total_share:.2f} (expected ~100% or ~1.0 for a complete breakdown).",
                            details={"column": col, "sum": total_share},
                        )
                    )
    elif any(_NON_ADDITIVE_PCT_HINT.search(c) for c in columns):
        checks.append(
            AdHocCheckItem(
                "ADHOC-SHARE",
                "Percentage / share reconciliation",
                "NOT_APPLICABLE",
                "Detected margin/rate/ratio column(s); non-additive percentages are not summed to 100%.",
            )
        )

    # 8. Deterministic semantic concept alignment check (zero LLM calls)
    _q_concept_patterns: tuple[tuple[str, re.Pattern[str], re.Pattern[str]], ...] = (
        (
            "acquisition/marketing channel",
            re.compile(r"\b(references?|referrals?|direct\s+sales|digital\s+marketing|acquisition\s+channel|word\s+of\s+mouth|cold\s+call(?:ing)?|local\s+agents?)\b", re.IGNORECASE),
            re.compile(r"\b(referral|reference|acquisition_channel|marketing_channel|lead_source|channel|source|campaign)\b", re.IGNORECASE),
        ),
        (
            "training/hiring method",
            re.compile(r"\b(train(?:ing)?\s+method|workshops?|shadowing|online\s+courses?|onboarding\s+process|recruiting\s+method)\b", re.IGNORECASE),
            re.compile(r"\b(training|workshop|course|onboarding|recruit|hiring_source|source)\b", re.IGNORECASE),
        ),
        (
            "qualitative process/strategy",
            re.compile(r"\bhow\s+(?:do|does|did)\s+(?:you|we|they|staff|officers|teams)\s+(?:usually|typically|normally|generally)?\s*(?:acquire|find|source|recruit|train|market|attract)\b", re.IGNORECASE),
            re.compile(r"\b(channel|source|method|strategy|referral|campaign|training|process)\b", re.IGNORECASE),
        ),
    )
    _sql_text = str(p4_out.get("sql") or "") + " " + " ".join(columns)
    semantic_mismatch_label: Optional[str] = None
    for label, q_rx, sql_rx in _q_concept_patterns:
        if q_rx.search(question or "") and not sql_rx.search(_sql_text):
            semantic_mismatch_label = label
            break
    if semantic_mismatch_label is not None:
        checks.append(
            AdHocCheckItem(
                "ADHOC-SEMANTIC",
                "Question-to-SQL concept alignment",
                "WARN",
                f"UNSUPPORTED_BY_DATA: Question asks about {semantic_mismatch_label}, but executed SQL does not reference a matching column or dimension. Do not treat proxy groupings as an answer.",
                details={"missing_concept": semantic_mismatch_label},
            )
        )
    elif any(q_rx.search(question or "") for _, q_rx, _ in _q_concept_patterns):
        checks.append(
            AdHocCheckItem(
                "ADHOC-SEMANTIC",
                "Question-to-SQL concept alignment",
                "PASS",
                "Executed SQL references a dimension matching the requested concept.",
            )
        )
    else:
        checks.append(
            AdHocCheckItem(
                "ADHOC-SEMANTIC",
                "Question-to-SQL concept alignment",
                "NOT_APPLICABLE",
                "No unrecorded qualitative process/channel concept mismatch detected.",
            )
        )

    # 9. Optional total-vs-breakdown reconciliation
    if reconciliation_total is not None and reconciliation_column is not None:
        checks.append(
            reconcile_total_and_breakdown(
                reconciliation_total,
                rows,
                reconciliation_column,
                tolerance=reconciliation_tolerance,
            )
        )

    return AdHocValidationReport(
        checks=checks,
        row_count=row_count,
        has_failures=any(c.status == "FAIL" for c in checks),
        has_warnings=any(c.status == "WARN" for c in checks),
        limitations=limitations,
    )
