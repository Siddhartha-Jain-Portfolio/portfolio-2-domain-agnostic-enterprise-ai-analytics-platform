"""Offline tests for P4 SQL handoff, usability statuses, Gemini summary grounding, and answer-first UI."""

from __future__ import annotations

import py_compile
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from connections.bigquery_client import BigQueryClient
from connections.gemini_client import GeminiClient
from engines.p4_engine import P4Engine
from projects.contracts import (
    AnalyticsRequest,
    AnalyticsResponse,
    ConnectionCheckResult,
    InterfaceStatus,
    StageResult,
    StepRecord,
    ValidationStateRecord,
)
from ui_formatter import compute_analytical_usability_status, format_analytics_response
from validation.post_p4_validator import validate_post_p4_output


class _FakeP4Interface:
    def get_status(self) -> InterfaceStatus:
        return InterfaceStatus("P4", "v1.0.7", "v1.0", "v1.0", True, ["validation"], [])

    def load_sources(self) -> dict:
        return {}

    def validate_step_record(self, record: StepRecord) -> list[str]:
        return record.validate()


class _FakeConnector:
    def __init__(self, rows: list[dict]) -> None:
        self._rows = rows

    def validate_sql_policy(self, sql: str) -> tuple[bool, str | None]:
        return BigQueryClient.validate_sql_policy(sql)

    def dry_run_sql(self, sql: str) -> ConnectionCheckResult:
        return ConnectionCheckResult("mock", "dry_run", "Passed", details={"bytes_processed_estimate": 512})

    def execute_readonly_sql(self, sql: str, max_rows: int = 100) -> ConnectionCheckResult:
        return ConnectionCheckResult(
            "mock",
            "exec",
            "Passed",
            details={
                "job_id": "job-123",
                "bytes_processed": 512,
                "bytes_billed": 10485760,
                "rows": self._rows,
            },
        )


class TestAnswerFirstIntegration(unittest.TestCase):
    def test_01_p4_completed_output_contains_sql_row_count_and_meta(self) -> None:
        sql = "SELECT product_name, SUM(line_net_total) AS total_sales FROM order_items GROUP BY product_name"
        rows = [{"product_name": "Keyboard", "total_sales": 1000.0}]
        p3 = StageResult(
            "P3",
            "Completed",
            output={"required_tables": ["order_items"], "required_columns": ["product_name", "line_net_total"]},
        )
        p4 = P4Engine(_FakeConnector(rows), interface=_FakeP4Interface())  # type: ignore[arg-type]
        res = p4.run(p3, workflow_id="wf1", run_id="r1", sql=sql, allow_execution=True)

        self.assertEqual(res.execution_status, "Completed")
        self.assertEqual(res.output["sql"], sql)
        self.assertEqual(res.output["rows"], rows)
        self.assertEqual(res.output["row_count"], 1)
        self.assertEqual(res.output["job_id"], "job-123")
        self.assertEqual(res.output["bytes_processed"], 512)
        self.assertEqual(res.output["bytes_billed"], 10485760)
        self.assertEqual(len(res.output["step_records"]), 1)

        # Confirm SQL actually reaches post_p4_validator on Completed P4 run
        p1 = StageResult("P1", "Completed", output={"requirement_id": "REQ-1"})
        p2 = StageResult("P2", "Completed", output={})
        val_res = validate_post_p4_output(p1, p2, p3, res)
        self.assertTrue(any("order_items" in o.summary for o in val_res.observations))

    def test_02_ui_formatter_exposes_execution_meta_and_usability_statuses(self) -> None:
        req = AnalyticsRequest("Sales?", "nova_retail")
        resp_zero = AnalyticsResponse(
            request=req,
            overall_status="Held",
            stage_results={
                "P4": StageResult(
                    "P4",
                    "Completed",
                    output={
                        "sql": "SELECT 1 WHERE 1=0",
                        "rows": [],
                        "row_count": 0,
                        "job_id": "j-zero",
                        "bytes_processed": 10,
                        "bytes_billed": 0,
                    },
                )
            },
        )
        view_zero = format_analytics_response(resp_zero)
        self.assertEqual(view_zero["usability"]["status"], "ANSWERED_ZERO_ROWS")
        self.assertEqual(view_zero["executed_sql"], "SELECT 1 WHERE 1=0")
        self.assertEqual(view_zero["execution_meta"]["job_id"], "j-zero")
        self.assertEqual(view_zero["execution_meta"]["row_count"], 0)

        # Missing execution (Held) is BLOCKED_OR_FAILED, NOT ANSWERED_ZERO_ROWS
        resp_held = AnalyticsResponse(
            request=req,
            overall_status="Held",
            stage_results={"P4": StageResult("P4", "Held", output={"rows": []})},
        )
        self.assertEqual(compute_analytical_usability_status(resp_held)["status"], "BLOCKED_OR_FAILED")

    def test_03_gemini_summary_prompt_grounding_and_p5_boundary(self) -> None:
        client = GeminiClient()
        fake_genai = MagicMock()
        fake_genai.models.generate_content.return_value = SimpleNamespace(text="**Answer**\nSales were 100.")
        client._client = fake_genai

        out = client.summarize_analytical_result(
            "What were sales?",
            "SELECT SUM(line_net_total) AS sales FROM order_items",
            [{"sales": 100}],
            "HELD_UNRESOLVED (Confidence: Unavailable)",
        )
        self.assertIn("Sales were 100", out)
        sent_prompt = fake_genai.models.generate_content.call_args.kwargs["contents"]
        self.assertIn("Key Observations", sent_prompt)
        self.assertIn("Suggested Follow-Up Questions", sent_prompt)
        self.assertIn("NEVER call it profit", sent_prompt)
        self.assertIn("Do NOT assign DQF/RV counts", sent_prompt)
        self.assertIn("HELD_UNRESOLVED", sent_prompt)

    def test_04_app_py_answer_first_layout_and_expanders(self) -> None:
        app_path = ROOT / "app.py"
        py_compile.compile(str(app_path), doraise=True)
        src = app_path.read_text(encoding="utf-8")
        self.assertIn("Ask Analytics", src)
        self.assertIn("Technical & Governance", src)
        self.assertIn("Executed Read-Only SQL", src)
        self.assertIn("Layer 1 — Deterministic Ad-Hoc Checks", src)
        self.assertNotIn("Formal P5 Governance (Benchmark / MQ2)", src)
        self.assertNotIn("DQF Count", src)
        self.assertNotIn("RV Count", src)
        self.assertNotIn("Confidence Score", src)
        self.assertNotIn("Stage Results (P1–P5)", src)
        self.assertIn("ANSWERED_ZERO_ROWS", src)
        self.assertIn("ANSWERED_WITH_CONCERNS", src)
        self.assertIn("BLOCKED_OR_FAILED", src)
        self.assertNotIn("use_container_width", src)


if __name__ == "__main__":
    unittest.main()
