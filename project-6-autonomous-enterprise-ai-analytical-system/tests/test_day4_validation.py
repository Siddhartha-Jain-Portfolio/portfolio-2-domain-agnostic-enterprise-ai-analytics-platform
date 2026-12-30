"""Day 4 offline validation suite covering module, contract, and integration checks."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest.mock import patch

P6_ROOT = Path(__file__).resolve().parents[1]
if str(P6_ROOT) not in sys.path:
    sys.path.insert(0, str(P6_ROOT))

from orchestration import run_enterprise_analytics
from projects.adapters import run_stage_adapter
from projects.contracts import StepRecord, ValidationStateRecord


def _valid_p1_instance() -> dict:
    return {
        "artifact_identity": {
            "document_name": "Test P1 Blueprint",
            "project": "Project 1",
            "version": "V5.1",
            "status": "Draft",
        },
        "business_problem_blueprint": {
            "requirement_overview": {
                "requirement_id": "REQ-001",
                "standardized_business_requirement": "Compute net margin by region.",
                "information_state": "USER-EXPLICIT",
                "source": ["user_query"],
            },
            "business_understanding": {"objective": "Measure profitability"},
            "analytical_requirements": {"metrics": ["net_margin"]},
            "expected_analytical_outcome": {
                "outcomes": [
                    {
                        "value": "Regional net margin summary",
                        "information_state": "USER-EXPLICIT",
                        "source": ["user_query"],
                    }
                ]
            },
            "traceability": {"requirement_traceability": [{"requirement_id": "REQ-001"}]},
            "handoff_status": {
                "status": "READY",
                "next_stage": "Project 2",
                "boundary_status": "WITHIN_SCOPE",
                "information_state": "USER-EXPLICIT",
                "source": ["user_query"],
            },
        },
    }


def _valid_p2_instance() -> dict:
    return {
        "blueprint_identity": {
            "blueprint_id": "P2-TEST-001",
            "project": "Project 2",
            "version": "2.2",
            "dataset_id": "nova_retail",
            "status": "Draft",
        },
        "business_requirement_context": {
            "requirement_id": "REQ-001",
            "business_question": "What is net margin by region?",
            "business_objective": "Measure profitability",
            "business_entities": ["orders", "stores"],
        },
        "selected_features": [],
        "project_3_handoff": {
            "handoff_status": "READY",
            "data_available_for_planning": True,
            "required_tables": ["orders", "stores"],
            "required_columns": ["orders.net_amount", "stores.region"],
            "required_features": [],
            "traceability": {"requirement_id": "REQ-001"},
            "validation_status": "PASSED",
        },
        "validation_and_integrity_status": {
            "requirement_coverage_status": "PASSED",
            "table_integrity_status": "PASSED",
            "feature_integrity_status": "PASSED",
            "relationship_integrity_status": "PASSED",
            "quality_evidence_status": "PASSED",
            "recommendation_consistency_status": "PASSED",
            "limitation_preservation_status": "PASSED",
            "traceability_status": "PASSED",
            "upstream_parity_status": "PASSED",
            "md_json_parity_status": "PASSED",
            "machine_contract_validation_status": "PASSED",
            "boundary_check_status": "PASSED",
            "handoff_readiness_status": "PASSED",
            "overall_validation_status": "PASSED",
        },
    }


def _valid_p3_instance() -> dict:
    return {
        "blueprint_identity_and_state": {
            "blueprint_id": "P3-TEST-001",
            "project_id": "Project 3",
            "major_question_id": "MQ1",
            "version": "2.1",
            "status": "Draft",
            "scope": "Analytical Planning",
        },
        "requirement": {
            "requirement_id": "REQ-001",
            "requirement_text": "Compute net margin by region.",
            "source_reference": "P1:REQ-001",
            "traceability": {"p1_ref": "REQ-001"},
        },
        "objectives": [
            {
                "objective_id": "OBJ-001",
                "objective_text": "Calculate net margin",
                "requirement_reference": "REQ-001",
                "source_reference": "P1:REQ-001",
            }
        ],
        "data_foundation": {
            "data_foundation_id": "DF-001",
            "source_reference": "P2:P2-TEST-001",
        },
        "workflows": [
            {
                "workflow_id": "WF-001",
                "workflow_step_id": "STEP-001",
                "sequence": 1,
                "step_description": "Aggregate net margin by region",
                "source_reference": "P2:P2-TEST-001",
            }
        ],
        "traceability": [],
        "validation": [],
        "handoff": {
            "handoff_id": "HO-001",
            "source_artifact": "P3-TEST-001",
            "target_project": "Project 4",
            "handoff_status": "READY",
            "receiving_stage": "SQL Workflow",
            "handoff_artifact": "P3-TEST-001",
            "required_information": ["grain", "formulas"],
            "boundary_status": "WITHIN_SCOPE",
            "preserved_information": ["REQ-001"],
            "source_reference": "P3:P3-TEST-001",
        },
    }


class TestDay4Validation(unittest.TestCase):
    """Day 4 offline module, contract, and integration validation tests."""

    def test_valid_p1_p2_p3_schema_validation_completed(self) -> None:
        p1 = run_stage_adapter("P1", payload=_valid_p1_instance())
        p2 = run_stage_adapter("P2", payload=_valid_p2_instance())
        p3 = run_stage_adapter("P3", payload=_valid_p3_instance())
        for res in (p1, p2, p3):
            self.assertEqual(res.execution_status, "Completed", res.validation_errors)
            self.assertTrue(res.validation_performed)
            self.assertEqual(res.validation_errors, [])
            self.assertIsNone(res.error)

    def test_invalid_p4_and_p5_contracts_fail_and_block(self) -> None:
        bad_step = StepRecord(
            workflow_id="",
            run_id="run-1",
            step_id="step-1",
            sequence=1,
            status="FAILED",
            started_at="2026-12-18",
        )
        p4_resp = run_enterprise_analytics(
            user_query="Show margin",
            dataset_id="nova_retail",
            stage_payloads={"P4": bad_step},
        )
        self.assertEqual(p4_resp.overall_status, "Failed")
        self.assertEqual(p4_resp.stage_results["P4"].execution_status, "Failed")
        self.assertEqual(p4_resp.stage_results["P5"].execution_status, "Blocked")

        bad_p5 = ValidationStateRecord(
            check_statuses={"schema_check": "FAILED"},
            correction_status="CORRECTION_SUCCEEDED",
            release_state="RELEASE_VERIFIED",
            revalidation_completed=False,
        )
        p5_res = run_stage_adapter("P5", payload=bad_p5)
        self.assertEqual(p5_res.execution_status, "Failed")
        self.assertTrue(len(p5_res.validation_errors) >= 2)
        self.assertIsNotNone(p5_res.error)

    def test_mixed_completed_and_skipped_produces_held(self) -> None:
        resp = run_enterprise_analytics(
            user_query="Show net margin",
            dataset_id="nova_retail",
            stage_payloads={"P1": _valid_p1_instance()},
        )
        self.assertEqual(resp.stage_results["P1"].execution_status, "Completed")
        self.assertEqual(resp.stage_results["P2"].execution_status, "Skipped")
        self.assertEqual(resp.overall_status, "Held")
        self.assertIsNotNone(resp.validation_state)
        self.assertIsNone(resp.validation_state.confidence_score)

    def test_unexpected_adapter_exceptions_return_structured_failed_results(self) -> None:
        unknown_res = run_stage_adapter("P9")
        self.assertEqual(unknown_res.execution_status, "Failed")
        self.assertIsNotNone(unknown_res.error)
        self.assertEqual(unknown_res.error.error_class, "Execution")

        with patch("projects.adapters.P1Interface.get_status", side_effect=RuntimeError("boom")):
            status_err = run_stage_adapter("P1")
            self.assertEqual(status_err.execution_status, "Failed")
            self.assertIsNotNone(status_err.error)
            self.assertIn("boom", status_err.error.message)

        with patch(
            "projects.adapters.P1Interface.validate_instance",
            side_effect=FileNotFoundError("missing schema"),
        ):
            val_err = run_stage_adapter("P1", payload=_valid_p1_instance())
            self.assertEqual(val_err.execution_status, "Failed")
            self.assertIsNotNone(val_err.error)
            self.assertEqual(val_err.error.error_class, "Execution")
            self.assertIn("missing schema", val_err.error.message)


if __name__ == "__main__":
    unittest.main(verbosity=2)
