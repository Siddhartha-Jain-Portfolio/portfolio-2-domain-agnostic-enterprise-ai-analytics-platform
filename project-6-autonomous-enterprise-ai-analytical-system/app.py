"""Chat-first Enterprise AI Analytics Streamlit application (Batch 2).

Separates the clean business-user conversational experience from the Technical & Governance
diagnostics view and the protected NEW-15 Admin Usage Monitoring tab.
"""

from __future__ import annotations

import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import streamlit as st
from dotenv import load_dotenv

load_dotenv(dotenv_path=Path(__file__).resolve().parent / ".env", override=False)

from connections.bigquery_client import BigQueryClient, DEFAULT_MAX_BYTES_BILLED
from connections.cloud_budget_store import SupabaseBudgetStore, SupabaseUsageStore
from connections.daily_budget_guard import DailyBudgetGuard, SQLiteBudgetStore
from connections.gemini_client import DEFAULT_MODEL, GeminiClient
from connections.usage_logger import AdminSessionManager, UsageLogger
from context.public_controls import (
    MAX_OUTPUT_TOKENS,
    PublicControlsManager,
    SQLitePublicControlsStore,
    SupabasePublicControlsStore,
)
from context.admin_dashboard import (
    build_activity_summary,
    build_daily_budget_view,
    build_enterprise_usage_breakdown,
)
from context.business_rule_retriever import load_structured_rules_from_json, retrieve_business_rules
from context.context_manager import ContextManager
from context.conversation_controller import assess_user_message, friendly_error_message
from context.enterprise_overview import build_enterprise_overview
from context.enterprise_registry import list_approved_enterprises, resolve_enterprise_profile
from context.ux_helpers import (
    ENTERPRISE_STARTER_QUESTIONS,
    build_altair_chart,
    build_simple_table_guide_html,
    classify_failure_for_business,
    extract_business_caveats,
    extract_key_metric_cards,
    format_table_for_business,
    format_validation_summary_for_business,
    generate_follow_up_questions,
    get_enterprise_intro,
    get_starter_items,
    humanize_column_name,
    infer_reporting_basis,
    strip_embedded_follow_ups,
    summarize_rows_plain_english,
)
from engines.p1_engine import P1Engine
from engines.p2_engine import P2Engine
from engines.p3_engine import P3Engine
from engines.p4_engine import P4Engine
from engines.p5_engine import P5Engine
from orchestration.orchestrator import run_enterprise_analytics
from orchestration.workflow_manager import WorkflowManager
from projects.domain_context import load_domain_context
from ui_formatter import (
    format_analytics_response,
    format_secret_status,
    get_app_env,
    resolve_secret,
    sanitize_usage_records,
)
from validation.ad_hoc_validator import run_ad_hoc_checks
from validation.rule_alignment import StructuredRule, check_sql_rule_alignment

DEFAULT_DATASET = os.environ.get("BQ_DATASET_ID") or "nova_retail"
USAGE_DB_PATH = Path(__file__).resolve().parent / "runtime" / "usage_log.sqlite"

ENTERPRISE_INDUSTRY_LABELS: dict[str, str] = {
    "nova_retail": "Retail",
    "sidra_bank": "Banking",
    "sidra_packaging": "Manufacturing",
}


def _queue_prompt(prompt_text: str) -> None:
    """Callback for starter and follow-up buttons so the clicked question runs before chat render."""
    st.session_state.pending_starter = prompt_text


def _reset_conversation_context() -> None:
    """Clear conversation, pending clarifications, and technical state for strict isolation."""
    st.session_state.context_manager = ContextManager()
    st.session_state.workflow_manager = WorkflowManager()
    st.session_state.chat_messages = []
    st.session_state.pending_clarification = None
    st.session_state.last_analytical_question = None
    st.session_state.last_intent = None
    st.session_state.last_technical_view = None
    st.session_state.pending_starter = None


def _build_live_engine_registry(
    dataset_id: str,
    usage_logger: UsageLogger,
    budget_guard: DailyBudgetGuard | None = None,
    user_id: str = "local_user",
    public_controls: PublicControlsManager | None = None,
) -> tuple[dict[str, Any], GeminiClient]:
    """Construct P1-P5 engine registry using real GeminiClient, BigQueryClient, and shared guards."""
    secrets = _get_secrets()
    llm = GeminiClient(st_secrets=secrets, public_controls=public_controls)
    bq = BigQueryClient(
        dataset_id=dataset_id,
        usage_logger=usage_logger,
        budget_guard=budget_guard,
        user_id=user_id,
        st_secrets=secrets,
    )
    registry = {
        "P1": P1Engine(llm_client=llm),
        "P2": P2Engine(bq),
        "P3": P3Engine(llm_client=llm),
        "P4": P4Engine(bq, llm_client=llm),
        "P5": P5Engine(),
    }
    return registry, llm


def _get_secrets() -> Any:
    try:
        return st.secrets
    except Exception:  # noqa: BLE001
        return None


def _is_valid_postgres_dsn(dsn: str | None) -> bool:
    if not dsn or not isinstance(dsn, str):
        return False
    low = dsn.strip().lower()
    return low.startswith("postgresql://") or low.startswith("postgres://")


def _init_runtime_stores(
    *,
    app_env: str,
    supabase_dsn: str | None,
    admin_auth: AdminSessionManager | None,
) -> tuple[bool, str | None, UsageLogger | None, DailyBudgetGuard | None, PublicControlsManager | None]:
    """Initialize budget, usage, and public-control stores with strict hosted fail-closed semantics.

    In ``hosted`` mode, a valid ``SUPABASE_DB_URL`` is mandatory — NEVER falls back to local SQLite.
    In ``local`` mode, preserves existing SQLite stores.
    """
    if app_env == "hosted":
        if not _is_valid_postgres_dsn(supabase_dsn):
            return (
                False,
                "Hosted shared database (SUPABASE_DB_URL) is missing or invalid; live execution is blocked safely.",
                None,
                None,
                None,
            )
        dsn = str(supabase_dsn).strip()
        return (
            True,
            None,
            UsageLogger(admin_auth=admin_auth, cloud_store=SupabaseUsageStore(dsn)),
            DailyBudgetGuard(store=SupabaseBudgetStore(dsn)),
            PublicControlsManager(store=SupabasePublicControlsStore(dsn)),
        )
    return (
        True,
        None,
        UsageLogger(db_path=USAGE_DB_PATH, admin_auth=admin_auth),
        DailyBudgetGuard(store=SQLiteBudgetStore()),
        PublicControlsManager(store=SQLitePublicControlsStore()),
    )


def _init_session_state() -> None:
    if "context_manager" not in st.session_state:
        st.session_state.context_manager = ContextManager()
    if "workflow_manager" not in st.session_state:
        st.session_state.workflow_manager = WorkflowManager()
    if "session_id" not in st.session_state:
        st.session_state.session_id = "streamlit-local-session"
    if "chat_messages" not in st.session_state:
        st.session_state.chat_messages = []
    if "pending_clarification" not in st.session_state:
        st.session_state.pending_clarification = None
    if "last_analytical_question" not in st.session_state:
        st.session_state.last_analytical_question = None
    if "last_technical_view" not in st.session_state:
        st.session_state.last_technical_view = None
    if "pending_starter" not in st.session_state:
        st.session_state.pending_starter = None
    if "last_turn_in_flight" not in st.session_state:
        st.session_state.last_turn_in_flight = None
    secrets = _get_secrets()
    app_env = get_app_env(st_secrets=secrets)
    supabase_dsn = resolve_secret("SUPABASE_DB_URL", st_secrets=secrets)
    if "app_env" not in st.session_state:
        st.session_state.app_env = app_env
    if "admin_token" not in st.session_state:
        st.session_state.admin_token = None
    if "admin_failed_attempts" not in st.session_state:
        st.session_state.admin_failed_attempts = 0
    if "admin_lockout_until" not in st.session_state:
        st.session_state.admin_lockout_until = 0.0
    if "session_live_questions" not in st.session_state:
        st.session_state.session_live_questions = 0
    if "last_live_query_epoch" not in st.session_state:
        st.session_state.last_live_query_epoch = 0.0
    if "admin_auth" not in st.session_state:
        pw_hash = resolve_secret("ADMIN_PASSWORD_HASH", st_secrets=secrets)
        st.session_state.admin_auth = AdminSessionManager(password_hash=pw_hash) if pw_hash else None
    if "hosted_storage_ready" not in st.session_state or "usage_logger" not in st.session_state:
        ready, err_msg, ul, bg, pc = _init_runtime_stores(
            app_env=app_env,
            supabase_dsn=supabase_dsn,
            admin_auth=st.session_state.admin_auth,
        )
        st.session_state.hosted_storage_ready = ready
        st.session_state.hosted_storage_error = err_msg
        st.session_state.usage_logger = ul
        st.session_state.budget_guard = bg
        st.session_state.public_controls = pc
    if "gemini_session_stats" not in st.session_state:
        st.session_state.gemini_session_stats = {"calls": 0, "retries": 0, "errors": 0}


def _merge_gemini_stats(llm: GeminiClient | None) -> None:
    if llm is None or not hasattr(llm, "session_stats"):
        return
    dst = st.session_state.gemini_session_stats
    for key in ("calls", "retries", "errors"):
        dst[key] = int(dst.get(key, 0)) + int(llm.session_stats.get(key, 0))
    llm.session_stats = {"calls": 0, "retries": 0, "errors": 0}


def _execute_turn(
    raw_prompt: str,
    *,
    dataset_id: str,
    live_mode: bool,
) -> None:
    """Process one conversational turn using ContextManager and existing P1-P5 pipeline."""
    cleaned_prompt = (raw_prompt or "").strip()
    if not cleaned_prompt or st.session_state.get("last_turn_in_flight") == cleaned_prompt:
        return
    st.session_state.last_turn_in_flight = cleaned_prompt
    try:
        # Guard against accidental consecutive duplicate user messages without blocking intentional retries after an error
        msgs = st.session_state.chat_messages
        if not (msgs and msgs[-1].get("role") == "user" and msgs[-1].get("content") == cleaned_prompt):
            msgs.append({"role": "user", "content": cleaned_prompt})
        _process_turn_inner(cleaned_prompt, dataset_id=dataset_id, live_mode=live_mode)
    finally:
        st.session_state.last_turn_in_flight = None


def _process_turn_inner(
    raw_prompt: str,
    *,
    dataset_id: str,
    live_mode: bool,
) -> None:
    """Execute routing and analytical pipeline for an accepted user prompt."""

    profile = resolve_enterprise_profile(dataset_id)
    domain_folder = profile.domain_folder if (profile.domain_folder and profile.domain_folder.exists()) else None
    domain_name = profile.display_name if domain_folder is not None else None
    decision = assess_user_message(
        raw_prompt,
        pending=st.session_state.pending_clarification,
        last_question=st.session_state.last_analytical_question,
        last_intent=st.session_state.get("last_intent"),
        domain_folder=domain_folder,
    )
    if decision.clear_pending:
        st.session_state.pending_clarification = None
    if decision.new_pending is not None:
        st.session_state.pending_clarification = decision.new_pending

    if decision.action in ("clarify", "unanswerable", "cancel"):
        st.session_state.chat_messages.append(
            {
                "role": "assistant",
                "content": decision.message,
                "status_label": None,
                "reporting_basis": None,
                "rows": [],
                "assumptions": [],
                "caveats": [],
                "observations": [],
                "follow_ups": decision.sub_questions,
                "follow_up_heading": "You could explore instead:" if decision.action in ("unanswerable", "clarify") and decision.sub_questions else "Explore next:",
                "technical_view": None,
                "question_text": raw_prompt,
            }
        )
        return

    st.session_state.last_intent = decision.intent
    use_public_controls = live_mode and st.session_state.get("app_env") == "hosted"
    if use_public_controls and not st.session_state.get("hosted_storage_ready", False):
        st.session_state.chat_messages.append(
            {
                "role": "assistant",
                "content": st.session_state.get("hosted_storage_error")
                or "Hosted shared storage is unavailable; live execution is blocked safely.",
                "status_label": "Storage unavailable",
                "failure_tone": "warning",
                "rows": [],
                "assumptions": [],
                "caveats": [],
                "observations": [],
                "follow_ups": [],
                "technical_view": None,
                "question_text": decision.resolved_question,
            }
        )
        return
    controls_mgr: PublicControlsManager | None = st.session_state.get("public_controls") if use_public_controls else None
    if use_public_controls and controls_mgr is not None:
        settings = controls_mgr.get_settings()
        now_ep = time.monotonic()
        if not settings.public_live_queries_enabled:
            st.session_state.chat_messages.append(
                {
                    "role": "assistant",
                    "content": "Public live queries are currently paused by the administrator. You can still explore enterprise documentation and table guides.",
                    "status_label": "Live queries paused",
                    "failure_tone": "info",
                    "rows": [],
                    "assumptions": [],
                    "caveats": [],
                    "observations": [],
                    "follow_ups": [],
                    "technical_view": None,
                    "question_text": decision.resolved_question,
                }
            )
            return
        if st.session_state.session_live_questions >= settings.max_live_questions_per_session:
            st.session_state.chat_messages.append(
                {
                    "role": "assistant",
                    "content": f"You have reached the live-question limit for this browser session ({settings.max_live_questions_per_session}). You can still explore documentation and table guides.",
                    "status_label": "Session limit reached",
                    "failure_tone": "info",
                    "rows": [],
                    "assumptions": [],
                    "caveats": [],
                    "observations": [],
                    "follow_ups": [],
                    "technical_view": None,
                    "question_text": decision.resolved_question,
                }
            )
            return
        elapsed = now_ep - float(st.session_state.get("last_live_query_epoch") or 0.0)
        if st.session_state.last_live_query_epoch and elapsed < settings.query_cooldown_seconds:
            wait_s = max(1, int(round(settings.query_cooldown_seconds - elapsed)))
            st.session_state.chat_messages.append(
                {
                    "role": "assistant",
                    "content": f"Please wait {wait_s} second(s) before submitting another live question.",
                    "status_label": "Cooldown active",
                    "failure_tone": "info",
                    "rows": [],
                    "assumptions": [],
                    "caveats": [],
                    "observations": [],
                    "follow_ups": [],
                    "technical_view": None,
                    "question_text": decision.resolved_question,
                }
            )
            return
        allowed_q, q_msg = controls_mgr.reserve_public_question()
        if not allowed_q:
            st.session_state.chat_messages.append(
                {
                    "role": "assistant",
                    "content": q_msg,
                    "status_label": "Daily limit reached",
                    "failure_tone": "info",
                    "rows": [],
                    "assumptions": [],
                    "caveats": [],
                    "observations": [],
                    "follow_ups": [],
                    "technical_view": None,
                    "question_text": decision.resolved_question,
                }
            )
            return
        st.session_state.session_live_questions += 1
        st.session_state.last_live_query_epoch = now_ep

    if decision.intent == "knowledge":
        from context.knowledge_responder import answer_enterprise_knowledge_question

        llm_for_knowledge = (
            GeminiClient(st_secrets=_get_secrets(), public_controls=controls_mgr)
            if live_mode
            else None
        )
        k_resp = answer_enterprise_knowledge_question(
            decision.resolved_question,
            domain_folder,
            domain_name=domain_name,
            llm_client=llm_for_knowledge,
        )
        _merge_gemini_stats(llm_for_knowledge)
        k_follow_ups = generate_follow_up_questions(
            dataset_id,
            decision.resolved_question,
            rows=[],
            intent="knowledge",
        )
        st.session_state.chat_messages.append(
            {
                "role": "assistant",
                "content": k_resp.answer_markdown,
                "status_label": "Enterprise guidance",
                "reporting_basis": infer_reporting_basis(dataset_id, decision.resolved_question),
                "rows": [],
                "assumptions": [],
                "caveats": [],
                "observations": [],
                "follow_ups": k_follow_ups,
                "sources": list(k_resp.sources),
                "technical_view": None,
                "question_text": decision.resolved_question,
            }
        )
        return

    combined_knowledge_note = ""
    if decision.intent == "combined" and domain_folder is not None:
        from context.knowledge_responder import answer_enterprise_knowledge_question

        ck = answer_enterprise_knowledge_question(
            decision.resolved_question,
            domain_folder,
            domain_name=domain_name,
            llm_client=None,
        )
        if ck.sources:
            combined_knowledge_note = "**Documented Sources:** " + "; ".join(ck.sources[:4]) + "\n\n"

    registry = None
    llm_for_summary = None
    if live_mode:
        registry, llm_for_summary = _build_live_engine_registry(
            dataset_id,
            st.session_state.usage_logger,
            budget_guard=st.session_state.budget_guard,
            user_id=st.session_state.session_id,
            public_controls=controls_mgr,
        )
    resp = run_enterprise_analytics(
        user_query=decision.resolved_question,
        dataset_id=dataset_id,
        domain_folder=domain_folder,
        domain_name=domain_name,
        session_id=st.session_state.session_id,
        context_manager=st.session_state.context_manager,
        workflow_manager=st.session_state.workflow_manager,
        workflow_id=f"wf-{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')}",
        engine_registry=registry,
        allow_sql_execution=bool(live_mode),
        post_p4_validator=None,
    )

    p4_res = resp.stage_results.get("P4")
    ad_hoc_report = (
        run_ad_hoc_checks(decision.resolved_question, p4_res, max_bytes_billed=DEFAULT_MAX_BYTES_BILLED)
        if p4_res is not None
        else None
    )
    rule_pkg = None
    rule_alignment = None
    p4_out = p4_res.output if (p4_res is not None and isinstance(p4_res.output, dict)) else {}
    p4_rows = p4_out.get("rows") if isinstance(p4_out.get("rows"), list) else []
    if domain_folder is not None:
        try:
            dom_bundle = load_domain_context(domain_folder, domain_name=domain_name)
            rule_pkg = retrieve_business_rules(decision.resolved_question, dom_bundle, max_chars=4000)
            sdir = domain_folder / "structured"
            prefixed_rules = sorted(sdir.glob("*_business_rules_structured.json")) if sdir.is_dir() else []
            if prefixed_rules:
                rules_path = prefixed_rules[0]
            elif (sdir / "business_rules_structured.json").exists():
                rules_path = sdir / "business_rules_structured.json"
            else:
                rules_path = domain_folder / "business_rules_structured.json"
            raw_rules = load_structured_rules_from_json(rules_path)
            structured_rules = [StructuredRule.from_dict(r) for r in raw_rules]
            rule_alignment = check_sql_rule_alignment(
                decision.resolved_question,
                str(p4_out.get("sql") or ""),
                structured_rules,
                retrieval_complete=rule_pkg.retrieval_complete,
                omitted_mandatory_refs=rule_pkg.omitted_mandatory_refs,
                prose_rules_available=bool(rule_pkg.selected_chunks),
            )
        except Exception:  # noqa: BLE001
            rule_alignment = None

    advisory_review = None
    if live_mode and llm_for_summary is not None and p4_res is not None and p4_res.execution_status == "Completed" and p4_rows:
        p1_out = resp.stage_results["P1"].output if "P1" in resp.stage_results else None
        p2_out = resp.stage_results["P2"].output if "P2" in resp.stage_results else None
        p3_out = resp.stage_results["P3"].output if "P3" in resp.stage_results else None
        p2_brief = {k: v for k, v in p2_out.items() if k != "columns_by_table"} if isinstance(p2_out, dict) else p2_out
        try:
            advisory_review = llm_for_summary.summarize_analytical_result(
                decision.resolved_question,
                str(p4_out.get("sql") or ""),
                p4_rows,
                "NOT_APPLICABLE (ad-hoc query — no pre-approved MQ2 benchmark)",
                p1_context=json.dumps(p1_out, default=str)[:1000] if p1_out is not None else None,
                p2_context=json.dumps(p2_brief, default=str)[:1000] if p2_brief is not None else None,
                p3_context=json.dumps(p3_out, default=str)[:1000] if p3_out is not None else None,
                conventions_text=rule_pkg.conventions_text if rule_pkg is not None else None,
                rule_alignment=rule_alignment.to_dict() if rule_alignment is not None else None,
                deterministic_findings=ad_hoc_report.to_dict() if ad_hoc_report is not None else None,
                return_structured=True,
            )
        except Exception:  # noqa: BLE001
            advisory_review = {
                "summary_markdown": "",
                "alignment_status": "INCONCLUSIVE",
                "concerns": [],
                "caveats": ["An AI-generated summary is temporarily unavailable. Your retrieved data is shown below."],
                "observations": [],
                "recommended_follow_up_checks": [],
            }
    _merge_gemini_stats(llm_for_summary)

    view = format_analytics_response(
        resp,
        ad_hoc_report=ad_hoc_report,
        advisory_review=advisory_review,
        rule_alignment=rule_alignment,
        formal_p5_applicable=False,
    )
    st.session_state.last_technical_view = view
    if p4_res is not None and p4_res.execution_status == "Completed":
        st.session_state.last_analytical_question = decision.resolved_question

    usability = view["usability"]
    b_status = view.get("business_status_label") or "Answered with notes"
    retry_question: str | None = None
    failure_tone: str | None = None
    if usability["status"] == "BLOCKED_OR_FAILED":
        raw_err = view["errors"][0]["message"] if view["errors"] else usability["label"]
        fview = classify_failure_for_business(raw_err, live_mode=live_mode)
        content = fview.message
        failure_tone = fview.tone
        retry_question = decision.resolved_question if fview.can_retry else None
    elif usability["status"] == "ANSWERED_ZERO_ROWS":
        content = "No matching records were found for those filters. Try widening the date range or adjusting the criteria."
    elif isinstance(advisory_review, dict) and advisory_review.get("summary_markdown"):
        cleaned_summary = strip_embedded_follow_ups(advisory_review["summary_markdown"])
        content = cleaned_summary or summarize_rows_plain_english(view["result_rows"], decision.resolved_question)
    elif view["result_rows"]:
        content = summarize_rows_plain_english(view["result_rows"], decision.resolved_question)
    else:
        fview = classify_failure_for_business("", live_mode=live_mode)
        content = fview.message
        failure_tone = fview.tone
        retry_question = decision.resolved_question if fview.can_retry else None

    raw_caveats: list[str] = []
    observations: list[str] = []
    if isinstance(advisory_review, dict):
        raw_caveats.extend(advisory_review.get("caveats") or [])
        observations.extend(advisory_review.get("observations") or [])
    caveats = extract_business_caveats(raw_caveats, usability_status=usability["status"])

    advisory_follow_ups = (
        list(advisory_review.get("recommended_follow_up_checks") or [])
        if isinstance(advisory_review, dict)
        else []
    )
    follow_ups = (
        []
        if usability["status"] == "BLOCKED_OR_FAILED"
        else generate_follow_up_questions(
            dataset_id,
            decision.resolved_question,
            rows=view["result_rows"],
            intent=decision.intent,
            existing_follow_ups=advisory_follow_ups if advisory_follow_ups else None,
        )
    )
    reporting_basis = infer_reporting_basis(
        dataset_id,
        decision.resolved_question,
        executed_sql=view.get("executed_sql"),
        has_rows=bool(view["result_rows"]),
    )
    if combined_knowledge_note:
        content = combined_knowledge_note + (content or "")
    st.session_state.chat_messages.append(
        {
            "role": "assistant",
            "content": content,
            "status_label": b_status,
            "usability_status": usability["status"],
            "failure_tone": failure_tone,
            "retry_question": retry_question,
            "reporting_basis": reporting_basis,
            "rows": view["result_rows"],
            "assumptions": list(decision.assumptions),
            "caveats": caveats,
            "observations": observations,
            "follow_ups": follow_ups,
            "technical_view": view,
            "question_text": decision.resolved_question,
        }
    )


def _render_validation_summary(view: dict[str, Any], *, detailed: bool = False) -> None:
    """Render concise plain-English reliability summary; full technical details only when requested."""
    summary = format_validation_summary_for_business(view)
    if summary.tone == "success":
        st.success(summary.headline)
    elif summary.tone == "warning":
        st.warning(summary.headline)
    else:
        st.error(summary.headline)

    if summary.plain_summary_lines:
        st.markdown("\n".join(f"- {ln}" for ln in summary.plain_summary_lines))

    if detailed:
        v_col1, v_col2, v_col3 = st.columns(3)
        with v_col1:
            st.markdown("**Verified**")
            if summary.verified_items:
                st.markdown("\n".join(f"- {item}" for item in summary.verified_items))
            else:
                st.caption("None.")
        with v_col2:
            st.markdown("**Needs Review / N/A**")
            if summary.review_items:
                st.markdown("\n".join(f"- {item}" for item in summary.review_items))
            else:
                st.caption("None.")
        with v_col3:
            st.markdown("**Flagged Issues**")
            if summary.unresolved_items:
                st.markdown("\n".join(f"- {item}" for item in summary.unresolved_items))
            else:
                st.caption("None.")
        st.caption(
            " · ".join(f"{k}: **{v}**" for k, v in summary.formal_p5_summary.items())
        )


def _render_assistant_message(msg: dict[str, Any], *, msg_idx: int, is_latest: bool, dataset_id: str) -> None:
    """Render an assistant turn in strict conversational order across all enterprises:

      1. Main written answer (never contains embedded follow-ups)
      2. Key findings / observations (KPI metric cards + grounded observations)
      3. Chart or table (clean Chart | Table toggle)
      4. Assumptions & important business caveats (where relevant)
      5. Reporting period & calculation basis (plus collapsed SQL / Sources)
      6. Follow-up questions (ALWAYS strictly at the end!)
    """
    failure_tone = msg.get("failure_tone")
    if failure_tone == "error":
        st.error(msg["content"])
    elif failure_tone == "info":
        st.info(msg["content"])
    elif failure_tone == "warning":
        st.warning(msg["content"])
    else:
        st.markdown(strip_embedded_follow_ups(msg["content"]))

    # One-click retry button on transient failures (preserves full conversation!)
    retry_q = msg.get("retry_question")
    if retry_q and is_latest:
        st.button(
            "Try again",
            key=f"retry_{dataset_id}_{msg_idx}",
            on_click=_queue_prompt,
            args=(retry_q,),
        )

    rows = msg.get("rows") or []

    # 2. Key findings / observations
    kpi_cards = extract_key_metric_cards(rows)
    if kpi_cards:
        m_cols = st.columns(len(kpi_cards))
        for col_obj, (lbl, val_str) in zip(m_cols, kpi_cards):
            col_obj.metric(label=humanize_column_name(lbl), value=val_str)

    if msg.get("observations"):
        st.markdown("\n".join(f"- {obs}" for obs in msg["observations"]))

    # 3. Chart | Table clean toggle (no duplicated stacked chart + table clutter!)
    if rows:
        chart = build_altair_chart(rows, msg.get("question_text") or "")
        if chart is not None:
            view_mode = st.radio(
                "View",
                options=["Chart", "Table"],
                horizontal=True,
                label_visibility="collapsed",
                key=f"view_toggle_{dataset_id}_{msg_idx}",
            )
            if view_mode == "Chart":
                st.altair_chart(chart, width="stretch")
            else:
                st.dataframe(format_table_for_business(rows), width="stretch", hide_index=True)
        else:
            st.dataframe(format_table_for_business(rows), width="stretch", hide_index=True)

    # 4. Assumptions & important business caveats
    if msg.get("assumptions"):
        st.caption("Context: " + " · ".join(msg["assumptions"]))
    if msg.get("caveats"):
        if msg.get("usability_status") == "ANSWERED_WITH_CONCERNS":
            st.warning("\n".join(f"- {c}" for c in msg["caveats"]))
        else:
            st.caption("Keep in mind: " + " · ".join(msg["caveats"]))

    # 5. Reporting period & calculation basis (plus collapsed SQL / Sources)
    tech_view = msg.get("technical_view")
    if isinstance(tech_view, dict) and tech_view.get("executed_sql"):
        if msg.get("reporting_basis"):
            st.caption(msg["reporting_basis"])
        with st.expander("View how this answer was calculated", expanded=False):
            st.code(tech_view["executed_sql"], language="sql")

    sources = msg.get("sources") or []
    if sources:
        with st.expander("Source documents", expanded=False):
            st.markdown("\n".join(f"- `{s}`" for s in sources[:6]))

    # 6. Follow-up questions — ALWAYS strictly last!
    follow_ups = msg.get("follow_ups") or []
    if follow_ups and is_latest:
        st.caption(msg.get("follow_up_heading") or "Explore next:")
        fu_cols = st.columns(min(3, len(follow_ups)))
        for f_idx, fq in enumerate(follow_ups[:3]):
            fu_cols[f_idx].button(
                fq,
                key=f"followup_{dataset_id}_{msg_idx}_{f_idx}",
                use_container_width=True,
                on_click=_queue_prompt,
                args=(fq,),
            )


def _render_explore_data_tab(dataset_id: str, overview: Any) -> None:
    """Dedicated storytelling data guide separated cleanly from the main chat screen."""
    industry = ENTERPRISE_INDUSTRY_LABELS.get(dataset_id, "Enterprise")
    intro = get_enterprise_intro(dataset_id, overview.display_name, industry)

    st.subheader(f"{intro.display_name} — Data Overview")
    st.markdown(f"**{intro.tagline}**")
    col_a, col_b = st.columns(2)
    with col_a:
        st.markdown(f"**About the business**\n\n{intro.what_it_does}")
    with col_b:
        st.markdown(f"**What you can explore**\n\n{intro.questions_you_can_explore}")
    st.caption(intro.reporting_note)

    st.divider()
    st.markdown(f"#### What information is available ({len(overview.table_details)} tables)")
    if not overview.table_details:
        st.caption("No schema metadata available.")
        return
    st.markdown(build_simple_table_guide_html(overview.table_details), unsafe_allow_html=True)

    st.markdown("#### Explore a specific table")
    table_names = [d["table_name"] for d in overview.table_details]
    selected_tbl = st.selectbox(
        "Choose a table to see key fields and business notes",
        options=table_names,
        key=f"table_guide_select_{dataset_id}",
    )
    detail = next((d for d in overview.table_details if d["table_name"] == selected_tbl), None)
    if detail:
        cat = detail.get("business_category") or "Core Data"
        st.caption(f"Business area: **{cat}**")
        c1, c2 = st.columns(2)
        with c1:
            st.markdown("**Key information recorded**")
            if detail["key_columns"]:
                st.markdown(
                    "\n".join(f"- **{humanize_column_name(k)}**: {v}" for k, v in detail["key_columns"].items())
                )
            else:
                st.caption("Column descriptions are not yet documented for this table.")
        with c2:
            if detail["allowed_enums"] or detail["logical_constraints"]:
                st.markdown("**Common values & rules**")
                for ek, evals in detail["allowed_enums"].items():
                    vals_str = ", ".join(str(x) for x in evals)
                    st.markdown(f"- **{humanize_column_name(ek)}**: {vals_str}")
                for lc in detail["logical_constraints"]:
                    rule_txt = lc.get("rule") if isinstance(lc, dict) else str(lc)
                    st.markdown(f"- Rule: `{rule_txt}`")
            related = [
                r for r in overview.relationships
                if r["from_table"] == selected_tbl or r["to_table"] == selected_tbl
            ]
            if related:
                st.markdown("**Connects with**")
                unique_links = sorted({
                    r["to_table"] if r["from_table"] == selected_tbl else r["from_table"]
                    for r in related
                })
                st.markdown(", ".join(f"`{t}`" for t in unique_links))

        biz_caveats = detail.get("business_caveats") or []
        if biz_caveats:
            st.info("**Good to know:** " + " · ".join(biz_caveats))


def main() -> None:
    st.set_page_config(page_title="Project 6 — Enterprise AI Analytics", layout="wide")
    st.markdown(
        """
        <style>
        .stButton > button,
        .stButton > button * {
            white-space: normal !important;
            word-wrap: break-word !important;
            overflow-wrap: anywhere !important;
            text-overflow: unset !important;
            text-align: left !important;
            height: auto !important;
            line-height: 1.35 !important;
        }
        .stButton > button {
            min-height: 2.8rem !important;
            padding: 0.5rem 0.75rem !important;
        }
        /* Keep existing conversation readable instead of dimming darkly during Streamlit reruns */
        [data-stale="true"] {
            opacity: 0.9 !important;
            transition: opacity 0.15s ease-out !important;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )
    _init_session_state()
    secrets = _get_secrets()

    st.caption("Enterprise AI Analytics")

    with st.sidebar:
        st.header("Workspace")
        approved_profiles = list_approved_enterprises()
        approved_ids = [p.dataset_id for p in approved_profiles]
        default_idx = approved_ids.index(DEFAULT_DATASET) if DEFAULT_DATASET in approved_ids else 0
        dataset_id = st.selectbox(
            "Enterprise Dataset",
            options=approved_ids,
            index=default_idx,
            format_func=lambda ds: (
                f"{resolve_enterprise_profile(ds).display_name} ({ENTERPRISE_INDUSTRY_LABELS[ds]})"
                if ds in ENTERPRISE_INDUSTRY_LABELS
                else f"{resolve_enterprise_profile(ds).display_name}"
            ),
        )
        if st.session_state.get("active_dataset_id") != dataset_id:
            if st.session_state.get("active_dataset_id") is not None:
                _reset_conversation_context()
            st.session_state.active_dataset_id = dataset_id
        live_mode = st.checkbox(
            "Enable Live Mode",
            value=False,
            help="Turn on to run live questions against BigQuery and Gemini (100 MB safety cap per query).",
        )
        if st.button("New Conversation", use_container_width=True):
            _reset_conversation_context()
            st.rerun()
        with st.expander("Connection details", expanded=False):
            st.caption(f"GEMINI_API_KEY: {format_secret_status('GEMINI_API_KEY', st_secrets=secrets)}")
            st.caption("Cloud Log Sync: DISABLED")
            st.caption(f"Query safety limit: {DEFAULT_MAX_BYTES_BILLED // (1024 * 1024)} MB")

    active_profile = resolve_enterprise_profile(dataset_id)
    overview = build_enterprise_overview(active_profile.domain_folder, active_profile.display_name)
    intro = get_enterprise_intro(dataset_id, overview.display_name, ENTERPRISE_INDUSTRY_LABELS.get(dataset_id, "Enterprise"))

    tab_chat, tab_data, tab_tech, tab_admin = st.tabs(
        ["Ask Analytics", "Explore Data", "Technical & Governance", "Admin Usage"]
    )

    with tab_chat:
        # Calm, compact enterprise welcome sitting naturally above the conversation
        st.markdown(f"### {intro.display_name}")
        st.caption(f"{intro.tagline}  ·  {intro.reporting_note}")

        pending_click = st.session_state.pop("pending_starter", None)
        if not st.session_state.chat_messages and not pending_click:
            st.write("What would you like to explore?")
            starter_items = get_starter_items(dataset_id)
            cols = st.columns(2)
            for idx, item in enumerate(starter_items):
                with cols[idx % 2]:
                    st.button(
                        item.question,
                        key=f"starter_{dataset_id}_{idx}",
                        use_container_width=True,
                        on_click=_queue_prompt,
                        args=(item.question,),
                    )

        # Render existing conversation inside a dedicated container positioned ABOVE st.chat_input
        chat_container = st.container()
        with chat_container:
            existing_count = len(st.session_state.chat_messages)
            for msg_idx, msg in enumerate(st.session_state.chat_messages):
                with st.chat_message(msg["role"]):
                    if msg["role"] == "assistant":
                        _render_assistant_message(
                            msg,
                            msg_idx=msg_idx,
                            is_latest=(msg_idx == existing_count - 1 and not pending_click),
                            dataset_id=dataset_id,
                        )
                    else:
                        st.markdown(msg["content"])

        # st.chat_input ALWAYS stays pinned at the bottom below chat_container
        typed_prompt = st.chat_input(
            f"Ask a business question about {intro.display_name}...",
            key=f"chat_input_{dataset_id}",
        )
        active_prompt = pending_click or typed_prompt
        if active_prompt:
            with chat_container:
                with st.chat_message("user"):
                    st.markdown(active_prompt)
                with st.chat_message("assistant"):
                    with st.spinner("Working on your answer..."):
                        _execute_turn(active_prompt, dataset_id=dataset_id, live_mode=bool(live_mode))
                    new_idx = len(st.session_state.chat_messages) - 1
                    if new_idx >= 0 and st.session_state.chat_messages[new_idx].get("role") == "assistant":
                        _render_assistant_message(
                            st.session_state.chat_messages[new_idx],
                            msg_idx=new_idx,
                            is_latest=True,
                            dataset_id=dataset_id,
                        )

    with tab_data:
        _render_explore_data_tab(dataset_id, overview)

    with tab_tech:
        st.subheader("Technical & Governance Details")
        view = st.session_state.last_technical_view
        if view is None:
            st.info("Submit an analytical question to view execution SQL, cost, and validation details.")
        else:
            _render_validation_summary(view, detailed=True)
            exec_meta = view["execution_meta"]
            cap_mb = DEFAULT_MAX_BYTES_BILLED // (1024 * 1024)
            st.write(f"**Model:** `{DEFAULT_MODEL}` | **Cost Cap:** `{cap_mb} MB` ({DEFAULT_MAX_BYTES_BILLED} B)")
            st.write(
                f"**Execution Status:** `{exec_meta['p4_status']}` | "
                f"**Job ID:** `{exec_meta.get('job_id') or 'N/A'}` | "
                f"**Bytes Processed:** `{exec_meta.get('bytes_processed') if exec_meta.get('bytes_processed') is not None else 'N/A'}` | "
                f"**Bytes Billed:** `{exec_meta.get('bytes_billed') if exec_meta.get('bytes_billed') is not None else 'N/A'}`"
            )
            if view["executed_sql"]:
                st.write("**Executed Read-Only SQL**")
                st.code(view["executed_sql"], language="sql")
            if view.get("rule_alignment"):
                ra = view["rule_alignment"]
                st.write(f"**Enterprise Business-Rule Alignment:** `{ra['overall_state']}`")
                if ra.get("findings"):
                    st.dataframe(ra["findings"], width="stretch")
                if ra.get("limitations"):
                    st.info("\n".join(f"- {lim}" for lim in ra["limitations"]))
            if view.get("ad_hoc_validation"):
                st.write("**Layer 1 — Deterministic Ad-Hoc Checks**")
                st.dataframe(view["ad_hoc_validation"]["checks"], width="stretch")
            if view["errors"]:
                st.error("\n".join(f"- [{e['stage']}] {e['message']}" for e in view["errors"]))

    with tab_admin:
        st.subheader("Admin Usage & Budget Monitoring")
        auth: AdminSessionManager | None = st.session_state.admin_auth
        logger: UsageLogger = st.session_state.usage_logger
        budget_guard: DailyBudgetGuard = st.session_state.budget_guard

        if auth is None:
            st.warning("Admin access is disabled (ADMIN_PASSWORD_HASH not configured).")
            return
        if logger is None or budget_guard is None:
            st.error(
                st.session_state.get("hosted_storage_error")
                or "Hosted shared storage is not configured; Admin Usage is unavailable."
            )
            return

        if st.session_state.admin_token is None:
            lock_until = float(st.session_state.get("admin_lockout_until") or 0.0)
            if time.monotonic() < lock_until:
                wait_min = max(1, int((lock_until - time.monotonic() + 59) // 60))
                st.error(f"Too many failed login attempts. Try again in about {wait_min} minute(s).")
                return
            pw = st.text_input("Admin Password", type="password")
            if st.button("Sign In"):
                try:
                    st.session_state.admin_token = auth.login(pw)
                    st.session_state.admin_failed_attempts = 0
                    st.session_state.admin_lockout_until = 0.0
                    st.rerun()
                except PermissionError:
                    st.session_state.admin_failed_attempts = int(st.session_state.get("admin_failed_attempts") or 0) + 1
                    if st.session_state.admin_failed_attempts >= 5:
                        st.session_state.admin_lockout_until = time.monotonic() + 15 * 60
                        st.error("Too many failed login attempts. Login locked for 15 minutes.")
                    else:
                        st.error("Authentication failed.")
            return

        if st.button("Sign Out"):
            auth.logout(st.session_state.admin_token)
            st.session_state.admin_token = None
            st.rerun()

        try:
            month_key = datetime.now(timezone.utc).strftime("%Y-%m")
            summary = logger.get_monthly_summary(st.session_state.admin_token, month_key)
            all_records = sanitize_usage_records(logger.get_usage_records(st.session_state.admin_token, limit=1000))
            records = all_records[:200]

            # A. Shared Daily Budget Overview (existing DailyBudgetGuard — local SQLite dev store)
            st.markdown("#### Shared Daily Budget (10 GiB Across All Three Enterprises)")
            try:
                snap = budget_guard.get_snapshot()
                bview = build_daily_budget_view(snap)
                m1, m2, m3, m4 = st.columns(4)
                m1.metric("Daily Limit (Shared)", bview["daily_limit_human"])
                m2.metric("Confirmed Billed", bview["confirmed_human"])
                m3.metric("Active Reserved", bview["reserved_human"])
                m4.metric("Remaining Available", bview["remaining_human"])

                st.progress(bview["progress_ratio"], text=f"UTC Day {bview['date_utc']} · {bview['usage_pct']:.2f}% committed · State: {bview['state_label']}")
                if bview["state_tone"] == "error":
                    st.error(f"Budget state: **{bview['state_label']}** — new queries are paused until 00:00 UTC reset.")
                elif bview["state_tone"] == "warning":
                    st.warning(f"Budget state: **{bview['state_label']}** — approaching daily shared allowance.")
                if bview["is_over_budget"] or bview["confirmed_overage_bytes"] > 0:
                    st.error(
                        f"Overage detected: Confirmed overage **{bview['confirmed_overage_human']}** · "
                        f"Committed overage **{bview['committed_overage_human']}**."
                    )
                st.caption(bview["reset_note"])
                st.caption(
                    bview["soft_cap_note"]
                    + " Tracks queries executed through the Stage 4 budget guard only (does not retroactively import earlier usage_log.sqlite rows). "
                    + "Local persistence: `SQLiteBudgetStore` (single-host dev only — see Cloud Persistence Readiness doc)."
                )
            except Exception as exc:  # noqa: BLE001
                st.warning(f"Daily budget snapshot unavailable: {exc}")

            st.divider()

            # B. Enterprise Usage Breakdown (shared pool — NOT separate budgets!)
            st.markdown("#### Enterprise Usage Breakdown")
            st.caption(
                f"All three enterprises share the single 10 GiB daily pool shown above — these are not separate budgets. "
                f"Aggregated from {len(all_records)} logged event(s) in usage_log.sqlite (includes billed metadata calls; Raw Monthly Summary below counts SQL queries only)."
            )
            ent_rows = build_enterprise_usage_breakdown(all_records, approved_ids)
            ent_display = [{k: v for k, v in r.items() if k != "billed_bytes"} for r in ent_rows]
            st.dataframe(ent_display, width="stretch", hide_index=True)

            st.divider()

            # C. Query & System Activity
            st.markdown("#### Query & System Activity")
            act = build_activity_summary(all_records, gemini_stats=st.session_state.get("gemini_session_stats"))
            c = act["counts"]
            a1, a2, a3, a4, a5, a6 = st.columns(6)
            a1.metric("SQL Queries", c["sql_queries"])
            a2.metric("Succeeded", c["succeeded"])
            a3.metric("BQ Failures", c["failed_bq"])
            a4.metric("Blocked", c["blocked"])
            a5.metric("Dry-Runs", c["dry_runs"])
            a6.metric("Metadata Calls", c["metadata_calls"])
            if c["stats_unavailable"] > 0:
                st.warning(
                    f"**{c['stats_unavailable']}** executed query/queries had unavailable BigQuery billing stats "
                    "(reservations remain active until resolved)."
                )

            g = act["gemini"]
            if g["tracked"]:
                st.caption(
                    f"Gemini (current session): **{g['calls']}** call(s) · **{g['retries']}** retry/retries · **{g['errors']}** error(s). {g['note']}"
                )
            else:
                st.caption(g["note"])

            trend = act["daily_trend"]
            if len(trend) >= 2:
                try:
                    import altair as alt
                    import pandas as pd

                    df_t = pd.DataFrame(trend)
                    chart_t = (
                        alt.Chart(df_t)
                        .mark_line(point=True, strokeWidth=2.5)
                        .encode(
                            x=alt.X("date_utc:N", title="UTC Date"),
                            y=alt.Y("billed_mib:Q", title="Confirmed Billed (MiB)"),
                            tooltip=["date_utc", "sql_queries", "billed_mib"],
                        )
                        .properties(title="Daily Billed Usage Trend (MiB)", height=240)
                    )
                    st.altair_chart(chart_t, width="stretch")
                except Exception:  # noqa: BLE001
                    pass

            st.divider()

            # D. Metadata-only Records + optional raw monthly summary
            st.markdown("#### Recent Usage Records (Metadata Only — No Raw SQL or Customer Data)")
            if records:
                st.dataframe(records, width="stretch", hide_index=True)
            else:
                st.info("No usage records have been logged yet.")

            with st.expander("Raw Monthly Summary (Technical)", expanded=False):
                st.json(summary)

            st.divider()

            # E. Owner-Configurable Public Usage Controls (Stage 5 M4)
            st.markdown("#### Public Usage Controls")
            controls_mgr: PublicControlsManager = st.session_state.public_controls
            try:
                snap_ctrl = controls_mgr.get_status_snapshot()
                cur_s = snap_ctrl["settings"]
                cur_u = snap_ctrl["usage"]

                u1, u2, u3, u4 = st.columns(4)
                u1.metric("Live Questions Today (UTC)", f"{cur_u['live_questions_today']} / {cur_s['global_daily_question_limit']}")
                u2.metric("Gemini Attempts Today (UTC)", f"{cur_u['gemini_attempts_today']} / {cur_s['global_daily_gemini_attempt_limit']}")
                u3.metric("Rolling 60s RPM", f"{cur_u['rolling_rpm']} / {cur_s['rpm_soft_limit']}")
                u4.metric("Rolling 60s TPM", f"{cur_u['rolling_tpm']:,} / {cur_s['tpm_soft_limit']:,}")
                st.caption("App counters & BigQuery budget reset at 00:00 UTC. Google AI Studio Gemini RPD resets at midnight Pacific Time (PT).")

                with st.form("public_usage_controls_form"):
                    st.markdown("**1. Public Access Controls**")
                    c_enabled = st.toggle("Enable Public Live Queries", value=bool(cur_s["public_live_queries_enabled"]))
                    pc1, pc2 = st.columns(2)
                    c_sess = pc1.number_input("Max Live Questions / Browser Session", min_value=1, max_value=50, value=int(cur_s["max_live_questions_per_session"]), step=1)
                    c_cool = pc2.number_input("Cooldown Between Queries (seconds)", min_value=5, max_value=120, value=int(cur_s["query_cooldown_seconds"]), step=1)

                    st.markdown("**2. Gemini Usage Controls**")
                    gc1, gc2 = st.columns(2)
                    c_qday = gc1.number_input("Global Daily Visitor-Question Limit (UTC)", min_value=0, max_value=500, value=int(cur_s["global_daily_question_limit"]), step=1)
                    c_gday = gc2.number_input("Global Daily Gemini-Attempt Limit (UTC)", min_value=0, max_value=2000, value=int(cur_s["global_daily_gemini_attempt_limit"]), step=1)
                    gc3, gc4, gc5 = st.columns(3)
                    c_rpm = gc3.number_input("Rolling 60s RPM Soft Limit", min_value=0, max_value=200, value=int(cur_s["rpm_soft_limit"]), step=1)
                    c_tpm = gc4.number_input("Rolling 60s TPM Soft Limit", min_value=0, max_value=500000, value=int(cur_s["tpm_soft_limit"]), step=1000)
                    c_ret = gc5.number_input("Public Max Retries / Call", min_value=0, max_value=2, value=int(cur_s["public_max_retries_per_call"]), step=1)

                    st.markdown("**3. Locked Architectural Safeguards (Code-Only — Read-Only)**")
                    st.caption(
                        f"Per-query BigQuery cap: `100 MiB` (`{DEFAULT_MAX_BYTES_BILLED:,} B`) · "
                        f"Shared daily BigQuery budget: `10 GiB` (00:00 UTC) · "
                        f"Gemini `MAX_OUTPUT_TOKENS`: `{MAX_OUTPUT_TOKENS}` · "
                        "Read-only SQL & fail-closed guards: **Locked ON**"
                    )

                    if st.form_submit_button("Save Settings"):
                        try:
                            changes = controls_mgr.update_settings(
                                admin_token=st.session_state.admin_token,
                                admin_auth=auth,
                                updates={
                                    "public_live_queries_enabled": bool(c_enabled),
                                    "max_live_questions_per_session": int(c_sess),
                                    "global_daily_question_limit": int(c_qday),
                                    "global_daily_gemini_attempt_limit": int(c_gday),
                                    "query_cooldown_seconds": int(c_cool),
                                    "public_max_retries_per_call": int(c_ret),
                                    "rpm_soft_limit": int(c_rpm),
                                    "tpm_soft_limit": int(c_tpm),
                                },
                                session_ref=f"admin-{str(st.session_state.admin_token)[:8]}",
                            )
                            if changes:
                                lines = [f"`{ch['setting_key']}`: `{ch['old_value']}` → `{ch['new_value']}`" for ch in changes]
                                st.success("Settings saved (takes effect immediately here, ≤20s on other instances):\n- " + "\n- ".join(lines))
                            else:
                                st.info("No settings were changed.")
                        except (ValueError, PermissionError) as exc:
                            st.error(str(exc))

                audit_rows = controls_mgr.get_audit_log(
                    admin_token=st.session_state.admin_token,
                    admin_auth=auth,
                    limit=25,
                )
                with st.expander("Settings Change Audit Log (UTC)", expanded=False):
                    if audit_rows:
                        st.dataframe(audit_rows, width="stretch", hide_index=True)
                    else:
                        st.info("No public usage control changes recorded yet.")
            except Exception as exc:  # noqa: BLE001
                st.warning(f"Public usage controls unavailable: {exc}")
        except PermissionError:
            st.session_state.admin_token = None
            st.error("Session expired or unauthorised.")


if __name__ == "__main__":
    main()
