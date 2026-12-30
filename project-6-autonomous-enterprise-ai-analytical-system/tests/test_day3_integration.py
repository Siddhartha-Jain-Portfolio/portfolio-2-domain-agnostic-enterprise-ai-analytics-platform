"""Offline integration tests for MQ1 Day 3 contracts, adapters, and orchestrator."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

P6_ROOT = Path(__file__).resolve().parents[1]
WORKSPACE_ROOT = P6_ROOT.parent
if str(P6_ROOT) not in sys.path:
    sys.path.insert(0, str(P6_ROOT))

from orchestration import run_enterprise_analytics
from projects.adapters import STAGE_ORDER, run_stage_adapter
from projects.contracts import (
    AnalyticsRequest,
    AnalyticsResponse,
    ErrorRecord,
    StageResult,
    StepRecord,
    ValidationStateRecord,
)


class TestDay3Integration(unittest.TestCase):
    """Verify Day 3 contracts, P1-P5 adapters, and initial orchestrator offline."""

    def test_new_contract_definitions(self) -> None:
        req = AnalyticsRequest(user_query="Net margin by region", dataset_id="nova_retail")
        err = ErrorRecord(error_class="Input/structure", stage="P1", message="Missing field")
        stage_res = StageResult(stage="P1", execution_status="Failed", error=err)
        resp = AnalyticsResponse(
            request=req,
            overall_status="Failed",
            stage_results={"P1": stage_res},
            errors=[err],
        )
        self.assertEqual(resp.overall_status, "Failed")
        self.assertEqual(resp.errors[0].error_class, "Input/structure")

    def test_adapters_skipped_when_no_payload(self) -> None:
        for stage in STAGE_ORDER:
            res = run_stage_adapter(stage, payload=None)
            self.assertEqual(res.execution_status, "Skipped")
            self.assertTrue(res.sources_loaded)
            self.assertFalse(res.validation_performed)

    def test_adapters_validate_p4_and_p5_contracts(self) -> None:
        rec = StepRecord(
            workflow_id="wf-1",
            run_id="run-1",
            step_id="step-1",
            sequence=1,
            status="SUCCEEDED",
            started_at="2026-12-18T00:00:00Z",
            finished_at="2026-12-18T00:00:01Z",
            query_component_ref="unavailable",
        )
        p4_ok = run_stage_adapter("P4", payload=rec)
        self.assertEqual(p4_ok.execution_status, "Completed")
        self.assertTrue(p4_ok.validation_performed)

        p4_bad_sql = run_stage_adapter("P4", payload="DROP TABLE orders")
        self.assertEqual(p4_bad_sql.execution_status, "Failed")
        self.assertIsNotNone(p4_bad_sql.error)

        p5_state = ValidationStateRecord(
            check_statuses={"schema_check": "PASSED"},
            correction_status="NONE_REQUIRED",
            release_state="HELD_UNRESOLVED",
            dqf_count=None,
            rv_count=None,
        )
        p5_ok = run_stage_adapter("P5", payload=p5_state)
        self.assertEqual(p5_ok.execution_status, "Completed")
        self.assertIsNone(p5_ok.output.confidence_score)

    def test_orchestrator_invalid_request(self) -> None:
        resp = run_enterprise_analytics(user_query="   ", dataset_id="nova_retail")
        self.assertEqual(resp.overall_status, "Failed")
        self.assertEqual(resp.errors[0].stage, "request")
        for stage in STAGE_ORDER:
            self.assertEqual(resp.stage_results[stage].execution_status, "Not Started")

    def test_orchestrator_invalid_domain_folder_blocks_stages(self) -> None:
        resp = run_enterprise_analytics(
            user_query="Show revenue",
            dataset_id="nova_retail",
            domain_folder=WORKSPACE_ROOT / "nonexistent_domain_dir",
        )
        self.assertEqual(resp.overall_status, "Blocked")
        for stage in STAGE_ORDER:
            self.assertEqual(resp.stage_results[stage].execution_status, "Blocked")

    def test_orchestrator_downstream_blocking_on_p1_failure(self) -> None:
        resp = run_enterprise_analytics(
            user_query="Show revenue",
            dataset_id="nova_retail",
            stage_payloads={"P1": {}},
        )
        self.assertEqual(resp.overall_status, "Failed")
        self.assertEqual(resp.stage_results["P1"].execution_status, "Failed")
        self.assertTrue(len(resp.stage_results["P1"].validation_errors) > 0)
        for stage in ("P2", "P3", "P4", "P5"):
            self.assertEqual(resp.stage_results[stage].execution_status, "Blocked")

    def test_orchestrator_sequencing_with_domain_context_and_none_confidence(self) -> None:
        enterprise_dir = WORKSPACE_ROOT / "02 Enterprise Documents (Nova Retail)"
        resp = run_enterprise_analytics(
            user_query="Show net margin by region",
            dataset_id="nova_retail",
            domain_folder=enterprise_dir,
            domain_name="Nova Retail",
        )
        self.assertTrue(resp.domain_context_loaded)
        self.assertEqual(resp.domain_document_count, 8)
        self.assertEqual(resp.overall_status, "Skipped")
        for stage in STAGE_ORDER:
            self.assertEqual(resp.stage_results[stage].execution_status, "Skipped")
        self.assertIsNotNone(resp.validation_state)
        self.assertIsNone(resp.validation_state.confidence_score)
        self.assertEqual(resp.validation_state.release_state, "HELD_UNRESOLVED")


if __name__ == "__main__":
    unittest.main(verbosity=2)
