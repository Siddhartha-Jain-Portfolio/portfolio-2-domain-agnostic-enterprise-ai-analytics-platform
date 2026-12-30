"""Focused Stage 1 offline tests for hybrid ad-hoc validation & Gemini advisory review."""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from connections.gemini_client import GeminiClient
from projects.contracts import StageResult
from validation.ad_hoc_validator import reconcile_total_and_breakdown, run_ad_hoc_checks


class TestHybridAdHocValidation(unittest.TestCase):
    def _p4_ok(self, rows: list[dict], *, bytes_billed: int = 20_971_520) -> StageResult:
        return StageResult(
            "P4",
            "Completed",
            output={
                "sql": "SELECT region, total_revenue FROM orders_agg",
                "rows": rows,
                "row_count": len(rows),
                "bytes_billed": bytes_billed,
            },
        )

    def test_01_successful_deterministic_checks(self) -> None:
        rows = [
            {"region": "South", "total_revenue": 46410000.0},
            {"region": "North", "total_revenue": 39100000.0},
        ]
        rep = run_ad_hoc_checks("Revenue by region?", self._p4_ok(rows))
        self.assertFalse(rep.has_failures)
        self.assertFalse(rep.has_warnings)
        self.assertEqual(rep.row_count, 2)
        by_id = {c.check_id: c.status for c in rep.checks}
        self.assertEqual(by_id["ADHOC-EXEC"], "PASS")
        self.assertEqual(by_id["ADHOC-COST"], "PASS")
        self.assertEqual(by_id["ADHOC-NULLS"], "PASS")
        self.assertEqual(by_id["ADHOC-DUP"], "PASS")
        self.assertEqual(by_id["ADHOC-NEG"], "PASS")

    def test_02_missing_or_null_values_warned(self) -> None:
        rows = [{"region": "South", "total_revenue": None}, {"region": "North", "total_revenue": 100.0}]
        rep = run_ad_hoc_checks("Revenue by region?", self._p4_ok(rows))
        self.assertTrue(rep.has_warnings)
        null_chk = next(c for c in rep.checks if c.check_id == "ADHOC-NULLS")
        self.assertEqual(null_chk.status, "WARN")
        self.assertEqual(null_chk.details["null_counts"]["total_revenue"], 1)

    def test_03_grain_aware_duplicate_detection(self) -> None:
        # Repeated numeric values on distinct regions are NOT duplicates
        distinct_keys = [
            {"region": "South", "total_revenue": 500.0},
            {"region": "North", "total_revenue": 500.0},
        ]
        rep_ok = run_ad_hoc_checks("Revenue by region?", self._p4_ok(distinct_keys))
        self.assertEqual(next(c for c in rep_ok.checks if c.check_id == "ADHOC-DUP").status, "PASS")

        # Duplicate region key IS flagged
        dup_keys = [
            {"region": "South", "total_revenue": 500.0},
            {"region": "South", "total_revenue": 600.0},
        ]
        rep_dup = run_ad_hoc_checks("Revenue by region?", self._p4_ok(dup_keys))
        self.assertEqual(next(c for c in rep_dup.checks if c.check_id == "ADHOC-DUP").status, "WARN")

    def test_04_share_percentage_reconciliation(self) -> None:
        good_shares = [
            {"category": "Electronics", "revenue_share_pct": 74.0},
            {"category": "Home Goods", "revenue_share_pct": 14.0},
            {"category": "Apparel", "revenue_share_pct": 12.0},
        ]
        rep_ok = run_ad_hoc_checks("Category share?", self._p4_ok(good_shares))
        self.assertEqual(next(c for c in rep_ok.checks if c.check_id == "ADHOC-SHARE").status, "PASS")

        incomplete_shares = [
            {"category": "Electronics", "revenue_share_pct": 44.22},
            {"category": "Home Goods", "revenue_share_pct": 10.00},
        ]
        rep_warn = run_ad_hoc_checks("Category revenue share?", self._p4_ok(incomplete_shares))
        self.assertEqual(next(c for c in rep_warn.checks if c.check_id == "ADHOC-SHARE").status, "WARN")

    def test_05_and_06_synthetic_regional_revenue_reconciliation(self) -> None:
        # Synthetic matching breakdown (passes)
        matching_rows = [
            {"category": "Electronics", "revenue": 30_000_000.00},
            {"category": "Home Goods", "revenue": 10_000_000.00},
            {"category": "Apparel", "revenue": 6_410_000.00},
        ]
        chk_pass = reconcile_total_and_breakdown(46_410_000.00, matching_rows, "revenue")
        self.assertEqual(chk_pass.status, "PASS")

        # Synthetic mismatch modeled after observed discrepancy (fails & reports difference)
        mismatch_rows = [
            {"category": "Electronics", "revenue": 13_240_000.00},
            {"category": "Home Goods", "revenue": 2_470_000.00},
            {"category": "Apparel", "revenue": 2_150_000.00},
        ]
        rep_bad = run_ad_hoc_checks(
            "South H1 2025 category revenue?",
            self._p4_ok(mismatch_rows),
            reconciliation_total=46_410_000.00,
            reconciliation_column="revenue",
        )
        self.assertTrue(rep_bad.has_failures)
        recon = next(c for c in rep_bad.checks if c.check_id == "ADHOC-RECON")
        self.assertEqual(recon.status, "FAIL")
        self.assertAlmostEqual(recon.details["breakdown_sum"], 17_860_000.00)
        self.assertAlmostEqual(recon.details["difference"], -28_550_000.00)

    def test_07_gemini_aligned_structured_response(self) -> None:
        client = GeminiClient()
        payload = {
            "summary_markdown": "**Answer**\nSouth led with 46.41M.",
            "alignment_status": "ALIGNED",
            "concerns": [],
            "caveats": ["Revenue is not profit."],
            "observations": ["South is highest."],
            "recommended_follow_up_checks": ["Compare against FULFILLED filter definition."],
        }
        fake = MagicMock()
        fake.models.generate_content.return_value = SimpleNamespace(text=json.dumps(payload))
        client._client = fake

        res = client.summarize_analytical_result(
            "Which region led?",
            "SELECT region, SUM(line_net_total) FROM orders GROUP BY region",
            [{"region": "South", "rev": 46410000}],
            "NOT_APPLICABLE (ad-hoc)",
            return_structured=True,
        )
        self.assertEqual(res["alignment_status"], "ALIGNED")
        self.assertEqual(res["concerns"], [])
        self.assertNotIn("dqf_count", res)
        self.assertNotIn("confidence_score", res)

    def test_08_gemini_concerns_structured_response(self) -> None:
        client = GeminiClient()
        payload = {
            "summary_markdown": "**Answer**\nCategory sum is 17.86M.",
            "alignment_status": "CONCERNS_FOUND",
            "concerns": ["SQL filters to Q1 2025 instead of H1 2025."],
            "caveats": ["Verify date filter before reporting."],
            "observations": ["Electronics is largest category."],
            "recommended_follow_up_checks": ["Re-run with full H1 2025 IST window."],
        }
        fake = MagicMock()
        fake.models.generate_content.return_value = SimpleNamespace(text=json.dumps(payload))
        client._client = fake

        res = client.summarize_analytical_result(
            "South H1 2025 category revenue?",
            "SELECT category, SUM(line_net_total) FROM base WHERE quarter = 1 GROUP BY category",
            [{"category": "Electronics", "rev": 13240000}],
            "NOT_APPLICABLE (ad-hoc)",
            return_structured=True,
        )
        self.assertEqual(res["alignment_status"], "CONCERNS_FOUND")
        self.assertEqual(len(res["concerns"]), 1)

    def test_09_and_10_gemini_failure_or_malformed_returns_inconclusive_and_preserves_p4(self) -> None:
        p4_res = self._p4_ok([{"region": "South", "total_revenue": 46410000.0}])
        client = GeminiClient()

        # Malformed JSON
        fake_bad = MagicMock()
        fake_bad.models.generate_content.return_value = SimpleNamespace(text="not-json")
        client._client = fake_bad
        r_bad = client.summarize_analytical_result("Q?", "SELECT 1", p4_res.output["rows"], "N/A", return_structured=True)
        self.assertEqual(r_bad["alignment_status"], "INCONCLUSIVE")

        # API error (e.g. 503 UNAVAILABLE)
        fake_err = MagicMock()
        fake_err.models.generate_content.side_effect = RuntimeError("503 UNAVAILABLE")
        client._client = fake_err
        r_err = client.summarize_analytical_result("Q?", "SELECT 1", p4_res.output["rows"], "N/A", return_structured=True)
        self.assertEqual(r_err["alignment_status"], "INCONCLUSIVE")

        # Original P4 rows remain completely intact
        self.assertEqual(p4_res.output["rows"], [{"region": "South", "total_revenue": 46410000.0}])


if __name__ == "__main__":
    unittest.main()
