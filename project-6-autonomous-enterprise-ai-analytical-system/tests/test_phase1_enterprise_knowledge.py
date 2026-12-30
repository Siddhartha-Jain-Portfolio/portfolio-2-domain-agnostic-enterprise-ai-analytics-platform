"""Offline verification tests for Phase 1 Core Enterprise Knowledge Compatibility."""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
ENTERPRISE_DIR = PROJECT_ROOT.parent / "02 Enterprise Documents (Nova Retail)"
STRUCTURED_DIR = ENTERPRISE_DIR / "structured"

if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from context.business_rule_retriever import load_structured_rules_from_json, retrieve_business_rules
from projects.domain_context import load_domain_context
from validation.rule_alignment import StructuredRule, check_sql_rule_alignment


class TestPhase1EnterpriseKnowledge(unittest.TestCase):
    def test_three_structured_json_files_exist_and_are_valid(self) -> None:
        for fname in (
            "nova_retail_enterprise_conventions.json",
            "nova_retail_business_rules_structured.json",
            "nova_retail_schema_semantics.json",
        ):
            p = STRUCTURED_DIR / fname
            self.assertTrue(p.is_file(), f"Missing {p}")
            data = json.loads(p.read_text(encoding="utf-8"))
            self.assertIsInstance(data, dict)
            self.assertEqual(data.get("enterprise_id"), "nova_retail")
            self.assertEqual(data.get("schema_version"), "1.0")

    def test_conventions_required_fields_and_no_duplicates(self) -> None:
        data = json.loads((STRUCTURED_DIR / "nova_retail_enterprise_conventions.json").read_text(encoding="utf-8"))
        convs = data.get("conventions", [])
        self.assertGreaterEqual(len(convs), 7)
        seen: set[str] = set()
        for c in convs:
            for k in ("convention_id", "name", "description", "source_doc", "section_title", "owner_approval_status"):
                self.assertIn(k, c)
            self.assertIn("value", c)
            cid = c["convention_id"]
            self.assertNotIn(cid, seen, f"Duplicate convention_id: {cid}")
            seen.add(cid)

    def test_structured_rules_load_and_preserve_unresolved_items(self) -> None:
        raw_rules = load_structured_rules_from_json(STRUCTURED_DIR / "nova_retail_business_rules_structured.json")
        self.assertGreaterEqual(len(raw_rules), 15)
        seen_ids: set[str] = set()
        by_id: dict[str, dict] = {}
        for r in raw_rules:
            sr = StructuredRule.from_dict(r)
            self.assertTrue(sr.rule_id)
            self.assertNotIn(sr.rule_id, seen_ids, f"Duplicate rule_id: {sr.rule_id}")
            seen_ids.add(sr.rule_id)
            by_id[sr.rule_id] = r
        # Unresolved matters must remain non-checkable / pending owner approval
        for uid in ("BR-COMM-03", "BR-SALES-06", "BR-CUST-01"):
            self.assertIn(uid, by_id)
            self.assertFalse(by_id[uid]["checkable"])
            self.assertEqual(by_id[uid]["owner_approval_status"], "PENDING_OWNER_APPROVAL")

    def test_schema_semantics_distinguishes_declared_vs_enforced(self) -> None:
        data = json.loads((STRUCTURED_DIR / "nova_retail_schema_semantics.json").read_text(encoding="utf-8"))
        tables = data.get("tables", {})
        self.assertEqual(len(tables), 10)
        self.assertTrue(tables["inventory"]["is_snapshot"])
        for tname, meta in tables.items():
            pk = meta.get("primary_key")
            if pk is not None:
                self.assertFalse(pk["enforced_by_db"], f"{tname} PK should not be marked enforced_by_db")
        rels = data.get("relationships", [])
        self.assertEqual(len(rels), 12)
        for rel in rels:
            self.assertTrue(rel["declared_in_db"])
            self.assertFalse(rel["enforced_by_db"])

    def test_domain_context_excludes_structured_subfolder_from_markdown_pool(self) -> None:
        bundle = load_domain_context(ENTERPRISE_DIR, domain_name="Nova Retail")
        self.assertNotIn("nova_retail_enterprise_conventions.json", bundle.documents)
        self.assertNotIn("nova_retail_business_rules_structured.json", bundle.documents)
        self.assertNotIn("nova_retail_schema_semantics.json", bundle.documents)
        pkg = retrieve_business_rules("What is our reporting currency and timezone?", bundle, max_chars=4000)
        self.assertTrue(pkg.selected_chunks)
        self.assertIn("INR", pkg.conventions_text)
        self.assertIn("Asia/Kolkata", pkg.conventions_text)

    def test_rule_alignment_states_and_safeguard_c(self) -> None:
        raw_rules = load_structured_rules_from_json(STRUCTURED_DIR / "nova_retail_business_rules_structured.json")
        rules = [StructuredRule.from_dict(r) for r in raw_rules]

        # 1. Genuine RULE_ALIGNED (KPI-FIN-01 with complete retrieval)
        aligned_sql = (
            "SELECT (SUM(oi.line_net_total) - SUM(oi.quantity * p.unit_cost)) / SUM(oi.line_net_total) * 100 "
            "FROM orders o JOIN order_items oi ON o.order_id = oi.order_id "
            "JOIN products p ON oi.product_id = p.product_id "
            "WHERE o.order_status = 'FULFILLED' AND DATE(o.order_timestamp, 'Asia/Kolkata') >= '2025-01-01'"
        )
        rep_ok = check_sql_rule_alignment(
            "Calculate KPI-FIN-01",
            aligned_sql,
            rules,
            retrieval_complete=True,
            omitted_mandatory_refs=[],
        )
        self.assertEqual(rep_ok.overall_state, "RULE_ALIGNED")

        # 2. Genuine RULE_MISMATCH (missing required tokens / timezone)
        rep_bad = check_sql_rule_alignment(
            "Calculate KPI-FIN-01 gross profit margin",
            "SELECT SUM(o.gross_amount) FROM orders o",
            rules,
            retrieval_complete=True,
            omitted_mandatory_refs=[],
        )
        self.assertEqual(rep_bad.overall_state, "RULE_MISMATCH")

        # 3. Uncheckable / unresolved rule -> RULE_UNVERIFIED
        rep_unresolved = check_sql_rule_alignment(
            "Calculate BR-COMM-03 tax_amount",
            "SELECT SUM(tax_amount) FROM orders",
            rules,
            retrieval_complete=True,
            omitted_mandatory_refs=[],
        )
        self.assertEqual(rep_unresolved.overall_state, "RULE_UNVERIFIED")

        # 4. Incomplete retrieval -> RULE_UNVERIFIED (Safeguard C)
        rep_incomplete = check_sql_rule_alignment(
            "Calculate KPI-FIN-01 gross profit margin",
            aligned_sql,
            rules,
            retrieval_complete=False,
            omitted_mandatory_refs=[],
        )
        self.assertEqual(rep_incomplete.overall_state, "RULE_UNVERIFIED")

        # 5. Omitted mandatory rules -> RULE_UNVERIFIED (Safeguard C)
        rep_omitted = check_sql_rule_alignment(
            "Calculate KPI-FIN-01 gross profit margin",
            aligned_sql,
            rules,
            retrieval_complete=False,
            omitted_mandatory_refs=["BR-SALES-04"],
        )
        self.assertEqual(rep_omitted.overall_state, "RULE_UNVERIFIED")


if __name__ == "__main__":
    unittest.main()
