"""Pure-Python aggregation and formatting helpers for the Stage 4 Admin Usage Dashboard.

Reuses existing ``DailyBudgetGuard.get_snapshot()`` outputs and sanitized ``UsageLogger``
records. Never introduces a second budget ledger, never exposes raw SQL/PII/secrets,
and never invents missing metrics.
"""

from __future__ import annotations

from collections import defaultdict
from typing import Any, Mapping, Optional

from ui_formatter import sanitize_usage_records

GIB = 1024 ** 3
MIB = 1024 ** 2
KIB = 1024

_STATE_META: dict[str, tuple[str, str]] = {
    "NORMAL": ("NORMAL", "success"),
    "MONITOR": ("MONITOR", "info"),
    "WARNING": ("WARNING", "warning"),
    "HIGH_USAGE": ("HIGH_USAGE", "warning"),
    "EXHAUSTED": ("EXHAUSTED", "error"),
}


def format_bytes_human(num_bytes: Optional[int]) -> str:
    """Format byte counts clearly using binary units (GiB / MiB / KiB / B)."""
    if num_bytes is None:
        return "Unavailable"
    val = int(num_bytes)
    sign = "-" if val < 0 else ""
    av = abs(val)
    if av >= GIB:
        return f"{sign}{av / GIB:.2f} GiB"
    if av >= MIB:
        return f"{sign}{av / MIB:.2f} MiB"
    if av >= KIB:
        return f"{sign}{av / KIB:.2f} KiB"
    return f"{sign}{av} B"


def build_daily_budget_view(snapshot: Mapping[str, Any]) -> dict[str, Any]:
    """Map a ``DailyBudgetGuard.get_snapshot()`` dict into clean dashboard display fields."""
    limit = max(1, int(snapshot.get("daily_limit_bytes") or 1))
    confirmed = int(snapshot.get("confirmed_billed_bytes") or 0)
    reserved = int(snapshot.get("active_reserved_bytes") or 0)
    committed = int(snapshot.get("committed_bytes") if snapshot.get("committed_bytes") is not None else (confirmed + reserved))
    remaining = int(snapshot.get("remaining_available_bytes") if snapshot.get("remaining_available_bytes") is not None else max(0, limit - committed))
    confirmed_overage = int(snapshot.get("confirmed_overage_bytes") or max(0, confirmed - limit))
    committed_overage = int(snapshot.get("committed_overage_bytes") or max(0, committed - limit))
    is_over = bool(snapshot.get("is_over_budget") or committed > limit)
    raw_state = str(snapshot.get("budget_state") or "NORMAL").upper()
    label, tone = _STATE_META.get(raw_state, (raw_state, "warning"))
    usage_pct = float(snapshot.get("usage_pct") if snapshot.get("usage_pct") is not None else round((committed / limit) * 100.0, 2))
    return {
        "date_utc": str(snapshot.get("date_utc") or "Unavailable"),
        "state_label": label,
        "state_tone": tone,
        "daily_limit_human": format_bytes_human(limit),
        "confirmed_human": format_bytes_human(confirmed),
        "reserved_human": format_bytes_human(reserved),
        "committed_human": format_bytes_human(committed),
        "remaining_human": format_bytes_human(remaining),
        "confirmed_overage_human": format_bytes_human(confirmed_overage),
        "committed_overage_human": format_bytes_human(committed_overage),
        "confirmed_overage_bytes": confirmed_overage,
        "committed_overage_bytes": committed_overage,
        "is_over_budget": is_over,
        "usage_pct": usage_pct,
        "progress_ratio": min(1.0, max(0.0, committed / limit)),
        "reset_note": (
            "Application budget resets daily at 00:00 UTC. "
            "Google Cloud's QueryUsagePerDay quota uses a separate midnight Pacific Time (PT) reset."
        ),
        "soft_cap_note": (
            "Pre-execution reservations use the Stage 1 minimum billed-floor estimate, not an upper bound. "
            "Actual BigQuery billed bytes can exceed a reservation before reconciliation."
        ),
    }


def build_enterprise_usage_breakdown(
    records: list[dict[str, Any]],
    approved_ids: list[str],
) -> list[dict[str, Any]]:
    """Aggregate sanitized usage records per approved enterprise (shared pool, never separate budgets)."""
    safe_records = sanitize_usage_records(records)
    buckets: dict[str, dict[str, int]] = {
        ds: {
            "sql_queries": 0,
            "passed": 0,
            "failed": 0,
            "blocked": 0,
            "dry_runs": 0,
            "metadata": 0,
            "billed_bytes": 0,
        }
        for ds in approved_ids
    }
    for rec in safe_records:
        ds = str(rec.get("dataset_id") or "").strip()
        if not ds:
            continue
        b = buckets.setdefault(
            ds,
            {
                "sql_queries": 0,
                "passed": 0,
                "failed": 0,
                "blocked": 0,
                "dry_runs": 0,
                "metadata": 0,
                "billed_bytes": 0,
            },
        )
        op = str(rec.get("operation_type") or "").lower()
        status = str(rec.get("status") or "").lower()
        billed = rec.get("total_bytes_billed")
        if op == "sql_query":
            b["sql_queries"] += 1
            if status == "passed":
                b["passed"] += 1
            if isinstance(billed, (int, float)) and billed > 0:
                b["billed_bytes"] += int(billed)
        elif op == "dry_run":
            b["dry_runs"] += 1
            if status == "blocked":
                b["blocked"] += 1
        elif op == "metadata":
            b["metadata"] += 1
            if isinstance(billed, (int, float)) and billed > 0:
                b["billed_bytes"] += int(billed)
        elif op == "failed":
            b["failed"] += 1
        elif op == "cancelled" and status == "blocked":
            b["blocked"] += 1

    total_billed = sum(v["billed_bytes"] for v in buckets.values())
    rows: list[dict[str, Any]] = []
    for ds in list(approved_ids) + [k for k in sorted(buckets.keys()) if k not in approved_ids]:
        v = buckets[ds]
        share = round((v["billed_bytes"] / total_billed) * 100.0, 1) if total_billed > 0 else 0.0
        rows.append(
            {
                "Enterprise": ds,
                "SQL Queries": v["sql_queries"],
                "Passed": v["passed"],
                "Failed": v["failed"],
                "Blocked": v["blocked"],
                "Dry-Runs": v["dry_runs"],
                "Metadata Calls": v["metadata"],
                "Confirmed Billed": format_bytes_human(v["billed_bytes"]),
                "billed_bytes": v["billed_bytes"],
                "Share (%)": share,
            }
        )
    return rows


def build_activity_summary(
    records: list[dict[str, Any]],
    *,
    gemini_stats: Optional[Mapping[str, int]] = None,
) -> dict[str, Any]:
    """Summarize execution activity, failures, daily trend, and optional Gemini session metrics."""
    safe_records = sanitize_usage_records(records)
    counts = {
        "sql_queries": 0,
        "succeeded": 0,
        "failed_bq": 0,
        "blocked": 0,
        "dry_runs": 0,
        "metadata_calls": 0,
        "stats_unavailable": 0,
    }
    daily_billed: dict[str, int] = defaultdict(int)
    daily_queries: dict[str, int] = defaultdict(int)

    for rec in safe_records:
        op = str(rec.get("operation_type") or "").lower()
        status = str(rec.get("status") or "").lower()
        ts = str(rec.get("timestamp_utc") or "")
        day = ts[:10] if len(ts) >= 10 else ""
        billed = rec.get("total_bytes_billed")

        if op == "sql_query":
            counts["sql_queries"] += 1
            if status == "passed":
                counts["succeeded"] += 1
            if day:
                daily_queries[day] += 1
                if isinstance(billed, (int, float)) and billed > 0:
                    daily_billed[day] += int(billed)
        elif op == "failed":
            counts["failed_bq"] += 1
        elif op == "cancelled" and status == "blocked":
            counts["blocked"] += 1
        elif op == "dry_run":
            counts["dry_runs"] += 1
            if status == "blocked":
                counts["blocked"] += 1
        elif op == "metadata":
            counts["metadata_calls"] += 1
            if day and isinstance(billed, (int, float)) and billed > 0:
                daily_billed[day] += int(billed)
        elif op == "stats_unavailable":
            counts["stats_unavailable"] += 1

    trend_rows = [
        {
            "date_utc": d,
            "sql_queries": daily_queries.get(d, 0),
            "billed_mib": round(daily_billed.get(d, 0) / MIB, 2),
        }
        for d in sorted(set(daily_billed.keys()) | set(daily_queries.keys()))
    ]

    gemini_info: dict[str, Any]
    if gemini_stats is not None:
        gemini_info = {
            "tracked": True,
            "calls": int(gemini_stats.get("calls", 0)),
            "retries": int(gemini_stats.get("retries", 0)),
            "errors": int(gemini_stats.get("errors", 0)),
            "note": "Current app session counts only (historical Gemini retries are not stored in SQLite).",
        }
    else:
        gemini_info = {
            "tracked": False,
            "calls": None,
            "retries": None,
            "errors": None,
            "note": "Per-request Gemini retry history is not persisted in historical usage logs.",
        }

    return {
        "counts": counts,
        "daily_trend": trend_rows,
        "gemini": gemini_info,
    }
