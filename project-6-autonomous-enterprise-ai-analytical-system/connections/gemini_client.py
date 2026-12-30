"""Gemini API runtime service connection module (google-genai)."""

from __future__ import annotations

import json
import logging
import os
import random
import time
from pathlib import Path
from typing import Any, Callable, Optional

from dotenv import load_dotenv
from google import genai
from google.genai import types

from projects.contracts import ConnectionCheckResult

logger = logging.getLogger(__name__)

DEFAULT_ENV_PATH = Path(__file__).resolve().parents[1] / ".env"
DEFAULT_MODEL = "gemini-3.5-flash-lite"
DEFAULT_TIMEOUT_MS = 45_000  # 45s per request
DEFAULT_MAX_TRANSIENT_RETRIES = 2  # at most 3 total attempts (1 initial + 2 retries)
DEFAULT_RETRY_DELAYS = (1.0, 2.5)  # bounded exponential backoff base seconds
MAX_OUTPUT_TOKENS = 4096  # shared hard output+thinking cap aligned with TPM reservation

_TRANSIENT_STATUS_CODES = {429, 500, 502, 503, 504}
_NON_RETRYABLE_STATUS_CODES = {400, 401, 403, 404}


def classify_gemini_error(exc: Exception) -> dict[str, Any]:
    """Classify a Gemini SDK exception for controlled retry and safe diagnostics."""
    code = getattr(exc, "code", None) or getattr(exc, "status_code", None)
    try:
        status_code = int(code) if code is not None else None
    except (TypeError, ValueError):
        status_code = None
    msg = str(exc)
    low = msg.lower()

    if status_code in (401, 403) or any(tok in low for tok in ("api_key_invalid", "unauthenticated", "permission_denied", "api key not valid")):
        return {"category": "auth", "status_code": status_code, "retryable": False, "error_class": type(exc).__name__, "message": msg[:300]}
    if status_code == 404 or "not found" in low:
        return {"category": "config", "status_code": status_code, "retryable": False, "error_class": type(exc).__name__, "message": msg[:300]}
    if status_code == 429 or any(tok in low for tok in ("resource_exhausted", "quota", "rate limit", "too many requests")):
        # Distinguish daily quota exhaustion from short-lived burst rate limit
        is_daily = "per day" in low or "daily" in low
        return {"category": "quota", "status_code": status_code or 429, "retryable": not is_daily, "error_class": type(exc).__name__, "message": msg[:300]}
    if status_code in (503, 502, 504, 500) or any(tok in low for tok in ("503", "unavailable", "high demand", "overloaded", "bad gateway")):
        return {"category": "service_busy", "status_code": status_code or 503, "retryable": True, "error_class": type(exc).__name__, "message": msg[:300]}
    if any(tok in low for tok in ("timeout", "timed out", "readtimeout", "connecttimeout", "deadline exceeded")):
        return {"category": "timeout", "status_code": status_code, "retryable": True, "error_class": type(exc).__name__, "message": msg[:300]}
    if any(tok in low for tok in ("connection reset", "remoteprotocolerror", "eof", "ssl", "tls", "temporarily unavailable")):
        return {"category": "network", "status_code": status_code, "retryable": True, "error_class": type(exc).__name__, "message": msg[:300]}
    if status_code in _NON_RETRYABLE_STATUS_CODES:
        return {"category": "request", "status_code": status_code, "retryable": False, "error_class": type(exc).__name__, "message": msg[:300]}
    return {"category": "unknown", "status_code": status_code, "retryable": False, "error_class": type(exc).__name__, "message": msg[:300]}


class GeminiClient:
    """Thin Python client wrapping google-genai within the ₹0/$0 no-cost boundary."""

    def __init__(
        self,
        model: Optional[str] = None,
        env_path: Optional[Path] = None,
        *,
        timeout_ms: Optional[int] = None,
        max_transient_retries: int = DEFAULT_MAX_TRANSIENT_RETRIES,
        retry_delays: tuple[float, ...] = DEFAULT_RETRY_DELAYS,
        sleep_fn: Callable[[float], None] = time.sleep,
        jitter_fn: Callable[[float, float], float] = random.uniform,
        st_secrets: Optional[Any] = None,
        app_env: Optional[str] = None,
        public_controls: Optional[Any] = None,
    ) -> None:
        from ui_formatter import get_app_env, resolve_secret

        load_dotenv(dotenv_path=env_path or DEFAULT_ENV_PATH, override=False)
        self.app_env = (
            "hosted"
            if (app_env or "").strip().lower() == "hosted"
            else (get_app_env(st_secrets=st_secrets) if app_env is None else "local")
        )
        if self.app_env == "hosted":
            # Hosted mode strictly uses the dedicated Gemini project key (no silent fallback to local key)
            self.api_key = resolve_secret("HOSTED_GEMINI_API_KEY", st_secrets=st_secrets)
            self.api_key_source = "HOSTED_GEMINI_API_KEY"
        else:
            self.api_key = (
                resolve_secret("GEMINI_API_KEY", st_secrets=st_secrets)
                or resolve_secret("GOOGLE_API_KEY", st_secrets=st_secrets)
            )
            self.api_key_source = "GEMINI_API_KEY"
        self.model = model or resolve_secret("GEMINI_MODEL", st_secrets=st_secrets) or DEFAULT_MODEL
        env_timeout = (resolve_secret("GEMINI_TIMEOUT_MS", st_secrets=st_secrets) or "").strip()
        eff_timeout = timeout_ms if timeout_ms is not None else (int(env_timeout) if env_timeout.isdigit() else DEFAULT_TIMEOUT_MS)
        self.timeout_ms = max(5_000, int(eff_timeout))
        self.max_transient_retries = max(0, int(max_transient_retries))
        self.retry_delays = retry_delays or DEFAULT_RETRY_DELAYS
        self._sleep_fn = sleep_fn
        self._jitter_fn = jitter_fn
        self.public_controls = public_controls
        self.last_error_info: Optional[dict[str, Any]] = None
        self.session_stats: dict[str, int] = {"calls": 0, "retries": 0, "errors": 0}
        if self.api_key:
            http_opts = types.HttpOptions(
                timeout=self.timeout_ms,
                # Keep SDK-level retries at 1 attempt so GeminiClient owns exact bounded retry & logging
                retry_options=types.HttpRetryOptions(attempts=1),
            )
            self._client = genai.Client(api_key=self.api_key, http_options=http_opts)
        else:
            self._client = None

    @staticmethod
    def _is_truncated_response(response: Any) -> bool:
        """Return True if Gemini stopped due to MAX_TOKENS / incomplete output."""
        candidates = getattr(response, "candidates", None) or []
        if not candidates:
            return False
        finish = getattr(candidates[0], "finish_reason", None)
        finish_str = str(getattr(finish, "name", finish) or "").upper()
        return "MAX_TOKENS" in finish_str or "INCOMPLETE" in finish_str

    def _call_with_retry(
        self,
        operation_name: str,
        fn: Callable[[], Any],
        *,
        prompt_text: str = "",
    ) -> Any:
        """Execute a Gemini call with atomic rolling RPM/TPM/daily guard and bounded transient retry."""
        from context.public_controls import PublicControlError, extract_gemini_usage_tokens

        self.last_error_info = None
        if not hasattr(self, "session_stats") or self.session_stats is None:
            self.session_stats = {"calls": 0, "retries": 0, "errors": 0}
        controls = getattr(self, "public_controls", None)
        eff_retries = self.max_transient_retries
        if controls is not None:
            try:
                eff_retries = min(eff_retries, int(controls.get_settings().public_max_retries_per_call))
            except Exception:  # noqa: BLE001
                eff_retries = 0
        total_attempts = 1 + max(0, eff_retries)
        for attempt in range(total_attempts):
            event_id: Optional[str] = None
            if controls is not None:
                # Fail-closed atomic gate: daily limit + rolling 60s RPM + rolling 60s TPM
                event_id = controls.reserve_gemini_attempt(prompt_text=prompt_text)
            self.session_stats["calls"] += 1
            if attempt > 0:
                self.session_stats["retries"] += 1
            try:
                resp = fn()
                if controls is not None and event_id is not None:
                    controls.reconcile_gemini_attempt(
                        event_id,
                        confirmed_tokens=extract_gemini_usage_tokens(resp),
                    )
                return resp
            except PublicControlError:
                raise
            except Exception as exc:  # noqa: BLE001
                if controls is not None and event_id is not None:
                    # Keep conservative token reservation held for remainder of 60s window
                    controls.reconcile_gemini_attempt(event_id, confirmed_tokens=None)
                self.session_stats["errors"] += 1
                info = classify_gemini_error(exc)
                info["operation"] = operation_name
                info["model"] = self.model
                info["attempt"] = attempt + 1
                info["max_attempts"] = total_attempts
                self.last_error_info = info
                is_last = attempt >= total_attempts - 1
                if not info["retryable"] or is_last:
                    logger.warning(
                        "Gemini %s failed (model=%s category=%s status=%s attempt=%d/%d retryable=%s): %s",
                        operation_name,
                        self.model,
                        info["category"],
                        info["status_code"],
                        attempt + 1,
                        total_attempts,
                        info["retryable"],
                        info["error_class"],
                    )
                    raise
                base_delay = self.retry_delays[min(attempt, len(self.retry_delays) - 1)]
                delay = base_delay + self._jitter_fn(0.0, 0.4)
                logger.info(
                    "Gemini %s transient error (category=%s status=%s attempt=%d/%d); retrying in %.2fs",
                    operation_name,
                    info["category"],
                    info["status_code"],
                    attempt + 1,
                    total_attempts,
                    delay,
                )
                self._sleep_fn(delay)
        raise RuntimeError(f"Gemini {operation_name} exhausted retries unexpectedly.")

    def check_model_availability(self) -> ConnectionCheckResult:
        """Verify API key presence and free-tier model availability without generating tokens."""
        if not self._client:
            return ConnectionCheckResult(
                service="Gemini API",
                operation="model_availability",
                status="Blocked",
                error="GEMINI_API_KEY not configured in environment or .env.",
            )
        try:
            info = self._client.models.get(model=self.model)
            return ConnectionCheckResult(
                service="Gemini API",
                operation="model_availability",
                status="Passed",
                details={
                    "model": getattr(info, "name", self.model),
                    "display_name": getattr(info, "display_name", None),
                    "supported_actions": getattr(info, "supported_actions", None),
                },
            )
        except Exception as exc:  # noqa: BLE001
            return ConnectionCheckResult(
                service="Gemini API",
                operation="model_availability",
                status="Failed",
                error=str(exc),
            )

    def test_structured_json(self, prompt: str = 'Return JSON: {"status": "ok"}') -> ConnectionCheckResult:
        """Verify structured JSON generation capability."""
        if not self._client:
            return ConnectionCheckResult(
                service="Gemini API",
                operation="structured_json",
                status="Blocked",
                error="GEMINI_API_KEY not configured.",
            )
        try:
            resp = self._client.models.generate_content(
                model=self.model,
                contents=prompt,
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    temperature=0.0,
                ),
            )
            parsed = json.loads(resp.text or "{}")
            return ConnectionCheckResult(
                service="Gemini API",
                operation="structured_json",
                status="Passed",
                details={"model": self.model, "parsed_keys": list(parsed.keys())},
            )
        except Exception as exc:  # noqa: BLE001
            return ConnectionCheckResult(
                service="Gemini API",
                operation="structured_json",
                status="Failed",
                error=str(exc),
            )

    def test_function_calling(self) -> ConnectionCheckResult:
        """Verify function-calling declaration & call parsing without executing the tool."""
        if not self._client:
            return ConnectionCheckResult(
                service="Gemini API",
                operation="function_calling",
                status="Blocked",
                error="GEMINI_API_KEY not configured.",
            )
        try:
            decl = types.FunctionDeclaration(
                name="discover_dataset_tables",
                description="List tables in an approved dataset.",
                parameters=types.Schema(
                    type=types.Type.OBJECT,
                    properties={"dataset_id": types.Schema(type=types.Type.STRING)},
                    required=["dataset_id"],
                ),
            )
            resp = self._client.models.generate_content(
                model=self.model,
                contents="Call discover_dataset_tables for dataset_id 'nova_retail'. Do not answer in prose.",
                config=types.GenerateContentConfig(
                    tools=[types.Tool(function_declarations=[decl])],
                    temperature=0.0,
                ),
            )
            calls: list[dict[str, Any]] = []
            for cand in getattr(resp, "candidates", []) or []:
                for part in getattr(getattr(cand, "content", None), "parts", []) or []:
                    fc = getattr(part, "function_call", None)
                    if fc:
                        calls.append({"name": fc.name, "args": dict(fc.args or {})})
            if not calls:
                return ConnectionCheckResult(
                    service="Gemini API",
                    operation="function_calling",
                    status="Failed",
                    error="Model did not emit a function_call part.",
                )
            return ConnectionCheckResult(
                service="Gemini API",
                operation="function_calling",
                status="Passed",
                details={
                    "model": self.model,
                    "function_calls": calls,
                    "executed_in_test": False,
                },
            )
        except Exception as exc:  # noqa: BLE001
            return ConnectionCheckResult(
                service="Gemini API",
                operation="function_calling",
                status="Failed",
                error=str(exc),
            )

    def generate_json(self, system_prompt: str, user_prompt: str) -> dict[str, Any]:
        """Generate structured JSON satisfying LLMClientProtocol (no live call if key missing).

        Happy path executes 1 HTTP attempt. Retry ceiling interaction:
        - Outer loop allows at most 1 retry solely on ``json.JSONDecodeError`` (2 outer passes).
        - Each outer pass calls ``_call_with_retry()`` (``1 + eff_retries`` transient attempts,
          where ``eff_retries`` is bounded by ``public_max_retries_per_call`` in public mode).
        - Theoretical worst-case HTTP attempts for one logical ``generate_json()`` call:
          ``2 * (1 + public_max_retries_per_call)`` (i.e., up to 6 when retries=2, 2 when retries=0).
        - Every single attempt passes through the atomic rolling RPM/TPM/daily rate-limit gate.
        """
        if not self._client:
            raise RuntimeError("GEMINI_API_KEY not configured in environment or .env.")
        last_err: Optional[json.JSONDecodeError] = None
        for attempt in range(2):
            eff_prompt = user_prompt
            if attempt == 1 and last_err is not None:
                eff_prompt = (
                    f"{user_prompt}\n\n"
                    f"FORMAT CORRECTION: Your previous output was invalid JSON ({last_err}). "
                    "Return ONLY a strictly valid RFC 8259 JSON object with double-quoted property names, "
                    "no trailing commas, and no markdown fences."
                )
            resp = self._call_with_retry(
                "generate_json",
                lambda: self._client.models.generate_content(
                    model=self.model,
                    contents=eff_prompt,
                    config=types.GenerateContentConfig(
                        system_instruction=system_prompt,
                        response_mime_type="application/json",
                        temperature=0.0,
                        max_output_tokens=MAX_OUTPUT_TOKENS,
                    ),
                ),
                prompt_text=f"{system_prompt}\n{eff_prompt}",
            )
            if self._is_truncated_response(resp):
                raise ValueError("Gemini structured JSON response was truncated (MAX_TOKENS); rejected.")
            raw_text = (getattr(resp, "text", None) or "").strip()
            if not raw_text:
                raise ValueError("Gemini returned an empty response for structured JSON.")
            try:
                parsed = json.loads(raw_text)
                break
            except json.JSONDecodeError as exc:
                last_err = exc
                if attempt == 1:
                    raise ValueError(f"Gemini returned invalid JSON after retry: {exc}") from exc
        if not isinstance(parsed, dict):
            raise ValueError("Gemini structured JSON response must be a JSON object (dict).")
        return parsed

    def summarize_analytical_result(
        self,
        question: str,
        sql: str,
        rows: list[dict[str, Any]],
        validation_summary: str,
        *,
        p1_context: Optional[str] = None,
        p2_context: Optional[str] = None,
        p3_context: Optional[str] = None,
        conventions_text: Optional[str] = None,
        rule_alignment: Optional[dict[str, Any]] = None,
        deterministic_findings: Optional[dict[str, Any]] = None,
        return_structured: bool = False,
    ) -> Any:
        """Produce a grounded explanation and optional structured advisory review in a single call.

        Gemini acts strictly as an analytical assistant: it never assigns DQF/RV counts,
        calculates a formal confidence score, or issues RELEASE_VERIFIED.
        """
        if not self._client:
            raise RuntimeError("GEMINI_API_KEY not configured in environment or .env.")
        sample = json.dumps(rows[:50], default=str)
        if not return_structured:
            prompt = (
                f"Business Question: {question}\n"
                f"Executed SQL: {sql}\n"
                f"Returned Rows (up to 50 of {len(rows)}): {sample}\n"
                f"Formal P5 Validation Status: {validation_summary}\n\n"
                "Write a clear, business-facing analytical explanation strictly grounded in the returned rows. "
                "Use these concise Markdown sections (omit a section only if the data cannot support it):\n"
                "1. **Answer** — direct, concise answer to the question.\n"
                "2. **Key Observations** — important comparisons, highest/lowest performers, concentration/shares, "
                "or trends (claim a trend ONLY if time-series data supports it).\n"
                "3. **Caveats** — note incomplete data, whether the metric is revenue/sales value (NEVER call it profit "
                "unless cost is subtracted in SQL), and note if formal P5 verification is incomplete.\n\n"
                "Do NOT include a Follow-Up Questions section inside this summary (follow-ups are rendered separately below the chart/table).\n"
                "Strict rules: Base every number strictly on the returned rows. Do NOT invent figures, comparisons, "
                "or business rules. SEMANTIC ALIGNMENT RULE: First verify whether the Executed SQL's selected columns "
                "and dimensions actually measure the business concept requested in the Business Question. If they do NOT "
                "(for example, the user asked about acquisition channels, marketing methods, or business processes, while SQL "
                "returned unrelated category, segment, or regional counts), state clearly in **Answer** that the requested "
                "information is unavailable in the available data (DATA_UNAVAILABLE / UNSUPPORTED_BY_DATA) — do NOT reframe "
                "unrelated proxy results as an answer. Preserve numerical figures only when they genuinely answer the question. "
                "Do NOT assign DQF/RV counts, calculate a confidence score, or claim RELEASE_VERIFIED "
                "when validation is incomplete or HELD_UNRESOLVED."
            )
            resp = self._call_with_retry(
                "summarize_analytical_result",
                lambda: self._client.models.generate_content(
                    model=self.model,
                    contents=prompt,
                    config=types.GenerateContentConfig(
                        temperature=0.0,
                        max_output_tokens=MAX_OUTPUT_TOKENS,
                    ),
                ),
                prompt_text=prompt,
            )
            if self._is_truncated_response(resp):
                raise ValueError("Gemini analytical summary was truncated (MAX_TOKENS); rejected.")
            return (getattr(resp, "text", None) or "").strip()

        from context.ux_helpers import compute_verified_column_totals

        verified_totals = compute_verified_column_totals(rows)
        totals_block = (
            "\n".join(
                f"- {col}: {info['formatted']} (raw: {info['raw']})"
                for col, info in verified_totals.items()
            )
            if verified_totals
            else "None computed (no additive numeric columns or single/non-numeric output)."
        )
        findings_json = json.dumps(deterministic_findings or {}, default=str)[:2000]
        align_json = json.dumps(rule_alignment or {}, default=str)[:1500]
        conv_block = (conventions_text or "None supplied")[:1200]
        prompt = (
            f"Business Question: {question}\n"
            f"Enterprise Reporting Conventions (use exact currency/timezone/rules): {conv_block}\n"
            f"P1 Understanding: {(p1_context or 'N/A')[:1000]}\n"
            f"P2 Metadata: {(p2_context or 'N/A')[:1000]}\n"
            f"P3 Analytical Plan: {(p3_context or 'N/A')[:1000]}\n"
            f"Executed SQL: {sql}\n"
            f"Returned Rows (up to 50 of {len(rows)}): {sample}\n"
            f"VERIFIED_PYTHON_COLUMN_TOTALS (exact sums across ALL {len(rows)} returned rows — copy verbatim; NEVER mentally add grouped rows yourself!):\n{totals_block}\n"
            f"Deterministic Checks: {findings_json}\n"
            f"Business-Rule Alignment: {align_json}\n"
            f"Formal P5 Status: {validation_summary}\n\n"
            "Return ONLY a JSON object with these exact keys:\n"
            "- summary_markdown (string): a concise, natural-language business answer (1-3 sentences) that directly "
            "explains what the returned data tells the business user. Do NOT include a 'Follow-Up Questions' or "
            "'Suggested Next Questions' section inside summary_markdown (those are shown separately at the very end "
            "after the chart/table). Do NOT repeat every row as a Markdown table. "
            "When citing an overall sum across grouped rows, copy the exact figure from VERIFIED_PYTHON_COLUMN_TOTALS "
            "(NEVER compute sums mentally — if a total might double-count across rows or represents a non-additive measure, do not sum it). "
            "Clearly distinguish overall population totals from subset-applicable observations (e.g., if a business-status column is "
            "intentionally blank for non-business/PERSONAL loans per P2 metadata, state that it is not applicable to that loan type — "
            "NEVER describe intentionally blank fields as missing performance tracking). "
            "If zero rows were returned, explain plainly that no matching records were found and suggest checking "
            "filters, time period, or data availability. "
            "SEMANTIC ALIGNMENT RULE: Verify whether the Executed SQL's columns and dimensions actually measure the "
            "business concept asked in the Business Question. If they do NOT match (proxy mismatch — e.g., user asked "
            "about acquisition channels or training methods while SQL grouped by customer category or segment), lead "
            "summary_markdown by stating plainly that the requested information is unavailable in the available data "
            "(DATA_UNAVAILABLE / UNSUPPORTED_BY_DATA), set alignment_status to 'CONCERNS_FOUND', add the mismatch to "
            "concerns, and do NOT reframe unrelated counts as an answer. Preserve numerical figures only when they genuinely "
            "answer the original question. "
            "Distinguish NULL aggregate values (which may reflect filters "
            "matching no rows or NULL source data) from genuine zero values (0); NEVER report NULL as 0 or assume the "
            "entire dataset is empty from an all-NULL aggregate. Always distinguish association from causation (never claim "
            "a loan or feature caused an outcome from observational data). Present findings at the exact requested level "
            "(e.g., branch-level when asked by branch, not only portfolio totals). Briefly explain specialized business terms "
            "when helpful. Do NOT expose raw technical exception text, internal IDs, or JSON. "
            "Use the exact currency symbol/code from Enterprise Reporting Conventions (never assume '$').\n"
            "- alignment_status (string): exactly one of 'ALIGNED', 'CONCERNS_FOUND', 'INCONCLUSIVE'.\n"
            "- concerns (array of strings): concrete evidence-backed SQL/question/data/rule mismatches.\n"
            "- caveats (array of strings): genuine business limitations only (e.g. revenue != profit, partial period).\n"
            "- observations (array of strings): 1-3 short grounded findings from the returned rows (do not repeat the main answer verbatim).\n"
            "- recommended_follow_up_checks (array of strings): 2-3 short, natural follow-up business questions.\n\n"
            "Strict rules: Use ONLY provided evidence. Do NOT invent numbers, evidence, or references. "
            "Do NOT override RULE_MISMATCH, assign DQF or RV counts, calculate a formal confidence percentage, or issue RELEASE_VERIFIED."
        )
        fallback = {
            "summary_markdown": "",
            "alignment_status": "INCONCLUSIVE",
            "concerns": [],
            "caveats": ["AI-assisted advisory review unavailable or returned invalid structured output."],
            "observations": [],
            "recommended_follow_up_checks": [],
        }
        try:
            resp = self._call_with_retry(
                "summarize_analytical_result_json",
                lambda: self._client.models.generate_content(
                    model=self.model,
                    contents=prompt,
                    config=types.GenerateContentConfig(
                        response_mime_type="application/json",
                        temperature=0.0,
                        max_output_tokens=MAX_OUTPUT_TOKENS,
                    ),
                ),
                prompt_text=prompt,
            )
            if self._is_truncated_response(resp):
                return fallback
            raw_text = (getattr(resp, "text", None) or "").strip()
            parsed = json.loads(raw_text) if raw_text else None
        except Exception:  # noqa: BLE001
            if self.last_error_info:
                fallback["technical_error"] = dict(self.last_error_info)
            return fallback
        if not isinstance(parsed, dict):
            return fallback
        status = parsed.get("alignment_status")
        if status not in ("ALIGNED", "CONCERNS_FOUND", "INCONCLUSIVE"):
            return fallback
        return {
            "summary_markdown": str(parsed.get("summary_markdown") or "").strip(),
            "alignment_status": status,
            "concerns": [str(x) for x in parsed.get("concerns", []) if str(x).strip()]
            if isinstance(parsed.get("concerns"), list) else [],
            "caveats": [str(x) for x in parsed.get("caveats", []) if str(x).strip()]
            if isinstance(parsed.get("caveats"), list) else [],
            "observations": [str(x) for x in parsed.get("observations", []) if str(x).strip()]
            if isinstance(parsed.get("observations"), list) else [],
            "recommended_follow_up_checks": [
                str(x) for x in parsed.get("recommended_follow_up_checks", []) if str(x).strip()
            ] if isinstance(parsed.get("recommended_follow_up_checks"), list) else [],
        }


def build_gemini_function_declarations(
    tool_specs: Optional[list[dict[str, Any]]] = None,
) -> list[types.FunctionDeclaration]:
    """Convert declarative tool dicts into google.genai.types.FunctionDeclaration objects (M-03)."""
    if tool_specs is None:
        from orchestration.tool_dispatcher import get_gemini_function_declarations

        tool_specs = get_gemini_function_declarations()

    declarations: list[types.FunctionDeclaration] = []
    for spec in tool_specs:
        props: dict[str, types.Schema] = {}
        for param in spec.get("required", []):
            props[str(param)] = types.Schema(type=types.Type.STRING)
        for param in spec.get("optional", []):
            props[str(param)] = types.Schema(type=types.Type.STRING)
        declarations.append(
            types.FunctionDeclaration(
                name=str(spec["name"]),
                description=str(spec.get("description", "")),
                parameters=types.Schema(
                    type=types.Type.OBJECT,
                    properties=props,
                    required=[str(p) for p in spec.get("required", [])],
                ),
            )
        )
    return declarations


def assemble_domain_context_prompt(
    bundle: Any,
    max_chars: int = 4000,
    *,
    query: Optional[str] = None,
) -> str:
    """Assemble a bounded text summary of DomainContextBundle for Gemini prompts (NEW-03).

    When ``query`` is supplied, uses priority-aware Enterprise Business Rule Retrieval
    (no blind prefix truncation). Without ``query``, preserves legacy deterministic order.
    """
    if bundle is None or max_chars <= 0:
        return ""
    if query is not None and query.strip():
        from context.business_rule_retriever import retrieve_business_rules

        return retrieve_business_rules(query, bundle, max_chars=max_chars).prompt_text
    domain = getattr(bundle, "domain_name", None) or "unknown"
    docs = getattr(bundle, "documents", None) or {}
    parts = [f"Domain Context: {domain}"]
    if isinstance(docs, dict):
        for name, val in docs.items():
            content = val if isinstance(val, str) else str(getattr(val, "content", None) or getattr(val, "text", None) or "")
            parts.append(f"\n[{name}]\n{content}")
    else:
        for doc in docs:
            name = getattr(doc, "name", None) or getattr(doc, "filename", None) or "document"
            content = str(getattr(doc, "content", None) or getattr(doc, "text", None) or "")
            parts.append(f"\n[{name}]\n{content}")
    combined = "\n".join(parts)
    if len(combined) > max_chars:
        return combined[:max_chars]
    return combined


def run_bounded_gemini_tool_loop(
    workflow_manager: Any,
    workflow_id: str,
    model_step: Any,
    *,
    dispatcher: Any = None,
    python_sql_authorised: bool = False,
) -> dict[str, Any]:
    """Delegate multi-turn Gemini tool calling to WorkflowManager.run_bounded_tool_loop (NEW-02)."""
    return workflow_manager.run_bounded_tool_loop(
        workflow_id,
        dispatcher,
        model_step,
        python_sql_authorised=python_sql_authorised,
    )
