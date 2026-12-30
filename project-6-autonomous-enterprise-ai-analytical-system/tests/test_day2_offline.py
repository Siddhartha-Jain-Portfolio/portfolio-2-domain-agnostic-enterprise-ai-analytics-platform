"""Offline verification suite for MQ1 Day 2 P1-P5 interfaces and contracts."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

P6_ROOT = Path(__file__).resolve().parents[1]
WORKSPACE_ROOT = P6_ROOT.parent
if str(P6_ROOT) not in sys.path:
    sys.path.insert(0, str(P6_ROOT))

from projects.contracts import StepRecord, ValidationStateRecord, compute_confidence_score
from projects.domain_context import load_domain_context
from projects.p1_interface import P1Interface
from projects.p2_interface import P2Interface
from projects.p3_interface import P3Interface
from projects.p4_interface import P4Interface
from projects.p5_interface import P5Interface


class TestDay2Offline(unittest.TestCase):
    """Verify Day 2 interfaces, contracts, and workspace boundaries offline."""

    def test_p1_to_p5_status_and_sources(self) -> None:
        interfaces = [
            (P1Interface(), "V5.1", "1.1", "1.0"),
            (P2Interface(), "2.2", "1.1", "1.0"),
            (P3Interface(), "2.1", "1.1", "1.0"),
            (P4Interface(), "1.0.7", "1.2", None),
            (P5Interface(), "1.3", "1.3", None),
        ]
        for iface, exp_spec, exp_si, exp_schema in interfaces:
            status = iface.get_status()
            self.assertFalse(status.upstream_executable_code_available)
            self.assertEqual(status.spec_version, exp_spec)
            self.assertEqual(status.si_version, exp_si)
            self.assertEqual(status.schema_version, exp_schema)
            sources = iface.load_sources()
            self.assertIsInstance(sources, dict)
            self.assertTrue(len(sources) >= 2)

    def test_p1_p2_p3_schema_validation_rejects_empty(self) -> None:
        for cls in (P1Interface, P2Interface, P3Interface):
            errors = cls().validate_instance({})
            self.assertIsInstance(errors, list)
            self.assertTrue(len(errors) > 0)

    def test_p4_step_record_and_sql_policy(self) -> None:
        p4 = P4Interface()
        valid_rec = StepRecord(
            workflow_id="wf-1",
            run_id="run-1",
            step_id="step-1",
            sequence=1,
            status="SUCCEEDED",
            started_at="2026-12-18T00:00:00Z",
            finished_at="2026-12-18T00:00:01Z",
            query_component_ref="unavailable",
        )
        self.assertEqual(p4.validate_step_record(valid_rec), [])

        bad_rec = StepRecord(
            workflow_id="wf-1",
            run_id="run-1",
            step_id="step-1",
            sequence=1,
            status="SUCCEEDED",
            started_at="2026-12-18T00:00:00",
        )
        self.assertTrue(len(p4.validate_step_record(bad_rec)) > 0)

        self.assertEqual(p4.validate_sql_policy("SELECT 1"), (True, None))
        self.assertFalse(p4.validate_sql_policy("DROP TABLE orders")[0])
        self.assertFalse(p4.validate_sql_policy("DELETE FROM orders WHERE 1=1")[0])

    def test_p5_confidence_and_three_layer_states(self) -> None:
        p5 = P5Interface()
        self.assertIsNone(compute_confidence_score(None, None))
        self.assertEqual(compute_confidence_score(1, 1), 60.0)

        valid_state = ValidationStateRecord(
            check_statuses={"schema_check": "PASSED"},
            correction_status="NONE_REQUIRED",
            release_state="RELEASE_VERIFIED",
            dqf_count=0,
            rv_count=0,
        )
        self.assertEqual(p5.validate_state_record(valid_state), [])

        invalid_corr = ValidationStateRecord(
            check_statuses={"schema_check": "PASSED"},
            correction_status="CORRECTION_SUCCEEDED",
            release_state="RELEASE_CONDITIONAL",
            revalidation_completed=False,
        )
        self.assertTrue(len(p5.validate_state_record(invalid_corr)) > 0)

        invalid_rel = ValidationStateRecord(
            check_statuses={"schema_check": "FAILED"},
            correction_status="NONE_REQUIRED",
            release_state="RELEASE_VERIFIED",
        )
        self.assertTrue(len(p5.validate_state_record(invalid_rel)) > 0)

    def test_domain_context_loader(self) -> None:
        enterprise_dir = WORKSPACE_ROOT / "02 Enterprise Documents (Nova Retail)"
        bundle = load_domain_context(enterprise_dir, domain_name="Nova Retail")
        self.assertEqual(bundle.domain_name, "Nova Retail")
        self.assertEqual(len(bundle.documents), 8)

    def test_orchestration_folder_remains_empty_in_day2(self) -> None:
        orch_dir = P6_ROOT / "orchestration"
        files = [p for p in orch_dir.iterdir() if p.name != "__pycache__"]
        self.assertEqual(files, [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
