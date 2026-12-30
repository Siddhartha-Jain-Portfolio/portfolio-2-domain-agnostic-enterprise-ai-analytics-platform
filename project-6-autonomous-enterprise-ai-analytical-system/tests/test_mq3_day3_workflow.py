"""Strictly offline unit & integration tests for Project 6 MQ3 Day 3."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from context.context_manager import ContextManager
from orchestration.orchestrator import run_enterprise_analytics
from orchestration.tool_dispatcher import (
    APPROVED_TOOL_SPECS,
    ToolDispatcher,
    get_gemini_function_declarations,
)
from orchestration.workflow_manager import WorkflowManager
from orchestration.workflow_models import (
    ToolCallRequest,
    WorkflowPolicyConfig,
)
from projects.contracts import ConnectionCheckResult, ErrorRecord, StageResult


class _MockBigQueryClient:
    """Offline mock implementing BigQueryClient interface without live calls."""

    def __init__(self) -> None:
        self.executed_queries: list[str] = []

    def check_connection(self) -> ConnectionCheckResult:
        return ConnectionCheckResult(
            service="BigQuery Sandbox (mock)",
            operation="authorised_access",
            status="Passed",
            details={"project_id": "portfolio-2-enterprise-ai", "dataset_id": "nova_retail", "location": "US"},
        )

    def discover_metadata(self) -> ConnectionCheckResult:
        return ConnectionCheckResult(
            service="BigQuery Sandbox (mock)",
            operation="metadata_discovery",
            status="Passed",
            details={"project_id": "portfolio-2-enterprise-ai", "dataset_id": "nova_retail", "table_count": 2, "column_count": 10, "tables": []},
        )

    @staticmethod
    def validate_sql_policy(sql: str) -> tuple[bool, str | None]:
        from connections.bigquery_client import BigQueryClient

        return BigQueryClient.validate_sql_policy(sql)

    def dry_run_sql(self, sql: str) -> ConnectionCheckResult:
        ok, reason = self.validate_sql_policy(sql)
        if not ok:
            return ConnectionCheckResult("BigQuery Sandbox (mock)", "sql_dry_run", "Blocked", error=reason)
        return ConnectionCheckResult(
            "BigQuery Sandbox (mock)",
            "sql_dry_run",
            "Passed",
            details={"bytes_processed_estimate": 128},
        )

    def execute_readonly_sql(self, sql: str, max_rows: int = 100) -> ConnectionCheckResult:
        self.executed_queries.append(sql)
        return ConnectionCheckResult(
            "BigQuery Sandbox (mock)",
            "sql_execution",
            "Passed",
            details={"job_id": "mock-job-1", "bytes_processed": 128, "row_count": 1, "rows": [{"ok": 1}]},
        )


class TestMQ3Day3Workflow(unittest.TestCase):
    def test_01_declared_tools_and_groups(self) -> None:
        decls = get_gemini_function_declarations()
        self.assertEqual(len(decls), 10)
        self.assertEqual(len(APPROVED_TOOL_SPECS), 10)
        groups = {d["group"] for d in decls}
        self.assertEqual(groups, {"Metadata", "SQL", "Execution", "Context", "Workflow"})

    def test_02_allowlist_and_argument_validation(self) -> None:
        dispatcher = ToolDispatcher(bigquery_client=_MockBigQueryClient())

        # Unknown tool rejected
        r1 = dispatcher.dispatch(ToolCallRequest(tool_name="delete_everything", args={}))
        self.assertEqual(r1.status, "Blocked")
        self.assertEqual(r1.error.error_class, "Input/structure")

        # Missing required arg rejected
        r2 = dispatcher.dispatch(ToolCallRequest(tool_name="discover_dataset_tables", args={}))
        self.assertEqual(r2.status, "Blocked")

        # Gemini attempting to inject authorisation flag in args is rejected
        r3 = dispatcher.dispatch(
            ToolCallRequest(
                tool_name="execute_readonly_sql",
                args={"sql": "SELECT 1", "dataset_id": "nova_retail", "authorised": True},
            )
        )
        self.assertEqual(r3.status, "Blocked")
        self.assertIn("Unexpected argument", r3.error.message)

        # Dataset scope mismatch rejected
        r4 = dispatcher.dispatch(
            ToolCallRequest(
                tool_name="discover_dataset_tables",
                args={"dataset_id": "other_dataset"},
            ),
            active_dataset_id="nova_retail",
        )
        self.assertEqual(r4.status, "Blocked")

    def test_03_sql_separation_and_trusted_authorisation_gate(self) -> None:
        mock_bq = _MockBigQueryClient()
        sql = "SELECT 1 AS ok"

        # Default policy: allow_live_sql=False blocks execution even if python_sql_authorised=True
        default_disp = ToolDispatcher(bigquery_client=mock_bq)
        self.assertEqual(
            default_disp.dispatch(ToolCallRequest("validate_sql_policy", {"sql": "DROP TABLE orders"})).status,
            "Blocked",
        )
        dry = default_disp.dispatch(ToolCallRequest("dry_run_sql", {"sql": sql, "dataset_id": "nova_retail"}))
        self.assertEqual(dry.status, "Passed")
        self.assertFalse(dry.provenance.get("execution_performed"))

        blocked_default = default_disp.dispatch(
            ToolCallRequest("execute_readonly_sql", {"sql": sql, "dataset_id": "nova_retail"}),
            python_sql_authorised=True,
        )
        self.assertEqual(blocked_default.status, "Blocked")
        self.assertEqual(len(mock_bq.executed_queries), 0)

        # Even with allow_live_sql=True, must have BOTH python_sql_authorised=True AND prior dry_run_sql
        enabled_disp = ToolDispatcher(
            policy=WorkflowPolicyConfig(allow_live_sql=True),
            bigquery_client=mock_bq,
        )
        no_auth = enabled_disp.dispatch(
            ToolCallRequest("execute_readonly_sql", {"sql": sql, "dataset_id": "nova_retail"}),
            python_sql_authorised=False,
        )
        self.assertEqual(no_auth.status, "Blocked")

        no_dry_run = enabled_disp.dispatch(
            ToolCallRequest("execute_readonly_sql", {"sql": sql, "dataset_id": "nova_retail"}),
            python_sql_authorised=True,
        )
        self.assertEqual(no_dry_run.status, "Blocked")

        # Passes dry-run first, then executes mock only with trusted python_sql_authorised=True
        self.assertEqual(
            enabled_disp.dispatch(ToolCallRequest("dry_run_sql", {"sql": sql, "dataset_id": "nova_retail"})).status,
            "Passed",
        )
        ok_exec = enabled_disp.dispatch(
            ToolCallRequest("execute_readonly_sql", {"sql": sql, "dataset_id": "nova_retail", "max_rows": 10}),
            python_sql_authorised=True,
        )
        self.assertEqual(ok_exec.status, "Passed")
        self.assertEqual(mock_bq.executed_queries, [sql])

    def test_04_error_handling_bounded_retries_and_invalidation(self) -> None:
        cm = ContextManager()
        cm.create_session("s1", "nova_retail", domain_name="retail")
        wm = WorkflowManager(context_manager=cm)
        wm.create_workflow("wf-1", "nova_retail", session_ref="s1")

        # Temporary error retries exactly max_temp_retries=2 times then stops
        temp_err = ErrorRecord("Temporary", "P2", "Timeout", recoverable=True)
        self.assertEqual(wm.handle_error("wf-1", temp_err), "repeat")
        self.assertEqual(wm.handle_error("wf-1", temp_err), "repeat")
        self.assertEqual(wm.handle_error("wf-1", temp_err), "stop")

        # Input/structure rejected without blind retry
        bad_input = ErrorRecord("Input/structure", "P1", "Malformed JSON", recoverable=False)
        self.assertEqual(wm.handle_error("wf-1", bad_input), "stop")

        # Analytical control puts stage on Held
        ac_err = ErrorRecord("Analytical control", "P5", "DQF/RV missing", recoverable=False)
        self.assertEqual(wm.handle_error("wf-1", ac_err), "hold")
        self.assertEqual(wm.get_workflow("wf-1").stage_statuses["P5"], "Held")

        # Execution failure marks stage Failed and blocks downstream
        wm.create_workflow("wf-2", "nova_retail", session_ref="s1")
        exec_err = ErrorRecord("Execution", "P3", "Adapter crash", recoverable=False)
        self.assertEqual(wm.handle_error("wf-2", exec_err), "stop")
        s2 = wm.get_workflow("wf-2")
        self.assertEqual(s2.stage_statuses["P3"], "Failed")
        self.assertEqual(s2.stage_statuses["P4"], "Blocked")
        self.assertEqual(s2.stage_statuses["P5"], "Blocked")

        # Requirement change invalidates downstream via ContextManager
        sess = cm._require_session("s1")
        sess.latest_stage_outputs["P1"] = StageResult("P1", "Completed", "V5.1", "v1.1", "v1.0")
        sess.latest_stage_outputs["P2"] = StageResult("P2", "Completed", "v2.2", "v1.1", "v1.0")
        wm.create_workflow("wf-3", "nova_retail", session_ref="s1")
        self.assertEqual(
            wm.handle_error("wf-3", ErrorRecord("Input/structure", "P2", "KPI changed"), requirement_changed=True, affected_stage="P2"),
            "repeat",
        )
        self.assertIsNotNone(cm.get_stage_output("s1", "P1"))
        self.assertIsNone(cm.get_stage_output("s1", "P2"))

    def test_05_bounded_tool_loop_enforces_max_iterations(self) -> None:
        wm = WorkflowManager(policy=WorkflowPolicyConfig(max_tool_iterations=5))
        wm.create_workflow("wf-loop", "nova_retail")
        disp = ToolDispatcher(bigquery_client=_MockBigQueryClient(), decision_recorder=wm.record_decision)

        def infinite_proposer(_prev: list) -> ToolCallRequest:
            return ToolCallRequest("validate_sql_policy", {"sql": "SELECT 1"})

        results = wm.run_bounded_tool_loop("wf-loop", disp, infinite_proposer)
        self.assertEqual(len(results), 5)
        state = wm.get_workflow("wf-loop")
        self.assertEqual(state.tool_call_count, 5)
        self.assertEqual(state.recovery_history[-1]["action"], "stop")

    def test_06_orchestrator_integration_and_reuse(self) -> None:
        cm = ContextManager()
        wm = WorkflowManager(context_manager=cm)
        resp = run_enterprise_analytics(
            "Check workflow integration",
            "nova_retail",
            session_id="s-int",
            context_manager=cm,
            workflow_manager=wm,
            workflow_id="wf-int",
        )
        self.assertEqual(resp.overall_status, "Skipped")
        wf = wm.get_workflow("wf-int")
        self.assertEqual(wf.session_ref, "s-int")
        self.assertEqual(wf.final_status, "Skipped")
        self.assertEqual(wf.stage_statuses["P1"], "Skipped")
        self.assertIsNotNone(wf.finished_at)

        # Reuse returns None when stage is Skipped (must be Completed)
        self.assertIsNone(
            wm.check_reuse("wf-int", "P1", None, {"spec_version": "V5.1", "si_version": "v1.1", "schema_version": "v1.0"})
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
