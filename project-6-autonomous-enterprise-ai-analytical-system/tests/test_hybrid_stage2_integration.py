"""Stage 2 offline integration tests for hybrid AI-assisted validation wired into ui_formatter/app."""

from __future__ import annotations

import py_compile
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from projects.contracts import AnalyticsRequest, AnalyticsResponse, StageResult, ValidationStateRecord
from ui_formatter import format_analytics_response
from validation.ad_hoc_validator import run_ad_hoc_checks


class TestHybridStage2Integration(unittest.TestCase):
    def _resp(self, rows: list[dict], *, p4_status: str = "Completed", overall: str = "Completed", bytes_billed: int = 20_971_520) -> AnalyticsResponse:
        return AnalyticsResponse(
            request=AnalyticsRequest("South H1 2025 revenue?", "nova_retail"),
            overall_status=overall,  # type: ignore[arg-type]
            stage_results={
                "P4": StageResult(
                    "P4",
                    p4_status,  # type: ignore[arg-type]
                    output={
                        "sql": "SELECT region, total_revenue FROM base",
                        "rows": rows,
                        "row_count": len(rows),
                        "bytes_billed": bytes_billed,
                    },
                )
            },
            validation_state=ValidationStateRecord(
                check_statuses={"dqf_checks": "UNAVAILABLE", "rv_checks": "UNAVAILABLE"},
                correction_status="NONE_REQUIRED",
                release_state="HELD_UNRESOLVED",
            ),
        )

    def test_01_clean_adhoc_with_aligned_review_is_answered_not_formally_verified(self) -> None:
        resp = self._resp([{"region": "South", "total_revenue": 46_410_000.0}])
        rep = run_ad_hoc_checks(resp.request.user_query, resp.stage_results["P4"])
        adv = {"summary_markdown": "South led.", "alignment_status": "ALIGNED", "concerns": [], "caveats": [], "observations": [], "recommended_follow_up_checks": []}
        view = format_analytics_response(resp, ad_hoc_report=rep, advisory_review=adv, formal_p5_applicable=False)

        self.assertEqual(view["usability"]["status"], "ANSWERED")
        self.assertFalse(view["usability"]["is_formally_verified"])
        self.assertIn("NOT_APPLICABLE", view["formal_p5_status_note"])
        self.assertEqual(view["validation"]["release_state"], "HELD_UNRESOLVED")

    def test_02_deterministic_fail_cannot_be_overridden_by_gemini_aligned(self) -> None:
        # Reconciliation mismatch causes deterministic FAIL
        rows = [{"category": "Electronics", "revenue": 13_240_000.0}, {"category": "Home Goods", "revenue": 2_470_000.0}, {"category": "Apparel", "revenue": 2_150_000.0}]
        resp = self._resp(rows)
        rep = run_ad_hoc_checks(
            resp.request.user_query,
            resp.stage_results["P4"],
            reconciliation_total=46_410_000.0,
            reconciliation_column="revenue",
        )
        self.assertTrue(rep.has_failures)
        adv_aligned = {"summary_markdown": "Looks fine.", "alignment_status": "ALIGNED", "concerns": [], "caveats": [], "observations": [], "recommended_follow_up_checks": []}
        view = format_analytics_response(resp, ad_hoc_report=rep, advisory_review=adv_aligned, formal_p5_applicable=False)

        self.assertEqual(view["usability"]["status"], "ANSWERED_WITH_CONCERNS")
        self.assertFalse(view["usability"]["is_formally_verified"])

    def test_03_nulls_or_duplicates_yield_answered_with_caveats(self) -> None:
        rows = [{"region": "South", "total_revenue": None}, {"region": "South", "total_revenue": 100.0}]
        resp = self._resp(rows)
        rep = run_ad_hoc_checks(resp.request.user_query, resp.stage_results["P4"])
        adv = {"alignment_status": "ALIGNED", "concerns": [], "caveats": [], "observations": [], "recommended_follow_up_checks": []}
        view = format_analytics_response(resp, ad_hoc_report=rep, advisory_review=adv, formal_p5_applicable=False)
        self.assertEqual(view["usability"]["status"], "ANSWERED_WITH_CAVEATS")

    def test_04_gemini_concerns_yield_answered_with_concerns(self) -> None:
        resp = self._resp([{"region": "South", "total_revenue": 17_860_000.0}])
        rep = run_ad_hoc_checks(resp.request.user_query, resp.stage_results["P4"])
        adv = {
            "summary_markdown": "Review date filter.",
            "alignment_status": "CONCERNS_FOUND",
            "concerns": ["SQL filtered to Q1 instead of H1."],
            "caveats": [],
            "observations": [],
            "recommended_follow_up_checks": [],
        }
        view = format_analytics_response(resp, ad_hoc_report=rep, advisory_review=adv, formal_p5_applicable=False)
        self.assertEqual(view["usability"]["status"], "ANSWERED_WITH_CONCERNS")
        self.assertIn("Q1 instead of H1", view["usability"]["caveats"][0])

    def test_05_gemini_inconclusive_preserves_rows_and_caveats(self) -> None:
        rows = [{"region": "South", "total_revenue": 46_410_000.0}]
        resp = self._resp(rows)
        rep = run_ad_hoc_checks(resp.request.user_query, resp.stage_results["P4"])
        adv = {"summary_markdown": "", "alignment_status": "INCONCLUSIVE", "concerns": [], "caveats": ["Review unavailable."], "observations": [], "recommended_follow_up_checks": []}
        view = format_analytics_response(resp, ad_hoc_report=rep, advisory_review=adv, formal_p5_applicable=False)
        self.assertEqual(view["usability"]["status"], "ANSWERED_WITH_CAVEATS")
        self.assertEqual(view["result_rows"], rows)

    def test_06_zero_rows_and_blocked_or_failed(self) -> None:
        z_resp = self._resp([], overall="Held")
        z_rep = run_ad_hoc_checks(z_resp.request.user_query, z_resp.stage_results["P4"])
        self.assertEqual(format_analytics_response(z_resp, ad_hoc_report=z_rep, formal_p5_applicable=False)["usability"]["status"], "ANSWERED_ZERO_ROWS")

        f_resp = self._resp([], p4_status="Failed", overall="Failed")
        f_rep = run_ad_hoc_checks(f_resp.request.user_query, f_resp.stage_results["P4"])
        self.assertEqual(format_analytics_response(f_resp, ad_hoc_report=f_rep, formal_p5_applicable=False)["usability"]["status"], "BLOCKED_OR_FAILED")

    def test_07_formal_benchmark_retains_p5_release_verified(self) -> None:
        resp = AnalyticsResponse(
            request=AnalyticsRequest("B01?", "nova_retail"),
            overall_status="Completed",
            stage_results={"P4": StageResult("P4", "Completed", output={"rows": [{"n": 1}]})},
            validation_state=ValidationStateRecord(
                check_statuses={"dqf_checks": "PASSED", "rv_checks": "PASSED"},
                correction_status="NONE_REQUIRED",
                release_state="RELEASE_VERIFIED",
                dqf_count=0,
                rv_count=0,
            ),
        )
        view = format_analytics_response(resp, formal_p5_applicable=True)
        self.assertEqual(view["usability"]["status"], "ANSWERED")
        self.assertTrue(view["usability"]["is_formally_verified"])
        self.assertEqual(view["formal_p5_status_note"], "RELEASE_VERIFIED")

    def test_08_app_py_wires_stage2_and_compiles(self) -> None:
        app_path = ROOT / "app.py"
        py_compile.compile(str(app_path), doraise=True)
        src = app_path.read_text(encoding="utf-8")
        self.assertIn("run_ad_hoc_checks", src)
        self.assertIn("return_structured=True", src)
        self.assertIn("formal_p5_applicable=False", src)
        self.assertIn("ANSWERED_WITH_CONCERNS", src)
        self.assertIn("Layer 1 — Deterministic Ad-Hoc Checks", src)
        self.assertNotIn("Layer 2 — Gemini Advisory Review", src)


if __name__ == "__main__":
    unittest.main()
