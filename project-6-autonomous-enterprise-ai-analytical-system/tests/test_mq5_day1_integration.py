"""Offline unit and integration tests for MQ5 Day 1 — Stage 6 (zero live calls)."""

from __future__ import annotations

import ast
import os
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from connections.bigquery_client import BigQueryClient, DEFAULT_MAX_BYTES_BILLED
from connections.gemini_client import (
    DEFAULT_MODEL,
    assemble_domain_context_prompt,
    build_gemini_function_declarations,
    run_bounded_gemini_tool_loop,
)
from orchestration.tool_dispatcher import ToolDispatcher
from orchestration.workflow_manager import WorkflowManager
from orchestration.workflow_models import ToolCallRequest, WorkflowPolicyConfig
from projects.contracts import ConnectionCheckResult


class _FakeBQ:
    def __init__(self, project_id: str = "portfolio-2-enterprise-ai") -> None:
        self.project_id = project_id
        self.executed: list[str] = []

    def validate_sql_policy(self, sql: str) -> tuple[bool, str | None]:
        return BigQueryClient.validate_sql_policy(sql)

    def dry_run_sql(self, sql: str) -> ConnectionCheckResult:
        return ConnectionCheckResult("mock", "dry_run", "Passed", details={"bytes_processed_estimate": 100})

    def execute_readonly_sql(self, sql: str, max_rows: int = 100) -> ConnectionCheckResult:
        self.executed.append(sql)
        return ConnectionCheckResult("mock", "exec", "Passed", details={"rows": [{"ok": 1}]})


class TestMQ5Day1Integration(unittest.TestCase):
    def test_new06_env_overrides_and_safe_defaults(self) -> None:
        with mock.patch.dict(os.environ, {"APPROVED_PROJECT_IDS": "", "APPROVED_DATASET_IDS": " , "}, clear=False):
            cfg = WorkflowPolicyConfig()
            self.assertEqual(cfg.approved_project_ids, ("portfolio-2-enterprise-ai",))
            self.assertEqual(cfg.approved_dataset_ids, ("nova_retail",))

        with mock.patch.dict(
            os.environ,
            {"APPROVED_PROJECT_IDS": "proj-a, proj-b", "APPROVED_DATASET_IDS": "ds1, ds2"},
            clear=False,
        ):
            cfg2 = WorkflowPolicyConfig()
            self.assertEqual(cfg2.approved_project_ids, ("proj-a", "proj-b"))
            self.assertEqual(cfg2.approved_dataset_ids, ("ds1", "ds2"))

    def test_new12_bounded_cache_eviction_cross_project_and_a_b_a(self) -> None:
        bq = _FakeBQ("portfolio-2-enterprise-ai")
        policy = WorkflowPolicyConfig(
            allow_live_sql=True,
            approved_project_ids=("portfolio-2-enterprise-ai", "other-project"),
            approved_dataset_ids=("nova_retail",),
        )
        disp = ToolDispatcher(policy=policy, bigquery_client=bq, dry_run_cache_max_size=2)

        sql_a = "SELECT 1 AS a"
        sql_b = "SELECT 2 AS b"
        sql_c = "SELECT 3 AS c"

        # dry-run A -> dry-run B -> execute A (must succeed!)
        self.assertEqual(disp.dispatch(ToolCallRequest("dry_run_sql", {"sql": sql_a, "dataset_id": "nova_retail"})).status, "Passed")
        self.assertEqual(disp.dispatch(ToolCallRequest("dry_run_sql", {"sql": sql_b, "dataset_id": "nova_retail"})).status, "Passed")
        exec_a = disp.dispatch(
            ToolCallRequest("execute_readonly_sql", {"sql": sql_a, "dataset_id": "nova_retail"}),
            python_sql_authorised=True,
        )
        self.assertEqual(exec_a.status, "Passed")

        # Cross-project isolation: same dataset_id + SQL under different project_id must be BLOCKED
        cross = disp.dispatch(
            ToolCallRequest("execute_readonly_sql", {"sql": sql_a, "dataset_id": "nova_retail", "project_id": "other-project"}),
            python_sql_authorised=True,
        )
        self.assertEqual(cross.status, "Blocked")

        # Eviction: adding C evicts least-recently-used (B)
        self.assertEqual(disp.dispatch(ToolCallRequest("dry_run_sql", {"sql": sql_c, "dataset_id": "nova_retail"})).status, "Passed")
        exec_b = disp.dispatch(
            ToolCallRequest("execute_readonly_sql", {"sql": sql_b, "dataset_id": "nova_retail"}),
            python_sql_authorised=True,
        )
        self.assertEqual(exec_b.status, "Blocked")

    def test_m03_function_declarations_and_sdk_free_dispatcher(self) -> None:
        decls = build_gemini_function_declarations()
        self.assertEqual(len(decls), 10)
        self.assertTrue(all(hasattr(d, "name") and hasattr(d, "parameters") for d in decls))

        # AST check: tool_dispatcher.py must NOT import google.genai
        src = (ROOT / "orchestration" / "tool_dispatcher.py").read_text(encoding="utf-8")
        tree = ast.parse(src)
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    self.assertNotIn("genai", alias.name)
            elif isinstance(node, ast.ImportFrom):
                self.assertNotIn("genai", node.module or "")

    def test_new02_bounded_multi_turn_tool_loop_five_iteration_cap(self) -> None:
        policy = WorkflowPolicyConfig(max_tool_iterations=5)
        wm = WorkflowManager(policy=policy)
        wm.create_workflow("wf-d1", "nova_retail")
        disp = ToolDispatcher(policy=policy)

        def always_propose(_history):
            return ToolCallRequest("validate_sql_policy", {"sql": "SELECT 1"})

        out = run_bounded_gemini_tool_loop(wm, "wf-d1", always_propose, dispatcher=disp)
        self.assertEqual(len(out), 5)
        self.assertEqual(wm.get_workflow("wf-d1").tool_call_count, 5)

    def test_new03_domain_context_prompt_assembly_and_truncation(self) -> None:
        bundle = SimpleNamespace(
            domain_name="Nova Retail",
            documents=[SimpleNamespace(name="doc1.md", content="A" * 5000)],
        )
        prompt = assemble_domain_context_prompt(bundle)
        self.assertEqual(len(prompt), 4000)
        self.assertTrue(prompt.startswith("Domain Context: Nova Retail"))
        self.assertEqual(assemble_domain_context_prompt(None), "")

    def test_b05_offline_dataset_validation_fallback(self) -> None:
        client = BigQueryClient()
        res = client.validate_dataset_exists("nova_retail", allow_live=False)
        self.assertEqual(res.status, "Blocked")
        self.assertEqual(res.operation, "dataset_validation_offline")
        self.assertFalse(res.details["live_validation_performed"])

    def test_b03_b04_preserved(self) -> None:
        self.assertEqual(DEFAULT_MAX_BYTES_BILLED, 100 * 1024 * 1024)
        self.assertEqual(DEFAULT_MODEL, "gemini-3.5-flash-lite")


if __name__ == "__main__":
    unittest.main()
