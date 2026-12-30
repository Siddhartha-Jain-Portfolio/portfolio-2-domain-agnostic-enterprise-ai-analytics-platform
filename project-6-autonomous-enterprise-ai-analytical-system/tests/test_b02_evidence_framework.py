"""Offline unit and integration tests for B-02 reusable evidence framework and P5 contract alignment.

All fixtures and synthetic second-enterprise data are hypothetical test inputs, NOT Nova Retail findings.
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from engines.p5_engine import P5Engine
from projects.contracts import InterfaceStatus, StageResult, ValidationStateRecord
from validation.evidence_framework import (
    CheckSpec,
    EnterpriseValidationConfig,
    EvidenceBundle,
    FindingRecord,
    ValidationObservation,
    assess_enterprise_readiness,
    validate_counted_findings,
)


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

    def load_sources(self) -> dict[str, Any]:
        return {}

    def validate_state_record(self, record: ValidationStateRecord) -> list[str]:
        return record.validate()


def _sample_dqf(issue_ref: str = "SYN-DQF-001") -> FindingRecord:
    return FindingRecord(
        issue_ref=issue_ref,
        category="DQF",
        source_file="synthetic_orders.csv",
        source_version="v1.0",
        affected_output="orders_completeness",
        evidence_refs=["job:syn-001"],
        duplicate_review_ref="dup-rev-001",
        classification_status="CONFIRMED_DQF",
        criterion_ref="MQ1-D2-004",
    )


def _sample_rv(issue_ref: str = "SYN-RV-001") -> FindingRecord:
    return FindingRecord(
        issue_ref=issue_ref,
        category="RV",
        source_file="synthetic_rules.sql",
        source_version="v1.0",
        affected_output="kpi_margin",
        evidence_refs=["job:syn-002"],
        duplicate_review_ref="dup-rev-002",
        classification_status="CONFIRMED_RV",
        business_rule_ref="BR-SYN-01",
        mq2_check_ref="B02",
    )


class TestB02EvidenceFramework(unittest.TestCase):
    def test_observations_separated_from_confirmed_findings(self) -> None:
        obs = ValidationObservation(
            observation_id="obs-1",
            check_id="MQ1-D2-004",
            enterprise_id="syn_corp",
            dataset_id="syn_ds",
            status="OBSERVED",
            summary="Null email detected",
            execution_ref="job:obs-1",
            evidence_refs=["job:obs-1"],
        )
        pot = FindingRecord(
            issue_ref="SYN-POT-001",
            category="DQF",
            source_file="syn.csv",
            source_version="v1.0",
            affected_output="customers",
            evidence_refs=["job:obs-1"],
            duplicate_review_ref="dup-001",
            classification_status="POTENTIAL",
            criterion_ref="MQ1-D2-004",
        )
        bundle = EvidenceBundle(
            enterprise_id="syn_corp",
            dataset_id="syn_ds",
            observations=[obs],
            findings=[pot, _sample_dqf()],
        )
        self.assertEqual(len(bundle.confirmed_findings), 1)
        self.assertEqual(len(bundle.unresolved_findings), 1)
        self.assertEqual(bundle.dqf_count, 1)
        self.assertEqual(bundle.rv_count, 0)

    def test_duplicate_and_missing_evidence_rejected(self) -> None:
        errs = validate_counted_findings([_sample_dqf("DUP-1"), _sample_dqf("DUP-1")])
        self.assertTrue(any("Duplicate issue_ref" in e for e in errs))

        bad_dqf = _sample_dqf("BAD-1")
        bad_dqf.evidence_refs = []
        self.assertTrue(validate_counted_findings([bad_dqf]))

    def test_p5_rejects_bare_integer_counts_without_findings(self) -> None:
        p5 = P5Engine(interface=_FakeP5Interface())  # type: ignore[arg-type]
        p4_ok = StageResult("P4", "Completed", output={"rows": []})
        res = p5.run(p4_ok, dqf_count=1, rv_count=0)
        self.assertEqual(res.execution_status, "Failed")
        self.assertIn("CALCULATION_BLOCKED", res.error.message)

    def test_p5_missing_evidence_held_unresolved(self) -> None:
        p5 = P5Engine(interface=_FakeP5Interface())  # type: ignore[arg-type]
        p4_ok = StageResult("P4", "Completed", output={"rows": []})
        res = p5.run(p4_ok)
        self.assertEqual(res.execution_status, "Held")
        self.assertEqual(res.output.release_state, "HELD_UNRESOLVED")
        self.assertIsNone(res.output.confidence_score)

    def test_p5_valid_zero_and_nonzero_findings_preserve_formula(self) -> None:
        p5 = P5Engine(interface=_FakeP5Interface())  # type: ignore[arg-type]
        p4_ok = StageResult("P4", "Completed", output={"rows": []})

        # Valid zero findings with explicit empty list
        r0 = p5.run(p4_ok, dqf_count=0, rv_count=0, counted_findings=[])
        self.assertEqual(r0.execution_status, "Completed")
        self.assertEqual(r0.output.release_state, "RELEASE_VERIFIED")
        self.assertEqual(r0.output.confidence_score, 100.0)

        # Valid 1 DQF (-15%) + 1 RV (-25%) = 60%
        r1 = p5.run(p4_ok, dqf_count=1, rv_count=1, counted_findings=[_sample_dqf(), _sample_rv()])
        self.assertEqual(r1.output.release_state, "HELD_BLOCKED")
        self.assertEqual(r1.output.confidence_score, 60.0)

    def test_nova_retail_config_loads_and_flags_open_gaps(self) -> None:
        cfg_path = ROOT / "configs" / "nova_retail_validation.json"
        cfg = EnterpriseValidationConfig.from_json(cfg_path)
        self.assertEqual(cfg.enterprise_id, "nova_retail")
        self.assertEqual(len(cfg.tables), 10)
        report = assess_enterprise_readiness(cfg)
        self.assertEqual(report.status, "HELD_UNRESOLVED")
        self.assertFalse(report.is_ready)
        self.assertTrue(any("Incomplete RV business-rule mappings" in g for g in report.blocking_gaps))

    def test_synthetic_second_enterprise_reusability(self) -> None:
        # Synthetic logistics enterprise proving zero Nova Retail hardcoding
        syn_cfg = EnterpriseValidationConfig(
            enterprise_id="acme_logistics",
            dataset_id="acme_pg.fleet_ops",
            database_type="postgresql",
            schema_version="v1.0",
            metadata_available=True,
            ground_truth_available=True,
            approved_thresholds=True,
            tables=["shipments", "carriers"],
            dqf_checks=[CheckSpec("DQ-01", "DQF", "Null carrier ID", "acme_dq_v1")],
            rv_checks=[CheckSpec("RV-01", "RV", "On-time SLA", "acme_rules_v1", business_rule_ref="BR-SLA-01")],
        )
        obs = [
            ValidationObservation(
                observation_id="o1",
                check_id="DQ-01",
                enterprise_id="acme_logistics",
                dataset_id="acme_pg.fleet_ops",
                status="NO_ISSUE",
                summary="0 nulls",
                execution_ref="pg:job-1",
            )
        ]
        report = assess_enterprise_readiness(syn_cfg, observations=obs, findings=[])
        self.assertTrue(report.is_ready)
        self.assertEqual(report.status, "READY")


if __name__ == "__main__":
    unittest.main()
