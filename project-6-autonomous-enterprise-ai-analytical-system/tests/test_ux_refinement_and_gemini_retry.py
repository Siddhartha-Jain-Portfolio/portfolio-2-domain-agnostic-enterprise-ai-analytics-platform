"""Offline tests for UX Refinement & Gemini API Reliability (zero live calls)."""

from __future__ import annotations

import json
import py_compile
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
WORKSPACE_ROOT = ROOT.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from connections.gemini_client import GeminiClient, classify_gemini_error
from context.enterprise_registry import resolve_enterprise_profile
from context.knowledge_responder import answer_enterprise_knowledge_question
from context.ux_helpers import (
    build_altair_chart,
    classify_failure_for_business,
    extract_business_caveats,
    generate_follow_up_questions,
    strip_embedded_follow_ups,
    summarize_rows_plain_english,
)


class _FakeAPIError(Exception):
    def __init__(self, message: str, code: int | None = None) -> None:
        super().__init__(message)
        self.code = code


class _SequencedModels:
    def __init__(self, outcomes: list[object]) -> None:
        self.outcomes = list(outcomes)
        self.calls = 0

    def generate_content(self, **kwargs):
        idx = self.calls
        self.calls += 1
        outcome = self.outcomes[idx]
        if isinstance(outcome, Exception):
            raise outcome
        return SimpleNamespace(text=outcome)


class TestUXRefinementAndGeminiRetry(unittest.TestCase):
    def _make_mock_gemini(self, outcomes: list[object], sleeps: list[float]) -> GeminiClient:
        gc = GeminiClient.__new__(GeminiClient)
        gc.api_key = "fake-test-key"
        gc.model = "gemini-3.5-flash-lite"
        gc.timeout_ms = 45_000
        gc.max_transient_retries = 2
        gc.retry_delays = (1.0, 2.5)
        gc._sleep_fn = sleeps.append
        gc._jitter_fn = lambda a, b: 0.0
        gc.last_error_info = None
        gc._client = SimpleNamespace(models=_SequencedModels(outcomes))
        return gc

    def test_01_company_information_all_three_enterprises(self) -> None:
        for ds_id, q, expected in [
            ("nova_retail", "What currency, timezone, and fiscal calendar does Nova Retail use for reporting?", "Indian Rupee"),
            ("sidra_bank", "What benchmark KPIs and caveats are documented for Sidra Bank?", "2022-01-01"),
            ("sidra_packaging", "What currency and capacity ceiling does Sidra Packaging use?", "100 MT/month"),
        ]:
            p = resolve_enterprise_profile(ds_id, workspace_root=WORKSPACE_ROOT)
            resp = answer_enterprise_knowledge_question(q, p.domain_folder, domain_name=p.display_name, llm_client=None)
            self.assertIn(expected, resp.answer_markdown)
            self.assertNotIn("{", resp.answer_markdown)

    def test_02_plain_english_explanation_for_store_count_table(self) -> None:
        rows = [
            {"channel_type": "Physical POS", "store_count": 18},
            {"channel_type": "E-Commerce", "store_count": 1},
        ]
        summary = summarize_rows_plain_english(rows, "How many stores by channel?")
        self.assertIn("Physical POS", summary)
        self.assertIn("18", summary)
        self.assertIn("E-Commerce", summary)
        self.assertIn("1", summary)
        self.assertIn("19", summary)  # additive count summed honestly

    def test_03_plain_english_explanation_time_series_and_non_additive_rates(self) -> None:
        ts_rows = [
            {"month": "2025-01", "output_mt": 70.0},
            {"month": "2025-02", "output_mt": 95.53},
            {"month": "2025-03", "output_mt": 80.2},
        ]
        ts_summary = summarize_rows_plain_english(ts_rows, "Monthly output MT")
        self.assertIn("2025-01 to 2025-03", ts_summary)
        self.assertIn("2025-02", ts_summary)
        self.assertIn("95.53 MT", ts_summary)
        self.assertIsNotNone(build_altair_chart(ts_rows, "Monthly output MT"))

        # Must NOT sum non-additive percentages/ratios!
        rate_rows = [
            {"branch": "Fatehpur", "npa_ratio": 2.1},
            {"branch": "Bahraich", "npa_ratio": 1.5},
        ]
        rate_summary = summarize_rows_plain_english(rate_rows, "NPA ratio by branch")
        self.assertNotIn("Combined total", rate_summary)

    def test_04_strip_embedded_follow_ups_and_preserve_caveats(self) -> None:
        raw_md = (
            "Physical POS leads with 18 stores while E-Commerce has 1 store.\n\n"
            "### Suggested Follow-Up Questions\n"
            "- How do sales compare by channel?\n"
            "- Which store had the highest sales?"
        )
        cleaned = strip_embedded_follow_ups(raw_md)
        self.assertIn("18 stores", cleaned)
        self.assertNotIn("Suggested Follow-Up Questions", cleaned)
        self.assertNotIn("How do sales compare", cleaned)

        caveats = extract_business_caveats(
            [
                "AI-assisted advisory review is INCONCLUSIVE.",
                "2026 H1 covers only six months.",
            ]
        )
        self.assertEqual(caveats, ["2026 H1 covers only six months."])

    def test_05_follow_up_placement_strictly_last_in_app_renderer(self) -> None:
        src = (ROOT / "app.py").read_text(encoding="utf-8")
        fn_start = src.index("def _render_assistant_message(")
        fn_end = src.index("\ndef _render_explore_data_tab(")
        body = src[fn_start:fn_end]
        pos_answer = body.index("strip_embedded_follow_ups")
        pos_obs = body.index('msg.get("observations")')
        pos_chart = body.index("build_altair_chart")
        pos_caveats = body.index('msg.get("caveats")')
        pos_basis = body.index('msg.get("reporting_basis")')
        pos_follow = body.index('msg.get("follow_ups")')
        self.assertTrue(pos_answer < pos_obs < pos_chart < pos_caveats < pos_basis < pos_follow)

    def test_06_gemini_503_retries_and_succeeds_bounded(self) -> None:
        sleeps: list[float] = []
        gc = self._make_mock_gemini(
            [
                _FakeAPIError("503 UNAVAILABLE: high demand", code=503),
                json.dumps({"ok": True}),
            ],
            sleeps,
        )
        res = gc.generate_json("sys", "usr")
        self.assertEqual(res, {"ok": True})
        self.assertEqual(gc._client.models.calls, 2)
        self.assertEqual(sleeps, [1.0])

    def test_07_gemini_503_stops_at_max_attempts_and_records_info(self) -> None:
        sleeps: list[float] = []
        gc = self._make_mock_gemini(
            [
                _FakeAPIError("503 UNAVAILABLE", code=503),
                _FakeAPIError("503 UNAVAILABLE", code=503),
                _FakeAPIError("503 UNAVAILABLE", code=503),
            ],
            sleeps,
        )
        with self.assertRaises(_FakeAPIError):
            gc.generate_json("sys", "usr")
        self.assertEqual(gc._client.models.calls, 3)  # 1 initial + 2 retries max
        self.assertEqual(sleeps, [1.0, 2.5])
        self.assertEqual(gc.last_error_info["category"], "service_busy")
        self.assertEqual(gc.last_error_info["status_code"], 503)

    def test_08_gemini_timeout_burst_429_daily_quota_and_auth_classification(self) -> None:
        self.assertTrue(classify_gemini_error(_FakeAPIError("ReadTimeout timed out"))["retryable"])
        self.assertEqual(classify_gemini_error(_FakeAPIError("ReadTimeout timed out"))["category"], "timeout")
        burst = classify_gemini_error(_FakeAPIError("429 RESOURCE_EXHAUSTED rate limit", code=429))
        self.assertTrue(burst["retryable"])
        self.assertEqual(burst["category"], "quota")
        daily = classify_gemini_error(_FakeAPIError("429 quota exceeded per day", code=429))
        self.assertFalse(daily["retryable"])
        auth = classify_gemini_error(_FakeAPIError("401 API_KEY_INVALID", code=401))
        self.assertFalse(auth["retryable"])
        self.assertEqual(auth["category"], "auth")

        # Auth error must NOT retry
        sleeps: list[float] = []
        gc = self._make_mock_gemini([_FakeAPIError("401 API_KEY_INVALID", code=401)], sleeps)
        with self.assertRaises(_FakeAPIError):
            gc.generate_json("sys", "usr")
        self.assertEqual(gc._client.models.calls, 1)
        self.assertEqual(sleeps, [])

    def test_09_summarize_fallback_preserves_technical_error_and_omits_fake_followups(self) -> None:
        sleeps: list[float] = []
        gc = self._make_mock_gemini(
            [
                _FakeAPIError("503 UNAVAILABLE", code=503),
                _FakeAPIError("503 UNAVAILABLE", code=503),
                _FakeAPIError("503 UNAVAILABLE", code=503),
            ],
            sleeps,
        )
        fb = gc.summarize_analytical_result(
            "Count stores by channel",
            "SELECT channel_type, COUNT(*) FROM stores GROUP BY 1",
            [{"channel_type": "Physical POS", "store_count": 18}],
            "NOT_APPLICABLE",
            return_structured=True,
        )
        self.assertEqual(fb["alignment_status"], "INCONCLUSIVE")
        self.assertEqual(fb["technical_error"]["category"], "service_busy")
        self.assertEqual(fb["recommended_follow_up_checks"], [])

        # Retry classification for UI
        fview = classify_failure_for_business("503 UNAVAILABLE", live_mode=True)
        self.assertTrue(fview.can_retry)

    def test_10_enterprise_switch_clears_context_and_compiles(self) -> None:
        import app as st_app

        fake_state = SimpleNamespace(
            chat_messages=[{"role": "user", "content": "Old question"}],
            pending_clarification="p",
            last_analytical_question="Old",
            last_intent="analytical",
            last_technical_view={"sql": "SELECT 1"},
            pending_starter="queued",
            context_manager=object(),
            workflow_manager=object(),
        )
        with patch.object(st_app.st, "session_state", fake_state):
            st_app._reset_conversation_context()
        self.assertEqual(fake_state.chat_messages, [])
        self.assertIsNone(fake_state.pending_starter)
        py_compile.compile(str(ROOT / "app.py"), doraise=True)
        py_compile.compile(str(ROOT / "connections" / "gemini_client.py"), doraise=True)
        py_compile.compile(str(ROOT / "context" / "ux_helpers.py"), doraise=True)


if __name__ == "__main__":
    unittest.main()
