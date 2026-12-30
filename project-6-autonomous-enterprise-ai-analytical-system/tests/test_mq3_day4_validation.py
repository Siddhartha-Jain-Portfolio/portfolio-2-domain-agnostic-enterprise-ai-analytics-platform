"""Dedicated MQ3 Day 4 offline validation suite (Groups 1-3, M-01/M-02/M-03 checks)."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from context.context_manager import ContextManager
from orchestration.orchestrator import run_enterprise_analytics
from orchestration.tool_dispatcher import (
    ToolDispatcher,
    get_gemini_function_declarations,
)
from orchestration.workflow_manager import WorkflowManager
from orchestration.workflow_models import ToolCallRequest, WorkflowPolicyConfig
from projects.contracts import ConnectionCheckResult, ErrorRecord, StageResult


class _MockBigQueryClient:
    """Offline mock BigQueryClient for Day 4 validation (zero live calls)."""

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
        return ConnectionCheckResult(
            service="BigQuery Sandbox (mock)",
            operation="sql_dry_run",
            status="Passed",
            details={"bytes_processed_estimate": 256},
        )

    def execute_readonly_sql(self, sql: str, max_rows: int = 100) -> ConnectionCheckResult:
        raise AssertionError("Live/mock SQL execution must not be reached when authorisation is denied.")


class TestMQ3Day4Validation(unittest.TestCase):
    def test_group1_workflow_state_transitions_and_m01_early_return(self) -> None:
        cm = ContextManager()
        cm.create_session("s-d4", "nova_retail", domain_name="retail")
        wm = WorkflowManager(context_manager=cm)
        initial = wm.create_workflow("wf-d4", "nova_retail", session_ref="s-d4")

        self.assertEqual(initial.final_status, None)
        self.assertEqual(initial.stage_statuses["P1"], "Not Started")

        # Valid transitions recorded in recovery_history
        wm.transition_stage("wf-d4", "P1", "In Progress", reason="Started P1")
        wm.transition_stage("wf-d4", "P1", "Completed", reason="P1 contract validated")
        self.assertEqual(wm.get_workflow("wf-d4").stage_statuses["P1"], "Completed")
        self.assertEqual(len(wm.get_workflow("wf-d4").recovery_history), 2)

        # Invalid transition rejected
        with self.assertRaises(ValueError):
            wm.transition_stage("wf-d4", "P1", "Not Started")

        # Non-terminal finalize rejected
        with self.assertRaises(ValueError):
            wm.finalize_workflow("wf-d4", "In Progress")

        # Reuse rejected on mismatched domain or non-Completed status
        sess = cm._require_session("s-d4")
        sess.latest_stage_outputs["P1"] = StageResult("P1", "Completed", "V5.1", "v1.1", "v1.0")
        self.assertIsNone(
            wm.check_reuse("wf-d4", "P1", "other_domain", {"spec_version": "V5.1", "si_version": "v1.1", "schema_version": "v1.0"})
        )
        self.assertIsNotNone(
            wm.check_reuse("wf-d4", "P1", "retail", {"spec_version": "V5.1", "si_version": "v1.1", "schema_version": "v1.0"})
        )

        # M-01 verification: invalid request early return occurs before workflow creation
        resp = run_enterprise_analytics(
            "",
            "nova_retail",
            workflow_manager=wm,
            workflow_id="wf-early-return",
        )
        self.assertEqual(resp.overall_status, "Failed")
        self.assertFalse(wm.has_workflow("wf-early-return"))

    def test_group2_secondary_tool_handlers_and_m03_descriptor_check(self) -> None:
        # M-03: verify declarations are dict descriptors (not SDK FunctionDeclaration instances)
        decls = get_gemini_function_declarations()
        self.assertEqual(len(decls), 10)
        self.assertTrue(all(isinstance(d, dict) for d in decls))

        cm = ContextManager()
        cm.create_session("s-tools", "nova_retail", domain_name="retail")
        sess = cm._require_session("s-tools")
        sess.latest_stage_outputs["P1"] = StageResult("P1", "Completed", "V5.1", "v1.1", "v1.0")

        wm = WorkflowManager(context_manager=cm)
        wm.create_workflow("wf-tools", "nova_retail", session_ref="s-tools")
        disp = ToolDispatcher(
            bigquery_client=_MockBigQueryClient(),
            context_manager=cm,
            decision_recorder=wm.record_decision,
        )

        # 1. check_dataset_access
        r_access = disp.dispatch(
            ToolCallRequest("check_dataset_access", {"project_id": "portfolio-2-enterprise-ai", "dataset_id": "nova_retail"}),
            active_dataset_id="nova_retail",
        )
        self.assertEqual(r_access.status, "Passed")

        # 2. get_reusable_stage_output
        r_reuse = disp.dispatch(
            ToolCallRequest(
                "get_reusable_stage_output",
                {
                    "session_id": "s-tools",
                    "stage": "P1",
                    "dataset_id": "nova_retail",
                    "domain_name": "retail",
                    "expected_versions": {"spec_version": "V5.1", "si_version": "v1.1", "schema_version": "v1.0"},
                },
            ),
            active_dataset_id="nova_retail",
        )
        self.assertEqual(r_reuse.status, "Passed")
        self.assertIsNotNone(r_reuse.result)

        # 3. apply_follow_up (changed_requirement invalidates downstream)
        r_fu = disp.dispatch(
            ToolCallRequest(
                "apply_follow_up",
                {"session_id": "s-tools", "follow_up_type": "changed_requirement", "affected_stage": "P1", "reason": "KPI updated"},
            )
        )
        self.assertEqual(r_fu.status, "Passed")
        self.assertIn("P1", r_fu.result)
        self.assertIsNone(cm.get_stage_output("s-tools", "P1"))

        # 4. switch_dataset_or_domain (prepare-before-mutate with temporary domain folder)
        with tempfile.TemporaryDirectory() as tmpdir:
            (Path(tmpdir) / "domain_notes.md").write_text("# Test Domain\n", encoding="utf-8")
            r_switch = disp.dispatch(
                ToolCallRequest(
                    "switch_dataset_or_domain",
                    {"session_id": "s-tools", "dataset_id": "nova_retail", "domain_folder": tmpdir, "domain_name": "retail_v2"},
                ),
                active_dataset_id="nova_retail",
            )
            self.assertEqual(r_switch.status, "Passed")
            self.assertEqual(cm.get_session("s-tools").active_domain_name, "retail_v2")

        # 5. run_stage_validation (payload=None -> Skipped, upstream_engine_executed=False)
        r_val = disp.dispatch(ToolCallRequest("run_stage_validation", {"stage": "P1"}))
        self.assertEqual(r_val.status, "Passed")
        self.assertEqual(r_val.result.execution_status, "Skipped")
        self.assertFalse(r_val.provenance.get("upstream_engine_executed"))

        # 6. record_workflow_decision
        r_dec = disp.dispatch(
            ToolCallRequest(
                "record_workflow_decision",
                {"workflow_id": "wf-tools", "stage": "P1", "action": "pause", "reason": "Awaiting confirmation"},
            )
        )
        self.assertEqual(r_dec.status, "Passed")
        self.assertEqual(wm.get_workflow("wf-tools").recovery_history[-1]["action"], "pause")

    def test_group2_tool_loop_exits_none_hold_and_stop(self) -> None:
        wm = WorkflowManager(policy=WorkflowPolicyConfig(max_tool_iterations=5))
        disp = ToolDispatcher(bigquery_client=_MockBigQueryClient(), decision_recorder=wm.record_decision)

        # Exit on proposal is None (proceed)
        wm.create_workflow("wf-exit-none", "nova_retail")
        calls_none = iter([ToolCallRequest("validate_sql_policy", {"sql": "SELECT 1"}), None])
        res_none = wm.run_bounded_tool_loop("wf-exit-none", disp, lambda _r: next(calls_none))
        self.assertEqual(len(res_none), 1)
        self.assertEqual(wm.get_workflow("wf-exit-none").recovery_history[-1]["action"], "proceed")

        # Exit on stop (unknown tool -> Input/structure error -> stop)
        wm.create_workflow("wf-exit-stop", "nova_retail")
        res_stop = wm.run_bounded_tool_loop("wf-exit-stop", disp, lambda _r: ToolCallRequest("unknown_tool", {}))
        self.assertEqual(len(res_stop), 1)
        self.assertEqual(res_stop[0].status, "Blocked")
        self.assertEqual(wm.get_workflow("wf-exit-stop").recovery_history[-1]["action"], "stop")

        # Exit on hold (Analytical control error)
        class _HoldDispatcher:
            def dispatch(self, req: ToolCallRequest, **_kwargs):  # type: ignore[no-untyped-def]
                from orchestration.workflow_models import ToolCallResponse

                return ToolCallResponse(
                    tool_name=req.tool_name,
                    status="Failed",
                    error=ErrorRecord("Analytical control", "P5", "DQF/RV missing", recoverable=False),
                )

        wm.create_workflow("wf-exit-hold", "nova_retail")
        res_hold = wm.run_bounded_tool_loop(
            "wf-exit-hold",
            _HoldDispatcher(),  # type: ignore[arg-type]
            lambda _r: ToolCallRequest("run_stage_validation", {"stage": "P5"}),
        )
        self.assertEqual(len(res_hold), 1)
        self.assertEqual(wm.get_workflow("wf-exit-hold").stage_statuses["P5"], "Held")
        self.assertEqual(wm.get_workflow("wf-exit-hold").recovery_history[-1]["action"], "hold")

    def test_group3_recovery_cannot_bypass_sql_permissions(self) -> None:
        mock_bq = _MockBigQueryClient()
        disp = ToolDispatcher(bigquery_client=mock_bq)
        wm = WorkflowManager()
        wm.create_workflow("wf-sec", "nova_retail")

        blocked = disp.dispatch(
            ToolCallRequest("execute_readonly_sql", {"sql": "SELECT 1", "dataset_id": "nova_retail"}),
            python_sql_authorised=True,
        )
        self.assertEqual(blocked.status, "Blocked")
        action = wm.handle_error("wf-sec", blocked.error)  # type: ignore[arg-type]
        self.assertEqual(action, "stop")
        self.assertEqual(wm.get_workflow("wf-sec").retry_counts, {})


if __name__ == "__main__":
    unittest.main(verbosity=2)
