"""Offline tests for conversational intelligence, company intros, and anti-fan-out fixes."""

from __future__ import annotations

import csv
import py_compile
import sys
import unittest
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORKSPACE_ROOT = ROOT.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from context.conversation_controller import assess_user_message, classify_question_intent
from context.enterprise_registry import resolve_enterprise_profile
from context.knowledge_responder import answer_enterprise_knowledge_question


class TestConversationalIntelligenceFixes(unittest.TestCase):
    def test_01_connected_questions_not_split(self) -> None:
        for q in (
            "What is the current Gross NPA Ratio and how many borrowers are in default?",
            "Tell me about Sidra Bank and what makes it different?",
            "What are billed revenue and operating cash flow in 2025?",
            "How many savings accounts and total active loans exist per branch?",
            "How many borrowers have taken loans, how much have they borrowed and how have their businesses performed?",
        ):
            d = assess_user_message(q)
            self.assertEqual(d.action, "execute", f"Unexpected action for connected question: {q}")
            self.assertEqual(d.resolved_question, q)

    def test_02_multi_question_no_longer_auto_split_and_causal_alternatives_grounded(self) -> None:
        d1 = assess_user_message("Which region performed best, and which products generated the highest revenue?")
        self.assertEqual(d1.action, "execute")
        self.assertEqual(d1.resolved_question, "Which region performed best, and which products generated the highest revenue?")

        d2 = assess_user_message("What is total revenue? Who are the top customers?")
        self.assertEqual(d2.action, "execute")

        sb = resolve_enterprise_profile("sidra_bank", workspace_root=WORKSPACE_ROOT)
        dc = assess_user_message("How have loans helped businesses?", domain_folder=sb.domain_folder)
        self.assertEqual(dc.action, "clarify")
        self.assertIn("causation", dc.message.lower())
        self.assertTrue(dc.sub_questions)

    def test_03_company_intro_questions_route_and_answer_from_profile_all_three(self) -> None:
        intro_questions = [
            "Tell me about this company",
            "Explain the business in simple language",
            "What does this company do?",
            "What makes this business different?",
        ]
        for q in intro_questions:
            self.assertEqual(classify_question_intent(q), "knowledge", f"Failed intent for: {q}")

        for ds_id, expected_marker in [
            ("nova_retail", "Nova Retail"),
            ("sidra_bank", "Uttar Pradesh"),
            ("sidra_packaging", "corrugated"),
        ]:
            p = resolve_enterprise_profile(ds_id, workspace_root=WORKSPACE_ROOT)
            resp = answer_enterprise_knowledge_question(
                "Explain the business in simple language",
                p.domain_folder,
                domain_name=p.display_name,
                llm_client=None,
            )
            self.assertIn(expected_marker.lower(), resp.answer_markdown.lower())
            self.assertIn("company profile", resp.answer_markdown.lower())
            self.assertTrue(any("Company_Profile.md" in s for s in resp.sources))

    def test_04_follow_up_clarification_retains_business_concept(self) -> None:
        prev = "How many borrowers fall into each business status?"
        fu = assess_user_message(
            "I mean business status: EXPANDED, OPERATING, CLOSED",
            last_question=prev,
            last_intent="analytical",
        )
        self.assertEqual(fu.action, "execute")
        self.assertEqual(fu.follow_up_type, "follow_up")
        self.assertIn(prev, fu.resolved_question)
        self.assertIn("EXPANDED, OPERATING, CLOSED", fu.resolved_question)

    def test_05_p4_and_gemini_prompts_contain_fanout_disambiguation_and_causation_rules(self) -> None:
        p4_src = (ROOT / "engines" / "p4_engine.py").read_text(encoding="utf-8")
        self.assertIn("CRITICAL ANTI-FAN-OUT RULE", p4_src)
        self.assertIn("DISAMBIGUATION RULE", p4_src)
        self.assertIn("use LEFT JOIN rather than INNER JOIN", p4_src)
        self.assertIn("SUBSET-ATTRIBUTE SCOPE RULE", p4_src)
        self.assertIn("business_status", p4_src)
        gc_src = (ROOT / "connections" / "gemini_client.py").read_text(encoding="utf-8")
        self.assertIn("association from causation", gc_src)
        self.assertIn("exact requested level", gc_src)
        self.assertIn("VERIFIED_PYTHON_COLUMN_TOTALS", gc_src)

    def test_08_compute_verified_column_totals_exact_decimal(self) -> None:
        from context.ux_helpers import compute_verified_column_totals

        rows = [
            {"loan_type": "SMALL_BUSINESS", "borrowers": 529, "total_loan_amount": "300646000.00", "npa_ratio": 1.79},
            {"loan_type": "PERSONAL", "borrowers": 921, "total_loan_amount": "51210000.00", "npa_ratio": 1.20},
        ]
        totals = compute_verified_column_totals(rows)
        self.assertEqual(totals["borrowers"]["raw"], "1450")
        self.assertEqual(totals["borrowers"]["formatted"], "1,450")
        self.assertEqual(totals["total_loan_amount"]["raw"], "351856000.00")
        self.assertEqual(totals["total_loan_amount"]["formatted"], "₹351,856,000.00")
        self.assertNotIn("npa_ratio", totals)  # non-additive excluded!

    def test_06_sidra_bank_source_csv_branch_counts_are_distinct_and_clean(self) -> None:
        base = WORKSPACE_ROOT / "02 Enterprise Documents (Sidra Bank)" / "database files"
        if not base.is_dir():
            self.skipTest("Local-only raw CSV fixture directory is intentionally excluded from the public GitHub layout.")
        with open(base / "sidra_bank_customers.csv", encoding="utf-8") as f:
            cust = Counter(r["branch_id"] for r in csv.DictReader(f))
        with open(base / "sidra_bank_savings_accounts.csv", encoding="utf-8") as f:
            sav = Counter(r["branch_id"] for r in csv.DictReader(f))
        with open(base / "sidra_bank_loans.csv", encoding="utf-8") as f:
            loans = Counter(r["branch_id"] for r in csv.DictReader(f))
        self.assertEqual(sum(cust.values()), 2800)
        self.assertEqual(sum(sav.values()), 2550)
        self.assertEqual(sum(loans.values()), 1450)
        # Counts across tables for BR-001 must NOT be identical
        self.assertNotEqual(cust["BR-001"], sav["BR-001"])
        self.assertNotEqual(sav["BR-001"], loans["BR-001"])

    def test_07_modified_modules_compile(self) -> None:
        for rel in (
            "app.py",
            "context/conversation_controller.py",
            "context/knowledge_responder.py",
            "engines/p4_engine.py",
            "connections/gemini_client.py",
        ):
            py_compile.compile(str(ROOT / rel), doraise=True)


if __name__ == "__main__":
    unittest.main()
