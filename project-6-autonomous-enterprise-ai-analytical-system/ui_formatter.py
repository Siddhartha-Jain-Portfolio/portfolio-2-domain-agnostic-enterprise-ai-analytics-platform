"""Pure UI formatting, secret-fallback, and honest B-02 display helpers (NEW-07, NEW-08, B-02).

Independent of Streamlit so all formatting and security helpers remain unit-testable offline.
"""

from __future__ import annotations

import os
from typing import Any, Mapping, Optional

from projects.contracts import (
    AnalyticsResponse,
    ErrorRecord,
    StageResult,
    ValidationStateRecord,
)


def resolve_secret(
    key: str,
    *,
    env: Optional[Mapping[str, str]] = None,
    st_secrets: Optional[Mapping[str, Any]] = None,
) -> Optional[str]:
    """Resolve a configuration value from environment variables first, then st.secrets fallback (NEW-07).

    Never logs or includes secret values in error messages.
    """
    source_env = env if env is not None else os.environ
    val = source_env.get(key)
    if isinstance(val, str) and val.strip():
        return val.strip()
    if st_secrets is not None:
        try:
            s_val = st_secrets.get(key)
            if isinstance(s_val, str) and s_val.strip():
                return s_val.strip()
        except Exception:  # noqa: BLE001
            return None
    return None


def resolve_mapping_secret(
    key: str,
    *,
    env: Optional[Mapping[str, str]] = None,
    st_secrets: Optional[Mapping[str, Any]] = None,
) -> Optional[dict[str, Any]]:
    """Resolve a structured mapping secret (e.g. ``gcp_service_account``) safely without logging values."""
    import json

    if st_secrets is not None:
        try:
            raw = st_secrets.get(key)
            if isinstance(raw, Mapping):
                return dict(raw)
            if isinstance(raw, str) and raw.strip():
                parsed = json.loads(raw)
                if isinstance(parsed, dict):
                    return parsed
        except Exception:  # noqa: BLE001
            pass
    source_env = env if env is not None else os.environ
    env_val = source_env.get(key) or source_env.get(key.upper())
    if isinstance(env_val, str) and env_val.strip():
        try:
            parsed = json.loads(env_val)
            if isinstance(parsed, dict):
                return parsed
        except Exception:  # noqa: BLE001
            return None
    return None


def get_app_env(
    *,
    env: Optional[Mapping[str, str]] = None,
    st_secrets: Optional[Mapping[str, Any]] = None,
) -> str:
    """Return normalized application runtime mode: ``'local'`` or ``'hosted'``."""
    raw = resolve_secret("APP_ENV", env=env, st_secrets=st_secrets) or "local"
    return "hosted" if raw.strip().lower() == "hosted" else "local"


def format_secret_status(
    key: str,
    *,
    env: Optional[Mapping[str, str]] = None,
    st_secrets: Optional[Mapping[str, Any]] = None,
) -> str:
    """Return a safe configured/missing badge without ever exposing the secret value."""
    return "Configured" if resolve_secret(key, env=env, st_secrets=st_secrets) is not None else "Missing"


def format_validation_state(state: Optional[ValidationStateRecord]) -> dict[str, str]:
    """Format P5 ValidationStateRecord honestly — None is always 'Unavailable', never 0 (B-02)."""
    if state is None:
        return {
            "release_state": "HELD_UNRESOLVED",
            "dqf_count": "Unavailable",
            "rv_count": "Unavailable",
            "confidence_score": "Unavailable",
            "correction_status": "Unavailable",
        }
    score = state.confidence_score
    return {
        "release_state": str(state.release_state),
        "dqf_count": str(state.dqf_count) if state.dqf_count is not None else "Unavailable",
        "rv_count": str(state.rv_count) if state.rv_count is not None else "Unavailable",
        "confidence_score": f"{score:.1f}%" if score is not None else "Unavailable",
        "correction_status": str(state.correction_status),
    }


def format_error(err: ErrorRecord) -> dict[str, str]:
    """Format an ErrorRecord for display without exposing raw secrets."""
    return {
        "stage": err.stage,
        "error_class": err.error_class,
        "message": err.message,
        "recoverable": "Yes" if err.recoverable else "No",
    }


def format_stage_result(result: StageResult) -> dict[str, Any]:
    """Format a StageResult into a plain UI-ready dict."""
    return {
        "stage": result.stage,
        "execution_status": result.execution_status,
        "validation_performed": result.validation_performed,
        "validation_error_count": len(result.validation_errors),
        "validation_errors": list(result.validation_errors),
        "limitations": list(result.limitations),
        "error": format_error(result.error) if result.error is not None else None,
    }


def compute_analytical_usability_status(
    response: AnalyticsResponse,
    *,
    ad_hoc_report: Optional[Any] = None,
    advisory_review: Optional[dict[str, Any]] = None,
    rule_alignment: Optional[Any] = None,
) -> dict[str, Any]:
    """Derive user-facing application outcome from P4, Layer 1 checks, rule alignment, and Layer 2 advisory.

    Approved outcomes: ANSWERED, ANSWERED_WITH_CAVEATS, ANSWERED_WITH_CONCERNS,
    ANSWERED_ZERO_ROWS, BLOCKED_OR_FAILED.
    A deterministic FAIL or RULE_MISMATCH is never overridden by Gemini. Never replaces formal P5 states.
    """
    p4_res = response.stage_results.get("P4")
    p4_out = p4_res.output if (p4_res is not None and isinstance(p4_res.output, dict)) else {}
    rows_val = p4_out.get("rows") if isinstance(p4_out.get("rows"), list) else []
    release_state = str(response.validation_state.release_state) if response.validation_state else "HELD_UNRESOLVED"
    is_formally_verified = release_state == "RELEASE_VERIFIED"
    caveats: list[str] = []

    if (
        response.overall_status in ("Failed", "Blocked")
        or p4_res is None
        or p4_res.execution_status in ("Failed", "Blocked")
    ):
        return {
            "status": "BLOCKED_OR_FAILED",
            "badge": "Blocked / Failed",
            "label": "SQL was blocked, failed validation, exceeded a safety limit, or failed during execution.",
            "result_available": False,
            "is_formally_verified": False,
            "caveats": ["No executed analytical result could be safely produced."],
        }

    if p4_res.execution_status == "Completed":
        if not rows_val:
            return {
                "status": "ANSWERED_ZERO_ROWS",
                "badge": "Answered — Zero Rows",
                "label": "SQL executed successfully and returned zero rows.",
                "result_available": True,
                "is_formally_verified": is_formally_verified,
                "caveats": [
                    "The query executed cleanly with 0 matching rows. Review filter values, casing, or date range if rows were expected."
                ],
            }

        det_dict = ad_hoc_report.to_dict() if hasattr(ad_hoc_report, "to_dict") else (ad_hoc_report if isinstance(ad_hoc_report, dict) else None)
        det_failed = bool(det_dict.get("has_failures")) if det_dict else False
        det_warned = bool(det_dict.get("has_warnings")) if det_dict else False
        rule_dict = rule_alignment.to_dict() if hasattr(rule_alignment, "to_dict") else (rule_alignment if isinstance(rule_alignment, dict) else None)
        rule_state = str(rule_dict.get("overall_state")) if rule_dict else None
        adv_status = str(advisory_review.get("alignment_status")) if isinstance(advisory_review, dict) else None
        adv_concerns = list(advisory_review.get("concerns") or []) if isinstance(advisory_review, dict) else []
        adv_caveats = list(advisory_review.get("caveats") or []) if isinstance(advisory_review, dict) else []

        # Deterministic FAIL, RULE_MISMATCH, or Gemini CONCERNS_FOUND -> ANSWERED_WITH_CONCERNS (never overridden!)
        if det_failed or rule_state == "RULE_MISMATCH" or adv_status == "CONCERNS_FOUND" or adv_concerns:
            if det_failed:
                caveats.append("One or more deterministic validation checks failed (see Governance & Validation Details).")
            if rule_state == "RULE_MISMATCH":
                caveats.append("One or more mandatory enterprise business rules did not match executed SQL (RULE_MISMATCH).")
            for c in adv_concerns:
                caveats.append(str(c))
            return {
                "status": "ANSWERED_WITH_CONCERNS",
                "badge": "Answered with Concerns",
                "label": "Analytical result returned, but deterministic, business-rule, or advisory review identified material concerns.",
                "result_available": True,
                "is_formally_verified": False,
                "caveats": caveats,
            }

        # Hybrid ad-hoc clean pass: rules aligned (or not applicable/omitted), zero deterministic fails/warns, Gemini ALIGNED
        rule_ok = rule_state in (None, "RULE_ALIGNED", "NOT_APPLICABLE")
        if det_dict is not None and not det_warned and rule_ok and adv_status == "ALIGNED":
            return {
                "status": "ANSWERED",
                "badge": "Answered",
                "label": "Usable analytical result returned with no unresolved material concerns in available checks.",
                "result_available": True,
                "is_formally_verified": is_formally_verified,
                "caveats": adv_caveats,
            }

        # Formal P5 RELEASE_VERIFIED without hybrid inputs
        if det_dict is None and rule_ok and is_formally_verified:
            return {
                "status": "ANSWERED",
                "badge": "Answered",
                "label": "SQL executed successfully and returned formally verified results (P5 RELEASE_VERIFIED).",
                "result_available": True,
                "is_formally_verified": True,
                "caveats": [],
            }

        # Otherwise: usable rows returned with caveats/incomplete checks
        if det_warned:
            caveats.append("One or more deterministic checks returned WARN (see Governance & Validation Details).")
        if rule_state == "RULE_UNVERIFIED":
            caveats.append("Business-rule alignment is RULE_UNVERIFIED (missing structured rules, conflict, or incomplete retrieval).")
        if adv_status == "INCONCLUSIVE":
            caveats.append("AI-assisted advisory review is INCONCLUSIVE.")
        if not is_formally_verified and det_dict is None:
            caveats.append(
                f"Query executed and returned {len(rows_val)} row(s); formal P5 verification is '{release_state}' (not RELEASE_VERIFIED)."
            )
            if response.validation_state is None or response.validation_state.confidence_score is None:
                caveats.append("Formal P5 confidence score is unavailable (see Governance & P5 Validation Details).")
        caveats.extend(adv_caveats)
        return {
            "status": "ANSWERED_WITH_CAVEATS",
            "badge": "Answered with Caveats",
            "label": "Analytical result available — relevant limitations or unresolved checks remain.",
            "result_available": True,
            "is_formally_verified": False,
            "caveats": caveats,
        }

    return {
        "status": "BLOCKED_OR_FAILED",
        "badge": "Blocked / Failed",
        "label": "SQL execution was not performed or held before execution.",
        "result_available": False,
        "is_formally_verified": False,
        "caveats": ["No executed analytical result is available (execution held or disabled)."],
    }


def format_analytics_response(
    response: AnalyticsResponse,
    *,
    ad_hoc_report: Optional[Any] = None,
    advisory_review: Optional[dict[str, Any]] = None,
    rule_alignment: Optional[Any] = None,
    formal_p5_applicable: bool = True,
) -> dict[str, Any]:
    """Format an AnalyticsResponse into a UI-ready summary dict (NEW-08)."""
    p4_res = response.stage_results.get("P4")
    p4_out = p4_res.output if (p4_res is not None and isinstance(p4_res.output, dict)) else {}
    sql_val = p4_out.get("sql")
    rows_val = p4_out.get("rows") if isinstance(p4_out.get("rows"), list) else []
    row_count = p4_out.get("row_count") if isinstance(p4_out.get("row_count"), int) else len(rows_val)
    det_dict = ad_hoc_report.to_dict() if hasattr(ad_hoc_report, "to_dict") else (ad_hoc_report if isinstance(ad_hoc_report, dict) else None)
    rule_dict = rule_alignment.to_dict() if hasattr(rule_alignment, "to_dict") else (rule_alignment if isinstance(rule_alignment, dict) else None)
    val_formatted = format_validation_state(response.validation_state)
    usability_dict = compute_analytical_usability_status(
        response,
        ad_hoc_report=ad_hoc_report,
        advisory_review=advisory_review,
        rule_alignment=rule_alignment,
    )
    from context.conversation_controller import business_status_label

    formal_note = (
        val_formatted["release_state"]
        if formal_p5_applicable
        else "NOT_APPLICABLE (ad-hoc query — no pre-approved MQ2 benchmark)"
    )
    return {
        "question": response.request.user_query,
        "overall_status": response.overall_status,
        "dataset_id": response.request.dataset_id,
        "domain_context_loaded": response.domain_context_loaded,
        "domain_document_count": response.domain_document_count,
        "executed_sql": str(sql_val) if isinstance(sql_val, str) and sql_val.strip() else None,
        "result_rows": rows_val,
        "execution_meta": {
            "p4_status": p4_res.execution_status if p4_res is not None else "Not Started",
            "job_id": p4_out.get("job_id"),
            "bytes_processed": p4_out.get("bytes_processed"),
            "bytes_billed": p4_out.get("bytes_billed"),
            "row_count": row_count,
        },
        "usability": usability_dict,
        "business_status_label": business_status_label(usability_dict["status"]),
        "ad_hoc_validation": det_dict,
        "rule_alignment": rule_dict,
        "advisory_review": advisory_review if isinstance(advisory_review, dict) else None,
        "formal_p5_applicable": formal_p5_applicable,
        "formal_p5_status_note": formal_note,
        "stages": [
            format_stage_result(res)
            for res in response.stage_results.values()
        ],
        "validation": val_formatted,
        "limitations": list(response.limitations),
        "errors": [format_error(e) for e in response.errors],
    }


def sanitize_usage_records(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Strip any unexpected raw SQL or customer-level keys before rendering in Admin UI (NEW-15)."""
    forbidden = {"sql", "query", "query_text", "raw_sql", "email", "phone", "customer_id", "rows"}
    return [
        {k: v for k, v in rec.items() if k.lower() not in forbidden}
        for rec in records
    ]
