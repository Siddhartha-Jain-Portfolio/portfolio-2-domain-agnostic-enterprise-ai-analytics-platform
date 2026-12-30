"""Strictly offline unit tests for B-01 Stage B1-2 (P1, P2, and P3 engines)."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from engines.p1_engine import P1Engine
from engines.p2_engine import P2Engine
from engines.p3_engine import P3Engine
from engines.p4_engine import P4Engine
from engines.p5_engine import P5Engine
from projects.contracts import ConnectionCheckResult, InterfaceStatus, StageResult, StepRecord, ValidationStateRecord
from validation.evidence_framework import FindingRecord


class _FakeInterface:
    """Offline mock implementing load_sources / get_status / validate_instance."""

    def __init__(self, project: str, errors: list[str] | None = None) -> None:
        self.project = project
        self.errors = errors or []

    def get_status(self) -> InterfaceStatus:
        return InterfaceStatus(
            project=self.project,
            spec_version="v1.0",
            si_version="v1.1",
            schema_version="v1.0",
            upstream_executable_code_available=True,
            available_capabilities=["validation"],
            unavailable_capabilities=[],
        )

    def load_sources(self) -> dict[str, Any]:
        return {}

    def validate_instance(self, _instance: dict[str, Any]) -> list[str]:
        return list(self.errors)


class _FakeLLM:
    def __init__(self, response: Any = None, exc: Exception | None = None) -> None:
        self.response = response
        self.exc = exc

    def generate_json(self, _sys: str, _usr: str) -> Any:
        if self.exc is not None:
            raise self.exc
        return self.response


class _FakeConnector:
    def __init__(self, tables: list[dict[str, Any]] | None = None, status: str = "Passed") -> None:
        self.tables = tables if tables is not None else [{"table_name": "orders", "table_type": "BASE TABLE"}]
        self.status = status

    def check_connection(self) -> ConnectionCheckResult:
        return ConnectionCheckResult("mock", "check", "Passed")

    def discover_metadata(self) -> ConnectionCheckResult:
        return ConnectionCheckResult(
            "mock",
            "metadata",
            self.status,  # type: ignore[arg-type]
            details={"tables": self.tables, "table_count": len(self.tables), "column_count": 5},
            error=None if self.status == "Passed" else "Metadata error",
        )

    def validate_sql_policy(self, sql: str) -> tuple[bool, str | None]:
        return True, None

    def dry_run_sql(self, sql: str) -> ConnectionCheckResult:
        return ConnectionCheckResult("mock", "dry_run", "Passed")

    def execute_readonly_sql(self, sql: str, max_rows: int = 100) -> ConnectionCheckResult:
        return ConnectionCheckResult("mock", "exec", "Passed")


class TestB01StageB12Engines(unittest.TestCase):
    def test_p1_valid_missing_query_and_invalid_schema(self) -> None:
        # Valid LLM response
        p1 = P1Engine(llm_client=_FakeLLM({"requirement_id": "R1"}), interface=_FakeInterface("P1"))  # type: ignore[arg-type]
        res = p1.run("Analyze revenue trend")
        self.assertEqual(res.execution_status, "Completed")
        self.assertEqual(res.output, {"requirement_id": "R1"})

        # Empty query rejected
        self.assertEqual(p1.run("  ").execution_status, "Failed")

        # No LLM & no draft -> Held
        p1_none = P1Engine(interface=_FakeInterface("P1"))  # type: ignore[arg-type]
        self.assertEqual(p1_none.run("Analyze revenue").execution_status, "Held")

        # Non-dict LLM output -> Failed Input/structure
        p1_bad = P1Engine(llm_client=_FakeLLM(["not", "a", "dict"]), interface=_FakeInterface("P1"))  # type: ignore[arg-type]
        self.assertEqual(p1_bad.run("Analyze revenue").execution_status, "Failed")

        # Schema validation failure
        p1_err = P1Engine(
            llm_client=_FakeLLM({"bad": True}),
            interface=_FakeInterface("P1", errors=["missing requirement_id"]),  # type: ignore[arg-type]
        )
        r_err = p1_err.run("Analyze revenue")
        self.assertEqual(r_err.execution_status, "Failed")
        self.assertEqual(r_err.validation_errors, ["missing requirement_id"])

    def test_p2_requires_completed_p1_and_handles_missing_metadata(self) -> None:
        p1_ok = StageResult("P1", "Completed", output={"requirement_id": "R1"})
        p1_bad = StageResult("P1", "Failed")

        p2 = P2Engine(_FakeConnector(), interface=_FakeInterface("P2"))  # type: ignore[arg-type]
        self.assertEqual(p2.run(p1_bad, dataset_id="nova_retail").execution_status, "Blocked")

        r_ok = p2.run(p1_ok, dataset_id="nova_retail")
        self.assertEqual(r_ok.execution_status, "Completed")
        self.assertEqual(r_ok.output["discovered_tables"], ["orders"])
        for req_section in (
            "blueprint_identity",
            "business_requirement_context",
            "selected_features",
            "project_3_handoff",
            "validation_and_integrity_status",
        ):
            self.assertIn(req_section, r_ok.output)

        # Real P2Interface Draft 2020-12 JSON Schema validation must pass with 0 errors
        p2_real = P2Engine(_FakeConnector())  # type: ignore[arg-type]
        r_real = p2_real.run(p1_ok, dataset_id="nova_retail")
        self.assertEqual(r_real.execution_status, "Completed", r_real.validation_errors)
        self.assertEqual(r_real.validation_errors, [])
        self.assertEqual(r_real.output["business_requirement_context"]["requirement_id"], "R1")

        # Empty metadata -> Held (never invents schema)
        p2_empty = P2Engine(_FakeConnector(tables=[]), interface=_FakeInterface("P2"))  # type: ignore[arg-type]
        self.assertEqual(p2_empty.run(p1_ok, dataset_id="nova_retail").execution_status, "Held")

        # Metadata failure -> Failed
        p2_fail = P2Engine(_FakeConnector(status="Failed"), interface=_FakeInterface("P2"))  # type: ignore[arg-type]
        self.assertEqual(p2_fail.run(p1_ok, dataset_id="nova_retail").execution_status, "Failed")

    def test_p3_requires_completed_p1_p2_and_validates_schema(self) -> None:
        p1_ok = StageResult("P1", "Completed", output={"requirement_id": "R1"})
        p2_ok = StageResult("P2", "Completed", output={"discovered_tables": ["orders"]})
        p2_bad = StageResult("P2", "Skipped")

        p3 = P3Engine(llm_client=_FakeLLM({"metrics": ["revenue"]}), interface=_FakeInterface("P3"))  # type: ignore[arg-type]
        self.assertEqual(p3.run(StageResult("P1", "Failed"), p2_ok).execution_status, "Blocked")
        self.assertEqual(p3.run(p1_ok, p2_bad).execution_status, "Blocked")

        r_ok = p3.run(p1_ok, p2_ok)
        self.assertEqual(r_ok.execution_status, "Completed")
        self.assertEqual(r_ok.output, {"metrics": ["revenue"]})

        # LLM exception -> Failed Execution
        p3_exc = P3Engine(llm_client=_FakeLLM(exc=RuntimeError("boom")), interface=_FakeInterface("P3"))  # type: ignore[arg-type]
        r_exc = p3_exc.run(p1_ok, p2_ok)
        self.assertEqual(r_exc.execution_status, "Failed")
        self.assertEqual(r_exc.error.error_class, "Execution")

        # Schema error -> Failed Input/structure
        p3_err = P3Engine(
            llm_client=_FakeLLM({"bad": True}),
            interface=_FakeInterface("P3", errors=["missing metrics"]),  # type: ignore[arg-type]
        )
        self.assertEqual(p3_err.run(p1_ok, p2_ok).execution_status, "Failed")

    def test_p4_sql_policy_dry_run_cap_permission_and_execution(self) -> None:
        class _FakeP4Interface(_FakeInterface):
            def validate_step_record(self, record: StepRecord) -> list[str]:
                return record.validate()

        class _P4Connector(_FakeConnector):
            def __init__(self, *, policy_ok: bool = True, dry_ok: bool = True, estimate: int = 128, exec_ok: bool = True) -> None:
                super().__init__()
                self.policy_ok = policy_ok
                self.dry_ok = dry_ok
                self.estimate = estimate
                self.exec_ok = exec_ok

            def validate_sql_policy(self, sql: str) -> tuple[bool, str | None]:
                return (True, None) if self.policy_ok else (False, "Forbidden SQL")

            def dry_run_sql(self, sql: str) -> ConnectionCheckResult:
                if not self.dry_ok:
                    return ConnectionCheckResult("mock", "dry_run", "Failed", error="Dry-run error")
                return ConnectionCheckResult("mock", "dry_run", "Passed", details={"bytes_processed_estimate": self.estimate})

            def execute_readonly_sql(self, sql: str, max_rows: int = 100) -> ConnectionCheckResult:
                if not self.exec_ok:
                    return ConnectionCheckResult("mock", "exec", "Failed", error="Exec error")
                return ConnectionCheckResult(
                    "mock",
                    "exec",
                    "Passed",
                    details={"job_id": "j-1", "bytes_processed": 128, "bytes_billed": 10485760, "rows": [{"x": 1}]},
                )

        p3_ok = StageResult("P3", "Completed", output={"sql": "SELECT 1 AS x"})
        iface = _FakeP4Interface("P4")

        # Blocked on non-Completed P3
        self.assertEqual(
            P4Engine(_P4Connector(), interface=iface).run(StageResult("P3", "Failed"), workflow_id="w1", run_id="r1").execution_status,  # type: ignore[arg-type]
            "Blocked",
        )
        # Missing SQL -> Held with query_component_ref="unavailable" and validated StepRecord
        r_miss = P4Engine(_P4Connector(), interface=iface).run(StageResult("P3", "Completed", output={}), workflow_id="w1", run_id="r1")  # type: ignore[arg-type]
        self.assertEqual(r_miss.execution_status, "Held")
        self.assertTrue(r_miss.validation_performed)
        self.assertEqual(r_miss.validation_errors, [])
        self.assertEqual(r_miss.output["step_records"][0].query_component_ref, "unavailable")

        # Raised exception from dry_run_sql()
        class _RaisingDryRunConnector(_P4Connector):
            def dry_run_sql(self, sql: str) -> ConnectionCheckResult:
                raise RuntimeError("dry-run network error")

        r_dry_exc = P4Engine(_RaisingDryRunConnector(), interface=iface).run(p3_ok, workflow_id="w1", run_id="r1")  # type: ignore[arg-type]
        self.assertEqual(r_dry_exc.execution_status, "Failed")
        self.assertEqual(r_dry_exc.error.error_class, "Execution")

        # Policy rejected
        self.assertEqual(
            P4Engine(_P4Connector(policy_ok=False), interface=iface).run(p3_ok, workflow_id="w1", run_id="r1").execution_status,  # type: ignore[arg-type]
            "Failed",
        )
        # Dry-run failed
        self.assertEqual(
            P4Engine(_P4Connector(dry_ok=False), interface=iface).run(p3_ok, workflow_id="w1", run_id="r1").execution_status,  # type: ignore[arg-type]
            "Failed",
        )
        # Estimate exceeds cap
        self.assertEqual(
            P4Engine(_P4Connector(estimate=999), interface=iface, max_bytes_billed=100).run(p3_ok, workflow_id="w1", run_id="r1").execution_status,  # type: ignore[arg-type]
            "Failed",
        )
        # Permission not granted -> Held (dry-run only)
        self.assertEqual(
            P4Engine(_P4Connector(), interface=iface).run(p3_ok, workflow_id="w1", run_id="r1", allow_execution=False).execution_status,  # type: ignore[arg-type]
            "Held",
        )
        # Connector execution failure
        self.assertEqual(
            P4Engine(_P4Connector(exec_ok=False), interface=iface).run(p3_ok, workflow_id="w1", run_id="r1", allow_execution=True).execution_status,  # type: ignore[arg-type]
            "Failed",
        )
        # Successful execution with valid StepRecord
        r_ok = P4Engine(_P4Connector(), interface=iface).run(p3_ok, workflow_id="w1", run_id="r1", allow_execution=True)  # type: ignore[arg-type]
        self.assertEqual(r_ok.execution_status, "Completed")
        self.assertEqual(r_ok.output["rows"], [{"x": 1}])
        self.assertEqual(r_ok.output["step_records"][0].validate(), [])

    def test_p5_missing_evidence_failed_checks_and_verified_release(self) -> None:
        class _FakeP5Interface(_FakeInterface):
            def validate_state_record(self, record: ValidationStateRecord) -> list[str]:
                return record.validate()

        p5 = P5Engine(interface=_FakeP5Interface("P5"))  # type: ignore[arg-type]
        p4_ok = StageResult("P4", "Completed", output={"rows": [{"x": 1}]})
        p4_held = StageResult("P4", "Held", output={"rows": []})

        # Missing DQF/RV -> HELD_UNRESOLVED, None counts & None confidence_score
        r_unres = p5.run(p4_ok)
        self.assertEqual(r_unres.execution_status, "Held")
        self.assertIsNone(r_unres.output.dqf_count)
        self.assertIsNone(r_unres.output.rv_count)
        self.assertIsNone(r_unres.output.confidence_score)
        self.assertEqual(r_unres.output.release_state, "HELD_UNRESOLVED")

        # Held P4 -> HELD_UNRESOLVED even if counts passed
        self.assertEqual(p5.run(p4_held, dqf_count=0, rv_count=0, counted_findings=[]).output.release_state, "HELD_UNRESOLVED")

        rv_finding = FindingRecord(
            issue_ref="B01-TEST-RV-001",
            category="RV",
            source_file="b01_fixture.sql",
            source_version="v1.0",
            affected_output="test_output",
            evidence_refs=["mock:job-rv-1"],
            duplicate_review_ref="dup-b01-rv-1",
            classification_status="CONFIRMED_RV",
            business_rule_ref="BR-TEST-01",
            mq2_check_ref="B02",
        )
        dqf_finding = FindingRecord(
            issue_ref="B01-TEST-DQF-001",
            category="DQF",
            source_file="b01_fixture.csv",
            source_version="v1.0",
            affected_output="test_output",
            evidence_refs=["mock:job-dqf-1"],
            duplicate_review_ref="dup-b01-dqf-1",
            classification_status="CONFIRMED_DQF",
            criterion_ref="MQ1-D2-004",
        )

        # rv_count > 0 -> HELD_BLOCKED
        r_blk = p5.run(p4_ok, dqf_count=0, rv_count=1, counted_findings=[rv_finding])
        self.assertEqual(r_blk.execution_status, "Held")
        self.assertEqual(r_blk.output.release_state, "HELD_BLOCKED")
        self.assertEqual(r_blk.output.confidence_score, 75.0)

        # dqf_count > 0 -> RELEASE_CONDITIONAL
        r_cond = p5.run(p4_ok, dqf_count=1, rv_count=0, counted_findings=[dqf_finding])
        self.assertEqual(r_cond.execution_status, "Completed")
        self.assertEqual(r_cond.output.release_state, "RELEASE_CONDITIONAL")
        self.assertEqual(r_cond.output.confidence_score, 85.0)

        # All clean -> RELEASE_VERIFIED (100.0)
        r_ver = p5.run(p4_ok, dqf_count=0, rv_count=0, counted_findings=[], check_statuses={"dqf": "PASSED", "rv": "PASSED"})
        self.assertEqual(r_ver.execution_status, "Completed")
        self.assertEqual(r_ver.output.release_state, "RELEASE_VERIFIED")
        self.assertEqual(r_ver.output.confidence_score, 100.0)

        # Failed P4 -> Blocked
        self.assertEqual(p5.run(StageResult("P4", "Failed")).execution_status, "Blocked")

        # Blocking check_statuses (FAILED / NOT_RUN) when dqf=0, rv=0 -> HELD_BLOCKED
        r_chk_fail = p5.run(p4_ok, dqf_count=0, rv_count=0, counted_findings=[], check_statuses={"dqf": "FAILED", "rv": "PASSED"})
        self.assertEqual(r_chk_fail.execution_status, "Held")
        self.assertEqual(r_chk_fail.output.release_state, "HELD_BLOCKED")

        r_chk_not_run = p5.run(p4_ok, dqf_count=0, rv_count=0, counted_findings=[], check_statuses={"dqf": "NOT_RUN", "rv": "PASSED"})
        self.assertEqual(r_chk_not_run.execution_status, "Held")
        self.assertEqual(r_chk_not_run.output.release_state, "HELD_BLOCKED")

        # Conditional check_status when no blocking condition exists -> RELEASE_CONDITIONAL
        r_chk_cond = p5.run(p4_ok, dqf_count=0, rv_count=0, counted_findings=[], check_statuses={"dqf": "CONDITIONAL", "rv": "PASSED"})
        self.assertEqual(r_chk_cond.execution_status, "Completed")
        self.assertEqual(r_chk_cond.output.release_state, "RELEASE_CONDITIONAL")

        # CORRECTION_SUCCEEDED with revalidation_completed=False -> fails ValidationStateRecord.validate()
        r_corr_invalid = p5.run(
            p4_ok,
            dqf_count=0,
            rv_count=0,
            counted_findings=[],
            check_statuses={"dqf": "PASSED", "rv": "PASSED"},
            correction_status="CORRECTION_SUCCEEDED",
            revalidation_completed=False,
        )
        self.assertEqual(r_corr_invalid.execution_status, "Failed")
        self.assertTrue(any("revalidation_completed=True" in e for e in r_corr_invalid.validation_errors))


if __name__ == "__main__":
    unittest.main(verbosity=2)
