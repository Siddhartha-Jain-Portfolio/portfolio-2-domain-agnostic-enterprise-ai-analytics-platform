"""Offline regression tests for semantic alignment and unsupported concept handling.

Covers all three enterprise environments (Nova Retail, Sidra Bank, Sidra Packaging):
- Negative tests: qualitative process/channel/method questions route away from BigQuery SQL
  and trigger deterministic ADHOC-SEMANTIC warnings if proxy SQL is ever evaluated.
- Positive tests: SM-1, SM-2, SM-3, and category/regional breakdowns remain analytical.
- Prompt / contract tests: P3, P4, and summary prompts include strict anti-proxy rules.
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest.mock import MagicMock

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from context.conversation_controller import assess_user_message, classify_question_intent
from context.ux_helpers import classify_failure_for_business
from projects.contracts import StageResult
from validation.ad_hoc_validator import run_ad_hoc_checks


def _completed_p4(sql: str, rows: list[dict]) -> StageResult:
    return StageResult(
        stage="P4",
        execution_status="Completed",
        spec_version="v1.0.7",
        si_version="v1.2",
        schema_version="v1.0",
        sources_loaded=True,
        validation_performed=True,
        output={
            "sql": sql,
            "rows": rows,
            "row_count": len(rows),
            "bytes_processed": 0,
            "bytes_billed": 0,
        },
    )


class TestSemanticAlignmentAndUnsupportedConcepts(unittest.TestCase):
    # --- Negative tests across all 3 enterprises ---

    def test_01_sidra_packaging_client_acquisition_routes_to_knowledge(self) -> None:
        q = "How do you usually acquire new clients? Through references, direct sales or digital marketing?"
        decision = assess_user_message(q)
        self.assertEqual(decision.intent, "knowledge")
        self.assertEqual(classify_question_intent(q), "knowledge")

    def test_02_nova_retail_staff_training_routes_to_knowledge(self) -> None:
        q = "How do you usually train store staff? Through workshops, shadowing or online courses?"
        decision = assess_user_message(q)
        self.assertEqual(decision.intent, "knowledge")

    def test_03_sidra_bank_loan_officer_sourcing_routes_to_knowledge(self) -> None:
        q = "How do loan officers usually find borrowers? Through referrals, local agents or advertising?"
        decision = assess_user_message(q)
        self.assertEqual(classify_question_intent(q), "knowledge")
        # Either blocked immediately as unanswerable (zero LLM/BQ) or routed to doc-grounded knowledge
        self.assertTrue(decision.action == "unanswerable" or decision.intent == "knowledge")

    def test_04_deterministic_semantic_validator_flags_proxy_sql(self) -> None:
        cases = [
            (
                "How do you usually acquire new clients? Through references, direct sales or digital marketing?",
                "SELECT customer_category, COUNT(*) AS new_clients FROM `p.sidra_packaging.customers` GROUP BY customer_category",
                [
                    {"customer_category": "Small Local", "new_clients": 75},
                    {"customer_category": "Medium", "new_clients": 46},
                    {"customer_category": "Large Commercial", "new_clients": 29},
                ],
            ),
            (
                "How do you usually train store staff? Through workshops, shadowing or online courses?",
                "SELECT region, COUNT(*) AS staff_count FROM `p.nova_retail.stores` GROUP BY region",
                [{"region": "North", "staff_count": 20}],
            ),
            (
                "How do loan officers usually find borrowers? Through referrals, local agents or advertising?",
                "SELECT branch_id, COUNT(*) AS borrowers FROM `p.sidra_bank.loans` GROUP BY branch_id",
                [{"branch_id": "BR-001", "borrowers": 120}],
            ),
        ]
        for question, sql, rows in cases:
            with self.subTest(question=question):
                res = run_ad_hoc_checks(question, _completed_p4(sql, rows))
                sem = [c for c in res.checks if c.check_id == "ADHOC-SEMANTIC"]
                self.assertEqual(len(sem), 1)
                self.assertEqual(sem[0].status, "WARN")
                self.assertIn("UNSUPPORTED_BY_DATA", sem[0].summary)

    def test_05_p3_p4_and_summary_prompts_include_anti_proxy_rules(self) -> None:
        p3_src = (PROJECT_ROOT / "engines" / "p3_engine.py").read_text(encoding="utf-8")
        p4_src = (PROJECT_ROOT / "engines" / "p4_engine.py").read_text(encoding="utf-8")
        gem_src = (PROJECT_ROOT / "connections" / "gemini_client.py").read_text(encoding="utf-8")
        self.assertIn("STRICT ANTI-PROXY-SUBSTITUTION RULE", p3_src)
        self.assertIn("UNSUPPORTED_BY_DATA", p3_src)
        self.assertIn("STRICT ANTI-PROXY-SUBSTITUTION RULE", p4_src)
        self.assertIn("DATA_UNAVAILABLE", p4_src)
        self.assertIn("UNSUPPORTED_BY_DATA", p4_src)
        self.assertGreaterEqual(gem_src.count("SEMANTIC ALIGNMENT RULE"), 2)

    def test_06_no_enterprise_specific_terms_added_to_intent_routing(self) -> None:
        cc_src = (PROJECT_ROOT / "context" / "conversation_controller.py").read_text(encoding="utf-8")
        for forbidden in ("nova_retail", "sidra_bank", "sidra_packaging", "corrugated", "cooperative"):
            self.assertNotIn(forbidden, cc_src.lower())

    # --- Positive tests (SM-1, SM-2, SM-3 + breakdowns) ---

    def test_07_positive_quantitative_questions_remain_analytical(self) -> None:
        questions = [
            "How many total orders are in the dataset?",
            "How many distinct customers are there?",
            "How many total customer orders have been placed?",
            "Show total sales by category for 2025.",
            "Which region contributed the most to total revenue?",
            "How many customers are in each customer category?",
        ]
        for q in questions:
            with self.subTest(question=q):
                d = assess_user_message(q)
                self.assertEqual(d.intent, "analytical")

    def test_08_positive_queries_do_not_trigger_semantic_warn(self) -> None:
        cases = [
            (
                "How many total orders are in the dataset?",
                "SELECT COUNT(*) AS total_orders FROM `p.nova_retail.orders`",
                [{"total_orders": 35000}],
            ),
            (
                "How many distinct customers are there?",
                "SELECT COUNT(DISTINCT customer_id) AS total_customers FROM `p.sidra_bank.customers`",
                [{"total_customers": 2800}],
            ),
            (
                "How many total customer orders have been placed?",
                "SELECT COUNT(*) AS total_orders FROM `p.sidra_packaging.customer_orders`",
                [{"total_orders": 1200}],
            ),
            (
                "Show total sales by category",
                "SELECT category, SUM(amount) AS total_sales FROM `p.nova_retail.orders` GROUP BY category",
                [{"category": "Electronics", "total_sales": 50000}],
            ),
        ]
        for question, sql, rows in cases:
            with self.subTest(question=question):
                res = run_ad_hoc_checks(question, _completed_p4(sql, rows))
                sem = [c for c in res.checks if c.check_id == "ADHOC-SEMANTIC"]
                self.assertEqual(len(sem), 1)
                self.assertNotEqual(sem[0].status, "WARN")

    def test_09_unsupported_data_failure_view_is_info_no_retry(self) -> None:
        for err in (
            "UNSUPPORTED_BY_DATA: Client acquisition channels are not tracked.",
            "DATA_UNAVAILABLE: Training methods are missing from the schema.",
        ):
            with self.subTest(err=err):
                fv = classify_failure_for_business(err, live_mode=True)
                self.assertEqual(fv.tone, "info")
                self.assertFalse(fv.can_retry)
                self.assertIn("not available", fv.message.lower())

        # Existing failure classifications remain unchanged
        busy = classify_failure_for_business("503 service unavailable", live_mode=True)
        self.assertEqual(busy.tone, "warning")
        self.assertTrue(busy.can_retry)
        rl = classify_failure_for_business("429 rate limit exceeded", live_mode=True)
        self.assertEqual(rl.tone, "warning")
        self.assertTrue(rl.can_retry)


if __name__ == "__main__":
    unittest.main()
