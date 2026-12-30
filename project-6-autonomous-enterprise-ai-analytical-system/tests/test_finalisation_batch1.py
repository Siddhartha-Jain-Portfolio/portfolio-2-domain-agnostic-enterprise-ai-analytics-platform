"""Focused offline tests for Finalisation Batch 1 (retrieval, alignment, % semantics, prompts)."""

from __future__ import annotations

import inspect
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from connections.gemini_client import GeminiClient
from context.business_rule_retriever import index_domain_documents, retrieve_business_rules
from engines.p4_engine import P4Engine
from projects.contracts import StageResult
from projects.domain_context import DomainContextBundle, load_domain_context
from validation.ad_hoc_validator import run_ad_hoc_checks
from validation.rule_alignment import check_sql_rule_alignment


class TestFinalisationBatch1(unittest.TestCase):
    def test_01_parent_heading_breadcrumbs_preserved(self) -> None:
        bundle = DomainContextBundle(
            domain_name="TestCo",
            folder_path=ROOT,
            documents={
                "Rules.md": "## BR-SALES-04 Line Net Value\n### Calculation\nline_net_total = qty * price - discount."
            },
        )
        chunks = index_domain_documents(bundle)
        self.assertTrue(any("BR-SALES-04 Line Net Value :: Calculation" in c.section_title for c in chunks))
        self.assertTrue(any(c.rule_id == "BR-SALES-04" for c in chunks))

    def test_02_inr_and_asia_kolkata_in_all_five_representative_questions(self) -> None:
        bundle = load_domain_context(ROOT.parent / "02 Enterprise Documents (Nova Retail)", domain_name="Nova Retail")
        questions = [
            "What was the total sales revenue in the South region during the first half of 2025?",
            "Which region had the highest number of fulfilled orders in H1 2025?",
            "Which product category contributed the most revenue in H1 2025?",
            "What is the current stockout rate and inventory stock value?",
            "Which region has the highest approved product return rate for customers?",
        ]
        for q in questions:
            pkg = retrieve_business_rules(q, bundle, max_chars=4000)
            self.assertIn("INR", pkg.conventions_text, msg=f"Missing INR for: {q}")
            self.assertIn("Asia/Kolkata", pkg.conventions_text, msg=f"Missing Asia/Kolkata for: {q}")

    def test_03_rule_alignment_distinguishes_prose_only_vs_not_applicable(self) -> None:
        r_na = check_sql_rule_alignment("How many stores?", "SELECT COUNT(*) FROM stores", [], prose_rules_available=False)
        self.assertEqual(r_na.overall_state, "NOT_APPLICABLE")

        r_prose = check_sql_rule_alignment("Total revenue?", "SELECT 1", [], prose_rules_available=True)
        self.assertEqual(r_prose.overall_state, "RULE_UNVERIFIED")
        self.assertTrue(any("prose-based" in lim for lim in r_prose.limitations))

    def test_04_percentage_validation_handles_margins_topn_and_complete_shares(self) -> None:
        def _p4(rows: list[dict]) -> StageResult:
            return StageResult("P4", "Completed", output={"rows": rows, "bytes_billed": 1024})

        # Individual gross margin % must NOT trigger sum-to-100% WARN
        rep_margin = run_ad_hoc_checks(
            "Gross margin by category?",
            _p4([{"category": "Electronics", "gross_margin_pct": 28.5}, {"category": "Apparel", "gross_margin_pct": 42.1}]),
        )
        self.assertEqual(next(c for c in rep_margin.checks if c.check_id == "ADHOC-SHARE").status, "NOT_APPLICABLE")
        self.assertFalse(rep_margin.has_warnings)

        # Top-N subset shares must NOT trigger sum-to-100% WARN
        rep_topn = run_ad_hoc_checks(
            "Top 5 products revenue share?",
            _p4([{"product_name": "A", "revenue_share_pct": 12.0}, {"product_name": "B", "revenue_share_pct": 9.5}]),
        )
        self.assertEqual(next(c for c in rep_topn.checks if c.check_id == "ADHOC-SHARE").status, "NOT_APPLICABLE")

        # Complete breakdown that doesn't sum to 100% SHOULD still WARN
        rep_bad = run_ad_hoc_checks(
            "Category revenue contribution?",
            _p4([{"category": "A", "revenue_share_pct": 40.0}, {"category": "B", "revenue_share_pct": 20.0}]),
        )
        self.assertEqual(next(c for c in rep_bad.checks if c.check_id == "ADHOC-SHARE").status, "WARN")

    def test_05_p4_and_gemini_prompt_guardrails_present(self) -> None:
        p4_src = inspect.getsource(P4Engine.run)
        self.assertIn("complete SQL aggregation", p4_src)
        self.assertIn("snapshot", p4_src)

        gem_src = inspect.getsource(GeminiClient.summarize_analytical_result)
        self.assertIn("zero rows", gem_src)
        self.assertIn("Assumptions & Caveats", gem_src)


if __name__ == "__main__":
    unittest.main()
