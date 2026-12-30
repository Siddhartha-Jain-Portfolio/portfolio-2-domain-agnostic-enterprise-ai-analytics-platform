"""Stage B offline integration tests for Business Rule Retrieval & Alignment."""

from __future__ import annotations

import json
import py_compile
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from connections.gemini_client import GeminiClient, assemble_domain_context_prompt
from context.business_rule_retriever import retrieve_business_rules
from engines.p1_engine import P1Engine
from engines.p3_engine import P3Engine
from projects.contracts import AnalyticsRequest, AnalyticsResponse, InterfaceStatus, StageResult, ValidationStateRecord
from projects.domain_context import DomainContextBundle
from ui_formatter import format_analytics_response
from validation.ad_hoc_validator import run_ad_hoc_checks
from validation.rule_alignment import StructuredRule, check_sql_rule_alignment


class _CaptureLLM:
    def __init__(self, resp: dict) -> None:
        self.resp = resp
        self.last_user = ""

    def generate_json(self, sys_p: str, usr_p: str) -> dict:
        self.last_user = usr_p
        return self.resp


class _PassInterface:
    def __init__(self, stage: str) -> None:
        self.stage = stage

    def get_status(self) -> InterfaceStatus:
        return InterfaceStatus(self.stage, "v1.0", "v1.0", "v1.0", True, [], [])

    def load_sources(self) -> dict:
        return {}

    def validate_instance(self, obj: dict) -> list[str]:
        return []


class TestStageBRuleIntegration(unittest.TestCase):
    def _bundle(self) -> DomainContextBundle:
        return DomainContextBundle(
            domain_name="Apex Retail",
            folder_path=ROOT,
            documents={
                "01_Noise.md": "## Misc\n" + ("filler " * 800),
                "02_KPI.md": (
                    "## Reporting Conventions\nReporting currency is EUR. Business timezone is Europe/Paris.\n"
                    "## KPI-REV-01 Net Revenue\nMandatory: use line_net_value with status = 'SETTLED'."
                ),
            },
        )

    def test_01_and_02_retrieved_context_reaches_p1_and_p3(self) -> None:
        bundle = self._bundle()
        llm1 = _CaptureLLM({"requirement_id": "R1", "business_question": "Net revenue?"})
        p1 = P1Engine(llm_client=llm1, interface=_PassInterface("P1"))  # type: ignore[arg-type]
        r1 = p1.run("What was net revenue?", domain_bundle=bundle)
        self.assertEqual(r1.execution_status, "Completed")
        self.assertIn("EUR", llm1.last_user)
        self.assertIn("KPI-REV-01", llm1.last_user)

        llm3 = _CaptureLLM({"objectives": []})
        p3 = P3Engine(llm_client=llm3, interface=_PassInterface("P3"))  # type: ignore[arg-type]
        r2 = StageResult("P2", "Completed", output={"dataset_id": "apex"})
        r3 = p3.run(r1, r2, domain_bundle=bundle)
        self.assertEqual(r3.execution_status, "Completed")
        self.assertIn("BUSINESS_RULES_AND_CONVENTIONS:", llm3.last_user)
        self.assertIn("Europe/Paris", llm3.last_user)

    def test_03_assemble_domain_context_prompt_uses_retriever_with_query(self) -> None:
        text = assemble_domain_context_prompt(self._bundle(), max_chars=2500, query="net revenue")
        self.assertIn("KPI-REV-01", text)
        self.assertIn("EUR", text)

    def test_04_to_07_rule_alignment_states_and_conflicts(self) -> None:
        rules = [
            StructuredRule(
                rule_id="KPI-REV-01",
                concept="net_revenue",
                source_doc="02_KPI.md",
                applies_when_keywords=["revenue"],
                required_sql_tokens=["line_net_value", "status = 'settled'"],
                expected_timezone="Europe/Paris",
            )
        ]
        good = "SELECT SUM(line_net_value) FROM t WHERE status = 'SETTLED' AND DATE(ts, 'Europe/Paris') >= '2025-01-01'"
        self.assertEqual(check_sql_rule_alignment("net revenue", good, rules).overall_state, "RULE_ALIGNED")
        bad = "SELECT SUM(gross_value) FROM t"
        self.assertEqual(check_sql_rule_alignment("net revenue", bad, rules).overall_state, "RULE_MISMATCH")
        self.assertEqual(
            check_sql_rule_alignment("net revenue", good, rules, retrieval_complete=False, omitted_mandatory_refs=["R9"]).overall_state,
            "RULE_UNVERIFIED",
        )
        # Conflicting rules stay unresolved
        conflict_rules = rules + [
            StructuredRule(
                rule_id="KPI-REV-02",
                concept="net_revenue",
                source_doc="03_Alt.md",
                applies_when_keywords=["revenue"],
                required_sql_tokens=["gross_value"],
            )
        ]
        self.assertEqual(check_sql_rule_alignment("net revenue", good, conflict_rules).overall_state, "RULE_UNVERIFIED")

    def test_08_to_10_layer3_outcome_mapping_and_gemini_cannot_override_mismatch(self) -> None:
        resp = AnalyticsResponse(
            request=AnalyticsRequest("net revenue?", "apex"),
            overall_status="Completed",
            stage_results={
                "P4": StageResult(
                    "P4",
                    "Completed",
                    output={"sql": "SELECT SUM(gross_value) FROM t", "rows": [{"rev": 100.0}], "bytes_billed": 1024},
                )
            },
            validation_state=ValidationStateRecord({"dqf_checks": "UNAVAILABLE", "rv_checks": "UNAVAILABLE"}, "NONE_REQUIRED", "HELD_UNRESOLVED"),
        )
        det = run_ad_hoc_checks("net revenue?", resp.stage_results["P4"])
        adv_aligned = {"summary_markdown": "Ok", "alignment_status": "ALIGNED", "concerns": [], "caveats": [], "observations": [], "recommended_follow_up_checks": []}

        # RULE_MISMATCH cannot be overridden by Gemini ALIGNED
        ra_mismatch = check_sql_rule_alignment(
            "net revenue?",
            "SELECT SUM(gross_value) FROM t",
            [StructuredRule("R1", "rev", "doc", applies_when_keywords=["revenue"], required_sql_tokens=["line_net_value"])],
        )
        v_mis = format_analytics_response(resp, ad_hoc_report=det, advisory_review=adv_aligned, rule_alignment=ra_mismatch, formal_p5_applicable=False)
        self.assertEqual(v_mis["usability"]["status"], "ANSWERED_WITH_CONCERNS")

        # RULE_UNVERIFIED -> ANSWERED_WITH_CAVEATS
        ra_unver = check_sql_rule_alignment(
            "net revenue?",
            "SELECT SUM(gross_value) FROM t",
            [StructuredRule("R1", "rev", "doc", applies_when_keywords=["revenue"], checkable=False)],
        )
        v_unv = format_analytics_response(resp, ad_hoc_report=det, advisory_review=adv_aligned, rule_alignment=ra_unver, formal_p5_applicable=False)
        self.assertEqual(v_unv["usability"]["status"], "ANSWERED_WITH_CAVEATS")

        # RULE_ALIGNED + clean Layer 1 + Gemini ALIGNED -> ANSWERED (still not formally P5 verified)
        ra_ok = check_sql_rule_alignment(
            "net revenue?",
            "SELECT SUM(gross_value) FROM t",
            [StructuredRule("R1", "rev", "doc", applies_when_keywords=["revenue"], required_sql_tokens=["gross_value"])],
        )
        v_ok = format_analytics_response(resp, ad_hoc_report=det, advisory_review=adv_aligned, rule_alignment=ra_ok, formal_p5_applicable=False)
        self.assertEqual(v_ok["usability"]["status"], "ANSWERED")
        self.assertFalse(v_ok["usability"]["is_formally_verified"])

    def test_11_gemini_receives_conventions_and_rule_alignment_in_single_call(self) -> None:
        client = GeminiClient()
        fake = MagicMock()
        fake.models.generate_content.return_value = SimpleNamespace(
            text=json.dumps({"summary_markdown": "EUR 100", "alignment_status": "CONCERNS_FOUND", "concerns": ["Mismatch"], "caveats": [], "observations": [], "recommended_follow_up_checks": []})
        )
        client._client = fake
        res = client.summarize_analytical_result(
            "revenue?",
            "SELECT 1",
            [{"rev": 100}],
            "NOT_APPLICABLE",
            conventions_text="Currency: EUR",
            rule_alignment={"overall_state": "RULE_MISMATCH"},
            return_structured=True,
        )
        sent = fake.models.generate_content.call_args.kwargs["contents"]
        self.assertIn("Currency: EUR", sent)
        self.assertIn("RULE_MISMATCH", sent)
        self.assertEqual(res["alignment_status"], "CONCERNS_FOUND")

    def test_12_app_py_wires_stage_b_and_compiles(self) -> None:
        py_compile.compile(str(ROOT / "app.py"), doraise=True)
        src = (ROOT / "app.py").read_text(encoding="utf-8")
        self.assertIn("retrieve_business_rules", src)
        self.assertIn("check_sql_rule_alignment", src)
        self.assertIn("conventions_text=", src)
        self.assertIn("rule_alignment=", src)


if __name__ == "__main__":
    unittest.main()
