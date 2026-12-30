"""Focused Stage A offline tests for domain-agnostic Business Rule Retrieval & Alignment."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from context.business_rule_retriever import retrieve_business_rules
from projects.domain_context import DomainContextBundle, load_domain_context
from validation.rule_alignment import StructuredRule, check_sql_rule_alignment


class TestBusinessRuleRetrievalAndAlignment(unittest.TestCase):
    def test_01_retrieves_relevant_sections_across_real_nova_retail_docs(self) -> None:
        docs_dir = ROOT.parent / "02 Enterprise Documents (Nova Retail)"
        bundle = load_domain_context(docs_dir, domain_name="Nova Retail")
        pkg = retrieve_business_rules(
            "What was the total sales revenue in the South region during H1 2025?",
            bundle,
            max_chars=5000,
        )
        self.assertIn("Asia/Kolkata", pkg.prompt_text)
        self.assertIn("INR", pkg.prompt_text)
        doc_names = {c.doc_name for c in pkg.selected_chunks}
        self.assertGreaterEqual(len(doc_names), 2)
        self.assertTrue(any("KPI" in d or "Dictionary" in d or "Rule" in d for d in doc_names))

    def test_02_mandatory_rule_retained_despite_low_keyword_score(self) -> None:
        bundle = DomainContextBundle(
            domain_name="TestCo",
            folder_path=ROOT,
            documents={
                "01_Noise.md": "\n\n".join(f"## Topic {i}\nsales revenue metric " + ("filler " * 60) for i in range(6)),
                "02_Policy.md": "## POL-001 Mandatory Status Gate\nMandatory rule: only completed transactions are allowed.",
            },
        )
        pkg = retrieve_business_rules("sales revenue", bundle, max_chars=2500)
        self.assertIn("POL-001", pkg.prompt_text)
        self.assertIn("POL-001", pkg.mandatory_refs)

    def test_03_reporting_conventions_preserved_within_limit(self) -> None:
        bundle = DomainContextBundle(
            domain_name="TestCo",
            folder_path=ROOT,
            documents={
                "01_Profile.md": "## Reporting Conventions\nReporting currency is EUR. Business timezone is Europe/Berlin.",
                "02_Guide.md": "## Long Guide\n" + ("details " * 800),
            },
        )
        pkg = retrieve_business_rules("quarterly revenue", bundle, max_chars=1500)
        self.assertIn("EUR", pkg.conventions_text)
        self.assertIn("Europe/Berlin", pkg.conventions_text)
        self.assertLessEqual(len(pkg.prompt_text), 1500)

    def test_04_retrieval_omissions_explicitly_reported(self) -> None:
        bundle = DomainContextBundle(
            domain_name="TestCo",
            folder_path=ROOT,
            documents={
                "01_Rules.md": (
                    "## RULE-01 Mandatory Sales Rule\nMandatory sales rule: " + ("x " * 300) + "\n"
                    "## RULE-02 Mandatory Filter Rule\nMandatory sales filter: " + ("y " * 300)
                ),
            },
        )
        pkg = retrieve_business_rules("sales rule filter", bundle, max_chars=400)
        self.assertFalse(pkg.retrieval_complete)
        self.assertGreater(pkg.omitted_chunk_count, 0)
        self.assertTrue(pkg.limitations)

    def test_05_source_and_section_references_preserved(self) -> None:
        bundle = DomainContextBundle(
            domain_name="TestCo",
            folder_path=ROOT,
            documents={
                "KPI_Spec.md": "## KPI-REV-01 Net Revenue\nCanonical net revenue excludes voided items.",
            },
        )
        pkg = retrieve_business_rules("net revenue", bundle, max_chars=2000)
        self.assertTrue(any(c.doc_name == "KPI_Spec.md" and c.rule_id == "KPI-REV-01" for c in pkg.selected_chunks))
        self.assertIn("KPI_Spec.md::KPI-REV-01 Net Revenue", pkg.selected_sections)

    def test_06_rule_aligned_when_all_mandatory_conditions_match(self) -> None:
        rules = [
            StructuredRule(
                rule_id="RULE-REV",
                concept="sales_revenue",
                source_doc="KPI_Spec.md",
                applies_when_keywords=["revenue"],
                required_sql_tokens=["line_net_total", "order_status = 'fulfilled'"],
                expected_timezone="Asia/Kolkata",
            )
        ]
        sql = (
            "SELECT SUM(oi.line_net_total) FROM orders o JOIN order_items oi ON o.order_id = oi.order_id "
            "WHERE o.order_status = 'FULFILLED' AND DATE(o.order_timestamp, 'Asia/Kolkata') >= '2025-01-01'"
        )
        rep = check_sql_rule_alignment("South revenue?", sql, rules, retrieval_complete=True)
        self.assertEqual(rep.overall_state, "RULE_ALIGNED")

    def test_07_missing_mandatory_sql_condition_produces_rule_mismatch(self) -> None:
        rules = [
            StructuredRule(
                rule_id="RULE-REV",
                concept="sales_revenue",
                source_doc="KPI_Spec.md",
                applies_when_keywords=["revenue"],
                required_sql_tokens=["line_net_total", "order_status = 'fulfilled'"],
                expected_timezone="Asia/Kolkata",
            )
        ]
        sql = "SELECT SUM(o.net_amount) FROM orders o WHERE DATE(o.order_timestamp, 'Asia/Kolkata') >= '2025-01-01'"
        rep = check_sql_rule_alignment("South revenue?", sql, rules)
        self.assertEqual(rep.overall_state, "RULE_MISMATCH")
        self.assertIn("line_net_total", rep.findings[0].missing_tokens)

    def test_08_prose_only_rule_produces_rule_unverified(self) -> None:
        rules = [
            StructuredRule(
                rule_id="RULE-PROSE",
                concept="sales_quality",
                source_doc="RuleBook.md",
                applies_when_keywords=["revenue"],
                checkable=False,
            )
        ]
        rep = check_sql_rule_alignment("revenue?", "SELECT 1", rules)
        self.assertEqual(rep.overall_state, "RULE_UNVERIFIED")

    def test_09_conflicting_rules_never_silently_resolved(self) -> None:
        rules = [
            StructuredRule(
                rule_id="R1",
                concept="sales_revenue",
                source_doc="DocA.md",
                applies_when_keywords=["revenue"],
                required_sql_tokens=["line_net_total"],
            ),
            StructuredRule(
                rule_id="R2",
                concept="sales_revenue",
                source_doc="DocB.md",
                applies_when_keywords=["revenue"],
                required_sql_tokens=["gross_amount"],
            ),
        ]
        rep = check_sql_rule_alignment("revenue?", "SELECT SUM(line_net_total) FROM t", rules)
        self.assertEqual(rep.overall_state, "RULE_UNVERIFIED")
        self.assertEqual(len(rep.conflicts), 1)

    def test_10_no_applicable_rule_produces_not_applicable(self) -> None:
        rules = [
            StructuredRule(
                rule_id="RULE-REV",
                concept="sales_revenue",
                source_doc="KPI_Spec.md",
                applies_when_keywords=["revenue"],
                required_sql_tokens=["line_net_total"],
            )
        ]
        rep = check_sql_rule_alignment("How many stores exist?", "SELECT COUNT(*) FROM stores", rules)
        self.assertEqual(rep.overall_state, "NOT_APPLICABLE")

    def test_11_incomplete_retrieval_blocks_rule_aligned(self) -> None:
        rules = [
            StructuredRule(
                rule_id="RULE-REV",
                concept="sales_revenue",
                source_doc="KPI_Spec.md",
                applies_when_keywords=["revenue"],
                required_sql_tokens=["net_fee"],
            )
        ]
        rep = check_sql_rule_alignment(
            "Total revenue?",
            "SELECT SUM(net_fee) FROM invoices",
            rules,
            retrieval_complete=False,
            omitted_mandatory_refs=["RULE-MAND-2"],
        )
        self.assertEqual(rep.overall_state, "RULE_UNVERIFIED")
        self.assertTrue(rep.limitations)

    def test_12_synthetic_second_enterprise_reusability(self) -> None:
        health_bundle = DomainContextBundle(
            domain_name="Apex Healthcare",
            folder_path=ROOT,
            documents={
                "Billing_Policy.md": (
                    "## Reporting Conventions\nReporting currency is USD. Business timezone is America/New_York.\n"
                    "## FIN-CLM-01 Paid Claim Revenue\nMandatory: include only claim_status = 'PAID' using paid_amount."
                )
            },
        )
        pkg = retrieve_business_rules("paid claim revenue by clinic", health_bundle, max_chars=2000)
        self.assertIn("USD", pkg.conventions_text)
        self.assertIn("FIN-CLM-01", pkg.prompt_text)

        rules = [
            StructuredRule(
                rule_id="FIN-CLM-01",
                concept="claim_revenue",
                source_doc="Billing_Policy.md",
                applies_when_keywords=["claim", "revenue"],
                required_sql_tokens=["paid_amount", "claim_status = 'paid'"],
                expected_timezone="America/New_York",
            )
        ]
        good_sql = (
            "SELECT clinic_id, SUM(paid_amount) FROM claims "
            "WHERE claim_status = 'PAID' AND DATE(service_ts, 'America/New_York') >= '2025-01-01' GROUP BY clinic_id"
        )
        rep = check_sql_rule_alignment("paid claim revenue", good_sql, rules)
        self.assertEqual(rep.overall_state, "RULE_ALIGNED")


if __name__ == "__main__":
    unittest.main()
