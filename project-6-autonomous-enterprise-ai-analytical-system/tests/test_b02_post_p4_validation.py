"""Controlled offline end-to-end tests for B-02 Task 6 post-P4 validation and P5 integration.

All fixtures are synthetic test cases, NOT actual Nova Retail findings.
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from engines.p5_engine import P5Engine
from orchestration.orchestrator import run_enterprise_analytics
from projects.contracts import InterfaceStatus, StageResult, ValidationStateRecord
from validation.evidence_framework import FindingRecord
from validation.post_p4_validator import validate_post_p4_output


class _FakeP5Interface:
    def get_status(self) -> InterfaceStatus:
        return InterfaceStatus(
            project="P5",
            spec_version="v1.3",
            si_version="v1.0",
            schema_version="v1.0",
            upstream_executable_code_available=True,
            available_capabilities=["validation"],
            unavailable_capabilities=[],
        )

    def load_sources(self) -> dict:
        return {}

    def validate_state_record(self, record: ValidationStateRecord) -> list[str]:
        return record.validate()


class TestB02PostP4Validation(unittest.TestCase):
    def setUp(self) -> None:
        self.p5 = P5Engine(interface=_FakeP5Interface())  # type: ignore[arg-type]
        self.p1_ok = StageResult("P1", "Completed", output={"requirement_id": "R1"})
        self.p2_ok = StageResult("P2", "Completed", output={"discovered_tables": ["orders"]})

    def test_scenario_a_correct_output_verified(self) -> None:
        p3 = StageResult(
            "P3",
            "Completed",
            output={
                "kpi_ref": "KPI-SYN-01",
                "required_tables": ["orders"],
                "required_columns": ["order_cnt"],
                "required_filters": ["order_status = 'FULFILLED'"],
                "business_rule_ref": "BR-SYN-01",
                "mq2_check_ref": "SYN-CHK-01",
            },
        )
        p4 = StageResult(
            "P4",
            "Completed",
            output={
                "sql": "SELECT COUNT(*) AS order_cnt FROM orders WHERE order_status = 'FULFILLED'",
                "rows": [{"order_cnt": 100}],
            },
        )
        val = validate_post_p4_output(self.p1_ok, self.p2_ok, p3, p4)
        res = self.p5.run(
            p4,
            dqf_count=val.dqf_count,
            rv_count=val.rv_count,
            counted_findings=val.counted_findings,
            check_statuses=val.check_statuses,
        )
        self.assertEqual(res.execution_status, "Completed")
        self.assertEqual(res.output.release_state, "RELEASE_VERIFIED")
        self.assertEqual(res.output.confidence_score, 100.0)

    def test_scenario_b_missing_filter_produces_confirmed_rv(self) -> None:
        p3 = StageResult(
            "P3",
            "Completed",
            output={
                "kpi_ref": "KPI-SYN-01",
                "required_tables": ["orders"],
                "required_filters": ["order_status = 'FULFILLED'"],
                "business_rule_ref": "BR-SYN-01",
                "mq2_check_ref": "SYN-CHK-01",
            },
        )
        p4 = StageResult(
            "P4",
            "Completed",
            output={"sql": "SELECT COUNT(*) AS order_cnt FROM orders", "rows": [{"order_cnt": 120}]},
        )
        val = validate_post_p4_output(self.p1_ok, self.p2_ok, p3, p4)
        self.assertEqual(val.rv_count, 1)
        res = self.p5.run(
            p4,
            dqf_count=val.dqf_count,
            rv_count=val.rv_count,
            counted_findings=val.counted_findings,
            check_statuses=val.check_statuses,
        )
        self.assertEqual(res.output.release_state, "HELD_BLOCKED")
        self.assertEqual(res.output.confidence_score, 75.0)

    def test_scenario_c_insufficient_evidence_held_unresolved(self) -> None:
        p3 = StageResult("P3", "Completed", output={"kpi_ref": "KPI-SYN-01"})
        p4 = StageResult("P4", "Completed", output={"sql": "SELECT 1 AS x", "rows": [{"x": 1}]})
        val = validate_post_p4_output(self.p1_ok, self.p2_ok, p3, p4)
        self.assertIsNone(val.counted_findings)
        res = self.p5.run(p4, dqf_count=val.dqf_count, rv_count=val.rv_count, counted_findings=val.counted_findings)
        self.assertEqual(res.output.release_state, "HELD_UNRESOLVED")
        self.assertIsNone(res.output.confidence_score)

    def test_scenario_d_duplicate_finding_rejected(self) -> None:
        p4 = StageResult("P4", "Completed", output={"rows": []})
        dup = FindingRecord(
            issue_ref="DUP-001",
            category="DQF",
            source_file="syn.csv",
            source_version="v1.0",
            affected_output="out",
            evidence_refs=["job:1"],
            duplicate_review_ref="rev-1",
            classification_status="CONFIRMED_DQF",
            criterion_ref="MQ1-D2-004",
        )
        res = self.p5.run(p4, dqf_count=2, rv_count=0, counted_findings=[dup, dup])
        self.assertEqual(res.execution_status, "Failed")
        self.assertIn("CALCULATION_BLOCKED", res.error.message)

    def test_scenario_e_correction_and_revalidation_and_orchestrator_bridge(self) -> None:
        p3_out = {
            "kpi_ref": "KPI-SYN-01",
            "required_tables": ["orders"],
            "required_filters": ["order_status = 'FULFILLED'"],
            "business_rule_ref": "BR-SYN-01",
            "mq2_check_ref": "SYN-CHK-01",
        }
        p4_fixed = {
            "sql": "SELECT COUNT(*) AS order_cnt FROM orders WHERE order_status = 'FULFILLED'",
            "rows": [{"order_cnt": 100}],
        }

        class _StaticEngine:
            def __init__(self, res: StageResult) -> None:
                self._res = res

            def run(self, *args, **kwargs):
                return self._res

        registry = {
            "P1": _StaticEngine(self.p1_ok),
            "P2": _StaticEngine(self.p2_ok),
            "P3": _StaticEngine(StageResult("P3", "Completed", output=p3_out)),
            "P4": _StaticEngine(StageResult("P4", "Completed", output=p4_fixed)),
            "P5": self.p5,
        }

        def _validator(p1, p2, p3, p4):
            return validate_post_p4_output(
                p1,
                p2,
                p3,
                p4,
                correction_status="CORRECTION_SUCCEEDED",
                revalidation_completed=True,
            )

        resp = run_enterprise_analytics(
            "Count fulfilled orders",
            "syn_ds",
            engine_registry=registry,
            post_p4_validator=_validator,
        )
        self.assertEqual(resp.stage_results["P5"].output.release_state, "RELEASE_VERIFIED")
        self.assertEqual(resp.stage_results["P5"].output.confidence_score, 100.0)
        self.assertTrue(resp.stage_results["P5"].output.revalidation_completed)

    def test_scenario_f_p4_failure_blocks_p5(self) -> None:
        res = self.p5.run(StageResult("P4", "Failed"))
        self.assertEqual(res.execution_status, "Blocked")


if __name__ == "__main__":
    unittest.main()
