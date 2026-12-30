"""Offline end-to-end orchestration tests for B-01 Stage B1-4 (P1 -> P5)."""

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
from orchestration.orchestrator import run_enterprise_analytics
from orchestration.workflow_manager import WorkflowManager
from projects.contracts import ConnectionCheckResult, InterfaceStatus, StepRecord, ValidationStateRecord


class _FakeInterface:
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

    def validate_step_record(self, record: StepRecord) -> list[str]:
        return record.validate()

    def validate_state_record(self, record: ValidationStateRecord) -> list[str]:
        return record.validate()


class _FakeLLM:
    def __init__(self, response: dict[str, Any]) -> None:
        self.response = response

    def generate_json(self, _sys: str, _usr: str) -> dict[str, Any]:
        return self.response


class _FakeConnector:
    def __init__(self) -> None:
        self.executed: list[str] = []

    def check_connection(self) -> ConnectionCheckResult:
        return ConnectionCheckResult("mock", "check", "Passed")

    def discover_metadata(self) -> ConnectionCheckResult:
        return ConnectionCheckResult(
            "mock",
            "metadata",
            "Passed",
            details={"tables": [{"table_name": "orders", "table_type": "BASE TABLE"}], "table_count": 1, "column_count": 5},
        )

    def validate_sql_policy(self, sql: str) -> tuple[bool, str | None]:
        return True, None

    def dry_run_sql(self, sql: str) -> ConnectionCheckResult:
        return ConnectionCheckResult("mock", "dry_run", "Passed", details={"bytes_processed_estimate": 128})

    def execute_readonly_sql(self, sql: str, max_rows: int = 100) -> ConnectionCheckResult:
        self.executed.append(sql)
        return ConnectionCheckResult(
            "mock",
            "exec",
            "Passed",
            details={"job_id": "e2e-1", "bytes_processed": 128, "bytes_billed": 10485760, "rows": [{"rev": 100}]},
        )


def _build_registry(conn: _FakeConnector, *, p1_err: list[str] | None = None, p2_err: list[str] | None = None, p3_err: list[str] | None = None) -> dict[str, Any]:
    return {
        "P1": P1Engine(llm_client=_FakeLLM({"requirement_id": "R1"}), interface=_FakeInterface("P1", p1_err)),  # type: ignore[arg-type]
        "P2": P2Engine(conn, interface=_FakeInterface("P2", p2_err)),  # type: ignore[arg-type]
        "P3": P3Engine(llm_client=_FakeLLM({"sql": "SELECT 1 AS rev"}), interface=_FakeInterface("P3", p3_err)),  # type: ignore[arg-type]
        "P4": P4Engine(conn, interface=_FakeInterface("P4")),  # type: ignore[arg-type]
        "P5": P5Engine(interface=_FakeInterface("P5")),  # type: ignore[arg-type]
    }


class TestB01E2EOrchestration(unittest.TestCase):
    def test_01_full_e2e_default_denies_sql_and_holds_p5_unresolved(self) -> None:
        conn = _FakeConnector()
        wm = WorkflowManager()
        resp = run_enterprise_analytics(
            "Analyze revenue",
            "nova_retail",
            workflow_manager=wm,
            workflow_id="wf-e2e-default",
            engine_registry=_build_registry(conn),
        )
        # Default allow_sql_execution=False -> NO SQL executed!
        self.assertEqual(conn.executed, [])
        self.assertEqual(resp.stage_results["P1"].execution_status, "Completed")
        self.assertEqual(resp.stage_results["P2"].execution_status, "Completed")
        self.assertEqual(resp.stage_results["P3"].execution_status, "Completed")
        self.assertEqual(resp.stage_results["P4"].execution_status, "Held")
        self.assertEqual(resp.stage_results["P5"].execution_status, "Held")
        self.assertEqual(resp.validation_state.release_state, "HELD_UNRESOLVED")
        self.assertIsNone(resp.validation_state.confidence_score)
        self.assertEqual(resp.overall_status, "Held")

    def test_02_full_e2e_with_explicit_mock_sql_permission(self) -> None:
        conn = _FakeConnector()
        resp = run_enterprise_analytics(
            "Analyze revenue",
            "nova_retail",
            engine_registry=_build_registry(conn),
            allow_sql_execution=True,
        )
        self.assertEqual(conn.executed, ["SELECT 1 AS rev"])
        self.assertEqual(resp.stage_results["P4"].execution_status, "Completed")
        # Without DQF/RV evidence, P5 still honestly reports HELD_UNRESOLVED
        self.assertEqual(resp.validation_state.release_state, "HELD_UNRESOLVED")
        self.assertIsNone(resp.validation_state.confidence_score)

    def test_03_upstream_failures_block_downstream_stages(self) -> None:
        for failing_stage, kw in (("P1", "p1_err"), ("P2", "p2_err"), ("P3", "p3_err")):
            conn = _FakeConnector()
            resp = run_enterprise_analytics(
                "Analyze revenue",
                "nova_retail",
                engine_registry=_build_registry(conn, **{kw: ["schema error"]}),
                allow_sql_execution=True,
            )
            self.assertEqual(resp.stage_results[failing_stage].execution_status, "Failed")
            self.assertEqual(resp.stage_results["P5"].execution_status, "Blocked")
            self.assertEqual(resp.overall_status, "Failed")
            self.assertEqual(conn.executed, [])

    def test_04_opt_in_preserves_existing_mq1_to_mq4_default_behaviour(self) -> None:
        resp = run_enterprise_analytics("Analyze revenue", "nova_retail")
        self.assertEqual(resp.overall_status, "Skipped")
        self.assertEqual(resp.stage_results["P1"].execution_status, "Skipped")


if __name__ == "__main__":
    unittest.main(verbosity=2)
