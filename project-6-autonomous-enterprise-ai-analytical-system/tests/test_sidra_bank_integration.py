"""Offline multi-enterprise integration tests for Nova Retail + Sidra Bank."""

from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORKSPACE_ROOT = ROOT.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from context.business_rule_retriever import load_structured_rules_from_json, retrieve_business_rules
from context.enterprise_registry import (
    get_approved_dataset_ids,
    list_approved_enterprises,
    resolve_enterprise_profile,
)
from context.knowledge_responder import answer_enterprise_knowledge_question
from context.structured_knowledge import load_schema_semantics, load_structured_conventions
from projects.domain_context import load_domain_context


class TestSidraBankIntegration(unittest.TestCase):
    def test_01_approved_dataset_ids_include_both(self) -> None:
        ids = get_approved_dataset_ids("nova_retail,sidra_bank")
        self.assertEqual(ids, ["nova_retail", "sidra_bank"])
        profiles = list_approved_enterprises(workspace_root=WORKSPACE_ROOT, raw_env="nova_retail,sidra_bank")
        self.assertEqual(len(profiles), 2)
        self.assertEqual(profiles[0].dataset_id, "nova_retail")
        self.assertEqual(profiles[1].dataset_id, "sidra_bank")
        self.assertIsNotNone(profiles[0].domain_folder)
        self.assertIsNotNone(profiles[1].domain_folder)
        self.assertNotEqual(profiles[0].domain_folder, profiles[1].domain_folder)

    def test_02_resolve_profiles_and_isolation(self) -> None:
        nr = resolve_enterprise_profile("nova_retail", workspace_root=WORKSPACE_ROOT)
        sb = resolve_enterprise_profile("sidra_bank", workspace_root=WORKSPACE_ROOT)
        self.assertEqual(nr.display_name, "Nova Retail")
        self.assertEqual(sb.display_name, "Sidra Bank")
        self.assertTrue(nr.domain_folder and nr.domain_folder.name in {"02 Enterprise Documents (Nova Retail)", "nova_retail"})
        self.assertTrue(sb.domain_folder and sb.domain_folder.name in {"02 Enterprise Documents (Sidra Bank)", "sidra_bank"})

    def test_03_structured_json_loaded_for_both_enterprises(self) -> None:
        nr = resolve_enterprise_profile("nova_retail", workspace_root=WORKSPACE_ROOT)
        sb = resolve_enterprise_profile("sidra_bank", workspace_root=WORKSPACE_ROOT)
        self.assertIsNotNone(load_structured_conventions(nr.domain_folder))
        self.assertIsNotNone(load_schema_semantics(nr.domain_folder))
        self.assertIsNotNone(load_structured_conventions(sb.domain_folder))
        self.assertIsNotNone(load_schema_semantics(sb.domain_folder))

        nr_rules = load_structured_rules_from_json(
            nr.domain_folder / "structured" / "nova_retail_business_rules_structured.json"
        )
        sb_rules = load_structured_rules_from_json(
            sb.domain_folder / "structured" / "sidra_bank_business_rules_structured.json"
        )
        self.assertGreater(len(nr_rules), 0)
        self.assertGreater(len(sb_rules), 0)

    def test_04_sidra_bank_rule_retrieval_and_no_nova_bleed(self) -> None:
        sb = resolve_enterprise_profile("sidra_bank", workspace_root=WORKSPACE_ROOT)
        dom = load_domain_context(sb.domain_folder, domain_name=sb.display_name)
        pkg = retrieve_business_rules(
            "What is the Gross NPA Ratio and Total Interest Expense?",
            dom,
            max_chars=4000,
        )
        self.assertGreater(len(pkg.selected_chunks), 0)
        joined = " ".join(c.text for c in pkg.selected_chunks).lower()
        self.assertNotIn("nova retail", joined)

    def test_05_knowledge_responder_offline_sidra_bank(self) -> None:
        sb = resolve_enterprise_profile("sidra_bank", workspace_root=WORKSPACE_ROOT)
        resp = answer_enterprise_knowledge_question(
            "What benchmark KPIs and ground truth reports are available for Sidra Bank?",
            sb.domain_folder,
            domain_name=sb.display_name,
            llm_client=None,
        )
        self.assertTrue(resp.answer_markdown)
        self.assertGreater(len(resp.sources), 0)
        self.assertNotIn("Nova Retail", resp.answer_markdown)

    def test_06_env_file_contains_approved_dataset_ids(self) -> None:
        env_path = ROOT / ".env"
        if not env_path.is_file():
            self.skipTest(".env not present")
        lines = env_path.read_text(encoding="utf-8").splitlines()
        matching = [ln for ln in lines if ln.startswith("APPROVED_DATASET_IDS=")]
        self.assertEqual(len(matching), 1)
        ids = [p.strip() for p in matching[0].split("=", 1)[1].split(",") if p.strip()]
        self.assertIn("nova_retail", ids)
        self.assertIn("sidra_bank", ids)

    def test_07_br_sav_01_scoped_to_savings_interest(self) -> None:
        from validation.rule_alignment import StructuredRule, check_sql_rule_alignment

        sb = resolve_enterprise_profile("sidra_bank", workspace_root=WORKSPACE_ROOT)
        raw_rules = load_structured_rules_from_json(
            sb.domain_folder / "structured" / "sidra_bank_business_rules_structured.json"
        )
        rules = [StructuredRule.from_dict(r) for r in raw_rules]

        # Ownership question must NOT trigger BR-SAV-01 or RULE_MISMATCH
        r_own = check_sql_rule_alignment(
            "How many customers have both savings and loan account?",
            "SELECT COUNT(DISTINCT customer_id) FROM savings_accounts JOIN loans USING (customer_id)",
            rules,
        )
        triggered_ids = {f.rule_id for f in r_own.findings}
        self.assertNotIn("BR-SAV-01", triggered_ids)
        self.assertNotEqual(r_own.overall_state, "RULE_MISMATCH")
        # BR-CUST-01 remains unverified (non-checkable), not a mismatch
        self.assertIn("BR-CUST-01", triggered_ids)

        # True savings-interest question WITHOUT token MUST still produce RULE_MISMATCH
        r_miss = check_sql_rule_alignment(
            "What is the total savings interest expense credited to customers?",
            "SELECT SUM(amount) FROM account_transactions",
            rules,
        )
        self.assertEqual(r_miss.overall_state, "RULE_MISMATCH")
        self.assertTrue(any(f.rule_id == "BR-SAV-01" and f.status == "RULE_MISMATCH" for f in r_miss.findings))

        # True savings-interest question WITH token MUST pass BR-SAV-01
        r_ok = check_sql_rule_alignment(
            "What is the total savings interest expense credited?",
            "SELECT SUM(amount) FROM account_transactions WHERE transaction_type = 'SAVINGS_INTEREST_CREDIT'",
            rules,
        )
        self.assertEqual(r_ok.overall_state, "RULE_ALIGNED")
        self.assertTrue(any(f.rule_id == "BR-SAV-01" and f.status == "RULE_ALIGNED" for f in r_ok.findings))


if __name__ == "__main__":
    unittest.main()
