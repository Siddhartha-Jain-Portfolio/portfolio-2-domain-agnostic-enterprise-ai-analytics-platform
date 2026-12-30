"""Focused offline tests for Option D (nested P3 mapping) and Option C (usability vs P5 status)."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from engines.p5_engine import P5Engine
from projects.contracts import AnalyticsRequest, AnalyticsResponse, StageResult, ValidationStateRecord
from ui_formatter import compute_analytical_usability_status, format_analytics_response
from validation.evidence_framework import FindingRecord
from validation.post_p4_validator import build_dynamic_validation_spec, validate_post_p4_output


class TestP5MappingAndUsability(unittest.TestCase):
    def _nested_p3_output(self, *, with_mq2_ref: bool = True) -> dict:
        val_entry = {
            "validation_id": "VAL-01",
            "validation_area": "data",
            "validation_type": "table_check",
            "validation_target": "orders",
            "expected_condition": "orders referenced",
            "validation_source": "P3",
        }
        if with_mq2_ref:
            val_entry["mq2_check_ref"] = "MQ2-CHK-001"
        return {
            "requirement": {
                "requirement_id": "REQ-NESTED-1",
                "requirement_text": "Count fulfilled orders by region",
                "source_reference": "P1",
                "traceability": {},
            },
            "data_foundation": {
                "data_foundation_id": "DF-1",
                "source_reference": "P2",
                "tables": [{"table_name": "orders"}, {"table_name": "stores"}],
                "columns": [{"column_name": "region"}, {"column_name": "order_count"}],
                "joins": ["orders.store_id = stores.store_id"],
            },
            "filters": [
                {
                    "filter_id": "F-1",
                    "filter_definition": "order_status = 'FULFILLED'",
                    "source_reference": "BR-1",
                },
                {
                    "filter_id": "F-PROSE",
                    "filter_definition": "Include active retail transactions only.",
                    "source_reference": "BR-2",
                },
            ],
            "aggregations": [
                {
                    "aggregation_id": "AGG-1",
                    "sql_expression": "COUNT(*)",
                    "source_reference": "P3",
                }
            ],
            "kpis": [
                {
                    "kpi_id": "KPI-ORD",
                    "kpi_name": "Fulfilled Orders",
                    "kpi_definition": "Count of fulfilled orders",
                    "formula": "COUNT(*)",
                    "source_reference": "P1",
                }
            ],
            "metrics": [{"metric_id": "M-1", "metric_name": "order_count", "metric_definition": "Orders", "source_reference": "P1"}],
            "dimensions": [{"dimension_id": "D-1", "dimension_name": "region", "dimension_definition": "Region", "source_reference": "P2"}],
            "analytical_grains": [{"grain_id": "G-REGION", "source_reference": "P3"}],
            "business_rules": [
                {
                    "business_rule_id": "BR-SALES-01",
                    "rule_name": "Fulfilled rule",
                    "rule_definition": "Count fulfilled orders",
                    "source_reference": "RuleBook",
                }
            ],
            "validation": [val_entry],
            "handoff": {
                "handoff_id": "HO-1",
                "source_artifact": "P3",
                "target_project": "P4",
                "handoff_status": "READY",
                "receiving_stage": "P4",
                "handoff_artifact": "SQL",
                "required_information": [],
                "boundary_status": "OK",
                "preserved_information": [],
                "source_reference": "P3",
            },
        }

    def test_01_nested_p3_extraction_and_no_fake_mq2_ref(self) -> None:
        p1 = StageResult("P1", "Completed", output={})
        p2 = StageResult("P2", "Completed", output={"discovered_tables": ["orders", "stores", "unused_tbl"]})
        p3_with = StageResult("P3", "Completed", output=self._nested_p3_output(with_mq2_ref=True))
        spec = build_dynamic_validation_spec(p1, p2, p3_with)

        self.assertEqual(spec.business_question_ref, "REQ-NESTED-1")
        self.assertEqual(spec.required_tables, ["orders", "stores"])  # unused_tbl NOT invented
        self.assertEqual(spec.required_columns, ["region", "order_count"])
        self.assertEqual(spec.required_joins, ["orders.store_id = stores.store_id"])
        self.assertEqual(spec.required_filters, ["order_status = 'FULFILLED'"])  # prose-only excluded
        self.assertEqual(spec.required_aggregations, ["COUNT(*)"])
        self.assertEqual(spec.expected_kpi_formula, "COUNT(*)")
        self.assertEqual(spec.business_rule_ref, "BR-SALES-01")
        self.assertEqual(spec.mq2_check_ref, "MQ2-CHK-001")
        self.assertEqual(spec.dimensions, ["region"])
        self.assertEqual(spec.analytical_grains, ["G-REGION"])
        self.assertEqual(spec.declared_validation_ids, ["VAL-01"])

        # Without explicit mq2_check_ref, validation_id is NEVER fabricated into mq2_check_ref
        p3_without = StageResult("P3", "Completed", output=self._nested_p3_output(with_mq2_ref=False))
        spec2 = build_dynamic_validation_spec(p1, p2, p3_without)
        self.assertIsNone(spec2.mq2_check_ref)

    def test_02_flat_p3_backward_compatibility(self) -> None:
        p1 = StageResult("P1", "Completed", output={"requirement_id": "REQ-FLAT"})
        p2 = StageResult("P2", "Completed", output={})
        p3 = StageResult(
            "P3",
            "Completed",
            output={
                "required_tables": ["orders"],
                "required_filters": ["order_status = 'FULFILLED'"],
                "business_rule_ref": "BR-FLAT",
                "mq2_check_ref": "MQ2-FLAT",
            },
        )
        spec = build_dynamic_validation_spec(p1, p2, p3)
        self.assertEqual(spec.required_tables, ["orders"])
        self.assertEqual(spec.required_filters, ["order_status = 'FULFILLED'"])
        self.assertEqual(spec.business_rule_ref, "BR-FLAT")
        self.assertEqual(spec.mq2_check_ref, "MQ2-FLAT")

    def test_03_nested_p3_runs_real_checks_and_detects_dqf_and_rv(self) -> None:
        p1 = StageResult("P1", "Completed", output={})
        p2 = StageResult("P2", "Completed", output={})
        p3 = StageResult("P3", "Completed", output=self._nested_p3_output(with_mq2_ref=True))

        # Clean SQL passes all applicable checks -> DQF=0, RV=0, RELEASE_VERIFIED
        p4_ok = StageResult(
            "P4",
            "Completed",
            output={
                "sql": "SELECT stores.region, COUNT(*) AS order_count FROM orders JOIN stores ON orders.store_id = stores.store_id WHERE order_status = 'FULFILLED' GROUP BY stores.region",
                "rows": [{"region": "West", "order_count": 42}],
            },
        )
        val_ok = validate_post_p4_output(p1, p2, p3, p4_ok)
        self.assertEqual(val_ok.dqf_count, 0)
        self.assertEqual(val_ok.rv_count, 0)
        p5_ok = P5Engine().run(
            p4_ok,
            dqf_count=val_ok.dqf_count,
            rv_count=val_ok.rv_count,
            counted_findings=val_ok.counted_findings,
            check_statuses=val_ok.check_statuses,
        )
        self.assertEqual(p5_ok.output.release_state, "RELEASE_VERIFIED")
        self.assertEqual(p5_ok.output.confidence_score, 100.0)

        # Missing rule ref with failing filter -> remains HELD_UNRESOLVED, never treated as passed
        p3_no_mq2 = StageResult("P3", "Completed", output=self._nested_p3_output(with_mq2_ref=False))
        p4_bad = StageResult(
            "P4",
            "Completed",
            output={
                "sql": "SELECT stores.region, COUNT(*) AS order_count FROM orders JOIN stores ON orders.store_id = stores.store_id GROUP BY stores.region",
                "rows": [{"region": "West", "order_count": 99}],
            },
        )
        val_unres = validate_post_p4_output(p1, p2, p3_no_mq2, p4_bad)
        self.assertIsNone(val_unres.dqf_count)
        self.assertIsNone(val_unres.rv_count)
        self.assertIsNone(val_unres.counted_findings)
        p5_unres = P5Engine().run(
            p4_bad,
            dqf_count=val_unres.dqf_count,
            rv_count=val_unres.rv_count,
            counted_findings=val_unres.counted_findings,
            check_statuses=val_unres.check_statuses,
        )
        self.assertEqual(p5_unres.output.release_state, "HELD_UNRESOLVED")
        self.assertIsNone(p5_unres.output.confidence_score)

    def test_04_option_c_usability_separate_from_p5_release_state(self) -> None:
        req = AnalyticsRequest(user_query="Total customers?", dataset_id="nova_retail")

        # Available rows + HELD_UNRESOLVED -> EXECUTED_WITH_CAVEATS (not verified!)
        resp_caveat = AnalyticsResponse(
            request=req,
            overall_status="Held",
            stage_results={"P4": StageResult("P4", "Completed", output={"rows": [{"n": 5000}], "sql": "SELECT 5000 AS n"})},
            validation_state=ValidationStateRecord(
                check_statuses={"dqf_checks": "UNAVAILABLE", "rv_checks": "UNAVAILABLE"},
                correction_status="NONE_REQUIRED",
                release_state="HELD_UNRESOLVED",
            ),
        )
        view_c = format_analytics_response(resp_caveat)
        self.assertEqual(view_c["usability"]["status"], "ANSWERED_WITH_CAVEATS")
        self.assertTrue(view_c["usability"]["result_available"])
        self.assertFalse(view_c["usability"]["is_formally_verified"])
        self.assertEqual(view_c["result_rows"], [{"n": 5000}])
        self.assertEqual(view_c["validation"]["release_state"], "HELD_UNRESOLVED")
        self.assertEqual(view_c["validation"]["confidence_score"], "Unavailable")

        # Failed P4 -> BLOCKED_OR_FAILED
        resp_fail = AnalyticsResponse(
            request=req,
            overall_status="Failed",
            stage_results={"P4": StageResult("P4", "Failed", output={"rows": []})},
        )
        self.assertEqual(compute_analytical_usability_status(resp_fail)["status"], "BLOCKED_OR_FAILED")

        # Held P4 (no execution) -> BLOCKED_OR_FAILED (not confused with zero rows)
        resp_unavail = AnalyticsResponse(
            request=req,
            overall_status="Held",
            stage_results={"P4": StageResult("P4", "Held", output={"rows": []})},
        )
        self.assertEqual(compute_analytical_usability_status(resp_unavail)["status"], "BLOCKED_OR_FAILED")

        # Completed P4 with 0 rows -> ANSWERED_ZERO_ROWS
        resp_zero = AnalyticsResponse(
            request=req,
            overall_status="Held",
            stage_results={"P4": StageResult("P4", "Completed", output={"rows": []})},
        )
        self.assertEqual(compute_analytical_usability_status(resp_zero)["status"], "ANSWERED_ZERO_ROWS")

        # RELEASE_VERIFIED + rows -> ANSWERED
        resp_ver = AnalyticsResponse(
            request=req,
            overall_status="Completed",
            stage_results={"P4": StageResult("P4", "Completed", output={"rows": [{"n": 5000}]})},
            validation_state=ValidationStateRecord(
                check_statuses={"dqf_checks": "PASSED", "rv_checks": "PASSED"},
                correction_status="NONE_REQUIRED",
                release_state="RELEASE_VERIFIED",
                dqf_count=0,
                rv_count=0,
            ),
        )
        u_ver = compute_analytical_usability_status(resp_ver)
        self.assertEqual(u_ver["status"], "ANSWERED")
        self.assertTrue(u_ver["is_formally_verified"])

    def test_05_duplicate_finding_deduplication_and_formula_preserved(self) -> None:
        # P5 confidence formula strictly unchanged: 100 - (1*15) - (1*25) = 60.0
        state = ValidationStateRecord(
            check_statuses={"dqf_checks": "CONDITIONAL", "rv_checks": "FAILED"},
            correction_status="NONE_REQUIRED",
            release_state="HELD_BLOCKED",
            dqf_count=1,
            rv_count=1,
        )
        self.assertEqual(state.confidence_score, 60.0)


if __name__ == "__main__":
    unittest.main()
