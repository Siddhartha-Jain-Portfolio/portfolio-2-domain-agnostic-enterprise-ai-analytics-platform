"""Lightweight, domain-agnostic conversational controller for Project 6 (Batch 2).

Pure Python, independent of Streamlit. Works alongside the existing ContextManager
(never creates a separate persistent memory store) to handle:
- Pre-execution clarification for genuinely ambiguous/broad questions
- Pending-question state resolution and cancellation
- Follow-up and correction context carryover
- Multi-part question detection
- Unanswerable out-of-scope detection
- Friendly plain-English error messages for business users
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Literal, Optional

ActionKind = Literal[
    "execute",
    "clarify",
    "clarify_resolved",
    "unanswerable",
    "cancel",
]
IntentKind = Literal["analytical", "knowledge", "combined"]

_KNOWLEDGE_CUE_RE = re.compile(
    r"\b("
    r"what\s+currency|which\s+currency|reporting\s+currency|"
    r"what\s+timezone|which\s+timezone|reporting\s+timezone|"
    r"fiscal\s+calendar|how\s+is\s+.+?\s+defined|definition\s+of|"
    r"what\s+(business\s+)?rule\s+governs|which\s+(business\s+)?rule|"
    r"allowed\s+(values|statuses)|recognised\s+in|recognized\s+in|permitted\s+values|"
    r"what\s+does\s+one\s+(record|row)\b.+?\brepresent|table\s+grain|"
    r"how\s+are\s+.+?\s+related|join\s+key|"
    r"what\s+benchmark\s+(information|kpis?)|benchmark\s+kpis?\s+and\s+caveats|documented\s+(for|in)|ground[- ]truth|reference\s+documents|"
    r"tell\s+me\s+about\s+.+?(company|business|enterprise|bank|retail|packaging|industries|this|it)|"
    r"explain\s+(the\s+|this\s+)?(company|business|enterprise)|"
    r"in\s+simple\s+(language|terms)|"
    r"what\s+does\s+.+?(company|business|enterprise|bank|retail|packaging|industries)\s+do|"
    r"what\s+makes\s+.+?(different|unique|special)|"
    r"overview\s+of\s+(the\s+|this\s+)?(company|business|enterprise)|"
    r"introduce\s+(the\s+|this\s+)?(company|business|enterprise)|"
    r"who\s+(is|are)\s+(the\s+|this\s+)?(company|business|enterprise)|"
    r"company\s+profile|business\s+model"
    r")\b",
    re.IGNORECASE,
)
_QUALITATIVE_PROCESS_CUE_RE = re.compile(
    r"\b("
    r"how\s+(?:do|does|did|would)\s+(?:[\w'-]+\s+){0,2}(?:you|we|they|company|business|staff|officers?|teams?|management|reps?|employees?|agents?|partners?|stores?|branches?)\s+"
    r"(?:usually|typically|normally|generally)?\s*"
    r"(?:acquire|find|source|recruit|hire|train|onboard|market|sell|promote|attract|retain|reach|handle|manage)|"
    r"how\s+(?:are|is)\s+[\w\s]{2,30}\s+(?:acquired|sourced|recruited|hired|trained|onboarded|marketed|promoted|attracted|retained)|"
    r"what\s+(?:is|are)\s+(?:your|our|the)\s+(?:usual\s+|typical\s+|main\s+)?(?:process|strategy|approach|method|methods|channels?)\s+for|"
    r"(?:direct\s+sales|digital\s+marketing|word\s+of\s+mouth|cold\s+call(?:ing)?|local\s+agents?|online\s+courses?|workshops?|shadowing)"
    r")\b",
    re.IGNORECASE,
)
_ANALYTICAL_CUE_RE = re.compile(
    r"\b("
    r"how\s+many|count\s+of|total\s+(sales|revenue|orders|customers|value|quantity|stock)|"
    r"what\s+(was|were)\s+(our\s+|the\s+)?(total|value|sales|revenue)|"
    r"sum\s+of|average\s+of|avg\b|top\s+\d+|highest|lowest|breakdown|trend|"
    r"last\s+(quarter|month|year|week)|first\s+half|second\s+half|"
    r"\b(h1|h2|q1|q2|q3|q4)\b|\b20\d{2}\b|"
    r"by\s+(region|category|product|store|month|quarter|year|channel|status)"
    r")\b",
    re.IGNORECASE,
)

_CANCEL_RE = re.compile(r"^\s*(cancel|never\s*mind|stop|start\s+over|reset)\s*[.!?]?\s*$", re.IGNORECASE)
_FOLLOW_UP_RE = re.compile(
    r"^\s*(what\s+about|how\s+about|now\s+compare|compare\s+(it|that|this)|"
    r"only\b|exclude\b|include\b|filter\b|use\b|instead\b|and\s+for\b|"
    r"show\s+(me\s+)?(the\s+)?top\b|break\s+(it|that|this)\s+down|why\s+did|"
    r"what\s+if|same\s+for|switch\s+to|"
    r"i\s+mean\b|i\s+am\s+(referring|asking)\s+to\b|referring\s+to\b|"
    r"specifically\b|in\s+terms\s+of\b|by\s+\w+|for\s+(the\s+)?\w+)\b",
    re.IGNORECASE,
)
_BROAD_AMBIGUOUS_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (
        re.compile(
            r"^\s*which\s+\w+\s+performed\s+(the\s+)?best(?:\s+(?:in|during|for)\s+[\w\s]+)?\??\s*$",
            re.IGNORECASE,
        ),
        "By which measure would you like me to rank performance — for example revenue, order count, or unique customers?",
    ),
    (
        re.compile(
            r"^\s*how\s+is\s+(our\s+)?inventory\s+performing(?:\s+(?:in|during|for|right\s+now|currently)[\w\s]*)?\??\s*$",
            re.IGNORECASE,
        ),
        "Which aspect of inventory would you like to review — current stock availability, items needing replenishment, or total stock value?",
    ),
    (
        re.compile(
            r"^\s*are\s+we\s+doing\s+well\s+financially(?:\s+(?:in|during|for|this\s+\w+)[\w\s]*)?\??\s*$",
            re.IGNORECASE,
        ),
        "Would you like a summary of revenue, order volume, or margin — and for which time period?",
    ),
    (
        re.compile(
            r"^\s*which\s+products\s+should\s+we\s+focus\s+on(?:\s+(?:in|during|for)[\w\s]*)?\??\s*$",
            re.IGNORECASE,
        ),
        "Would you like to prioritise products by highest revenue, highest margin, or lowest return rate?",
    ),
]
_OUT_OF_SCOPE_HINT_RE = re.compile(
    r"\b(forecast|predict|advertising|ad\s+campaign|marketing\s+spend|social\s+media|competitor|weather|stock\s+market)\b",
    re.IGNORECASE,
)
_CAUSAL_CLAIM_RE = re.compile(
    r"\b(prove\s+that|directly\s+cause[ds]?|did\s+.+\s+cause|how\s+(?:have|did)\s+.+\s+help(?:ed)?\s+businesses)\b",
    re.IGNORECASE,
)
_BUSINESS_STATUS_LABELS: dict[str, str] = {
    "ANSWERED": "Answered",
    "ANSWERED_WITH_CAVEATS": "Answered with notes",
    "ANSWERED_WITH_CONCERNS": "Answered with notes",
    "ANSWERED_ZERO_ROWS": "No matching data",
    "BLOCKED_OR_FAILED": "Unable to complete",
}


@dataclass
class PendingClarification:
    """In-memory pending clarification tied to the current conversation session."""

    original_question: str
    clarification_prompt: str
    reason: str


@dataclass
class ConversationDecision:
    """Routing decision produced before any SQL generation or execution occurs."""

    action: ActionKind
    resolved_question: str
    message: str = ""
    follow_up_type: str = "new_question"
    sub_questions: list[str] = field(default_factory=list)
    assumptions: list[str] = field(default_factory=list)
    clear_pending: bool = False
    new_pending: Optional[PendingClarification] = None
    intent: IntentKind = "analytical"


def classify_question_intent(text: str) -> IntentKind:
    """Deterministically classify question intent as analytical, knowledge, or combined (zero LLM calls)."""
    cleaned = (text or "").strip()
    if not cleaned:
        return "analytical"
    has_knowledge = bool(_KNOWLEDGE_CUE_RE.search(cleaned))
    has_analytical = bool(_ANALYTICAL_CUE_RE.search(cleaned))
    has_qualitative_process = bool(_QUALITATIVE_PROCESS_CUE_RE.search(cleaned))
    if has_knowledge and has_analytical:
        return "combined"
    if has_knowledge:
        return "knowledge"
    if has_qualitative_process and not has_analytical:
        return "knowledge"
    return "analytical"


def business_status_label(internal_status: str) -> str:
    """Translate internal usability status code into plain business language."""
    return _BUSINESS_STATUS_LABELS.get(internal_status, "Answered with notes")


def friendly_error_message(raw_error: str) -> str:
    """Convert raw technical/API exceptions into calm, plain-English guidance."""
    low = (raw_error or "").lower()
    if "503" in low or "unavailable" in low or "high demand" in low:
        return "The AI service is temporarily busy. Please try submitting your question again in a moment."
    if "quota" in low or "429" in low or "rate limit" in low:
        return "The AI service usage limit has been reached temporarily. Please wait a moment before trying again."
    if "api_key" in low or "credential" in low or "unauthenticated" in low:
        return "The required service credentials are not configured. Please check the system setup."
    if "max_bytes_billed" in low or "exceeds" in low:
        return "This request would scan more data than the configured safety limit allows. Try narrowing the date range or filters."
    if "not found" in low or "unknown column" in low or "unrecognized" in low:
        return "A requested data field could not be matched in the connected database. Please rephrase your question."
    return "We couldn't complete this analysis right now. Please try rephrasing your question or check Technical & Governance for details."


def _build_metadata_alternatives(
    domain_folder: Optional[Any],
    *,
    reason: str = "unsupported",
) -> tuple[str, list[str]]:
    """Build concise, metadata-backed alternative areas and example questions (zero invention)."""
    from pathlib import Path
    from context.structured_knowledge import load_schema_semantics

    areas: list[str] = []
    example_qs: list[str] = []
    if domain_folder:
        sem = load_schema_semantics(Path(domain_folder))
        if isinstance(sem, dict):
            raw_tables = sem.get("tables")
            entries = list(raw_tables.values()) if isinstance(raw_tables, dict) else (raw_tables if isinstance(raw_tables, list) else [])
            table_names = set()
            if isinstance(raw_tables, dict):
                table_names = set(raw_tables.keys())
            elif isinstance(raw_tables, list):
                table_names = {str(e.get("table_name") or "") for e in raw_tables if isinstance(e, dict)}
            seen_areas: set[str] = set()
            for e in entries:
                if not isinstance(e, dict):
                    continue
                cat = str(e.get("business_category") or "").strip()
                if cat and cat.lower() != "benchmark reference" and cat.lower() not in seen_areas:
                    seen_areas.add(cat.lower())
                    areas.append(cat)
                if len(areas) >= 6:
                    break
            # Suggest real grounded examples strictly from tables present in metadata
            if reason == "causal" and "loan_outcomes" in table_names:
                example_qs = [
                    "What business status and sales movement are recorded in loan outcomes?",
                    "How do borrower satisfaction scores compare across branches?",
                    "How many workers were reported added by small business borrowers?",
                ]
            elif {"orders", "stores", "returns"}.issubset(table_names):
                example_qs = [
                    "How many fulfilled orders did each region have during the first half of 2025?",
                    "Which product categories generated the highest revenue in the South region in H1 2025?",
                    "How do return requests compare across product categories?",
                ]
            elif {"branches", "loans", "savings_accounts"}.issubset(table_names):
                example_qs = [
                    "How many savings accounts and total active loans exist per branch?",
                    "What is the total collected loan interest income across all branches?",
                    "What is the current Gross NPA Ratio and how many borrowers are in default?",
                ]
            elif {"production_records", "dispatch_records", "environmental_readings"}.issubset(table_names):
                example_qs = [
                    "How do customer orders and dispatch quantities compare by customer tier in FY 2025?",
                    "What was the monthly finished-box output (MT) and capacity utilisation against 100 MT/month?",
                    "What are the billed revenue, operating cash flow, and closing cash balance across 2022-2026 H1?",
                ]
    areas_txt = ", ".join(areas) if areas else "the connected business tables"
    return areas_txt, example_qs


def assess_user_message(
    user_message: str,
    *,
    pending: Optional[PendingClarification] = None,
    last_question: Optional[str] = None,
    last_intent: Optional[IntentKind] = None,
    available_tables: Optional[list[str]] = None,
    domain_folder: Optional[Any] = None,
) -> ConversationDecision:
    """Classify a chat turn before running P1–P4 (zero LLM calls, zero DB calls).

    Automatic question splitting has been intentionally removed so natural,
    multi-requirement questions stay intact as one connected business request.
    """
    cleaned = (user_message or "").strip()
    if not cleaned:
        return ConversationDecision(
            action="clarify",
            resolved_question="",
            message="Please enter a business question to get started.",
        )

    # 1. Cancel pending clarification cleanly
    if pending is not None and _CANCEL_RE.match(cleaned):
        return ConversationDecision(
            action="cancel",
            resolved_question="",
            message="Okay, I've cancelled that pending question. What would you like to explore next?",
            clear_pending=True,
        )

    # 2. Resolve pending clarification (preserve original question + add user's answer)
    if pending is not None:
        resolved = f"{pending.original_question} (Clarification: {cleaned})"
        return ConversationDecision(
            action="clarify_resolved",
            resolved_question=resolved,
            message=f"Understood. Analysing: {resolved}",
            follow_up_type="follow_up",
            assumptions=[f"Applied your clarification: {cleaned}"],
            clear_pending=True,
        )

    # 3. Unanswerable / out-of-scope check with helpful metadata-backed alternatives
    if _OUT_OF_SCOPE_HINT_RE.search(cleaned):
        areas_txt, example_qs = _build_metadata_alternatives(domain_folder, reason="unsupported")
        if available_tables:
            scope_note = f"connected data ({', '.join(available_tables)})"
        else:
            scope_note = f"available business areas ({areas_txt})"
        start_hint = f" A good starting point is: \"{example_qs[0]}\"" if example_qs else ""
        return ConversationDecision(
            action="unanswerable",
            resolved_question=cleaned,
            sub_questions=example_qs,
            message=(
                "I can't answer that directly because predictive forecasts, advertising/campaign performance, "
                f"and external market data aren't part of the {scope_note}.\n\n"
                f"I can help you explore **{areas_txt}** using historical records."
                + start_hint
            ),
        )

    # 3b. Explicit causal-impact question -> explain observational limit and offer grounded alternatives
    if _CAUSAL_CLAIM_RE.search(cleaned):
        areas_txt, example_qs = _build_metadata_alternatives(domain_folder, reason="causal")
        msg = (
            "I can't prove direct causation from observational records alone — there is no controlled "
            "experiment showing what would have happened without a loan or change.\n\n"
            "What I *can* examine are reported associations and trends across "
            f"**{areas_txt}**"
            + (", including borrower-reported business status, sales movement, employment changes, and branch-level differences." if "loan_outcomes" in (available_tables or []) or example_qs else ".")
        )
        return ConversationDecision(
            action="clarify",
            resolved_question=cleaned,
            sub_questions=example_qs,
            message=msg,
        )

    # 4. Intent classification (combined, knowledge, or analytical) — NEVER auto-split!
    detected_intent = classify_question_intent(cleaned)
    if detected_intent == "combined":
        return ConversationDecision(
            action="execute",
            resolved_question=cleaned,
            follow_up_type="new_question",
            intent="combined",
        )

    # 5. Follow-up / correction carryover (reclassify if explicit new cue, else inherit prior intent)
    if last_question and _FOLLOW_UP_RE.match(cleaned):
        resolved = f"{last_question} — Follow-up adjustment: {cleaned}"
        has_explicit_new_cue = bool(_KNOWLEDGE_CUE_RE.search(cleaned)) or bool(_ANALYTICAL_CUE_RE.search(cleaned))
        fu_intent: IntentKind = detected_intent if has_explicit_new_cue else (last_intent or "analytical")
        return ConversationDecision(
            action="execute",
            resolved_question=resolved,
            follow_up_type="follow_up",
            assumptions=[f"Carried forward prior context and applied: {cleaned}"],
            intent=fu_intent,
        )

    # 6. Ambiguous / broad question check -> single concise clarification (no SQL executed)
    for pattern, prompt in _BROAD_AMBIGUOUS_PATTERNS:
        if pattern.match(cleaned):
            return ConversationDecision(
                action="clarify",
                resolved_question=cleaned,
                message=prompt,
                new_pending=PendingClarification(
                    original_question=cleaned,
                    clarification_prompt=prompt,
                    reason="Missing essential measure or analytical focus.",
                ),
            )

    # 7. Standalone or multi-requirement natural question (preserved verbatim!)
    assumptions: list[str] = []
    if re.search(r"^\s*what\s+(were|are|is)\s+(our\s+)?total\s+sales\b[^?]*\??\s*$", cleaned, re.IGNORECASE):
        assumptions.append("No specific time period was requested; showing results across the available dataset.")

    return ConversationDecision(
        action="execute",
        resolved_question=cleaned,
        follow_up_type="new_question",
        assumptions=assumptions,
        intent=detected_intent,
    )
