"""Offline unit tests for P4 SQL generation (zero live Gemini or BigQuery calls)."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from connections.bigquery_client import BigQueryClient
from engines.p4_engine import P4Engine
from projects.contracts import ConnectionCheckResult, InterfaceStatus, StageResult, StepRecord
from projects.domain_context import DomainContextBundle


class _FakeP4Interface:
    def get_status(self) -> InterfaceStatus:
        return InterfaceStatus("P4", "v1.0.7", "v1.0", "v1.0", True, ["validation"], [])

    def load_sources(self) -> dict[str, Any]:
        return {}

    def validate_step_record(self, record: StepRecord) -> list[str]:
        return record.validate()


class _FakeConnector:
    def __init__(self) -> None:
        self.project_id = "portfolio-2-enterprise-ai"
        self.dataset_id = "nova_retail"
        self.executed: list[str] = []

    def validate_sql_policy(self, sql: str) -> tuple[bool, str | None]:
        return BigQueryClient.validate_sql_policy(sql)

    def dry_run_sql(self, sql: str) -> ConnectionCheckResult:
        return ConnectionCheckResult("mock", "dry_run", "Passed", details={"bytes_processed_estimate": 128})

    def execute_readonly_sql(self, sql: str, max_rows: int = 100) -> ConnectionCheckResult:
        self.executed.append(sql)
        return ConnectionCheckResult(
            "mock",
            "exec",
            "Passed",
            details={"job_id": "j-p4-1", "bytes_processed": 128, "bytes_billed": 0, "rows": [{"n": 9}]},
        )


class _FakeLLM:
    def __init__(self, response: Any = None, exc: Exception | None = None) -> None:
        self.response = response
        self.exc = exc
        self.last_prompt: str = ""

    def generate_json(self, sys_p: str, usr_p: str) -> Any:
        self.last_prompt = usr_p
        if self.exc is not None:
            raise self.exc
        return self.response


class TestP4SQLGeneration(unittest.TestCase):
    def setUp(self) -> None:
        self.p3_plan = StageResult("P3", "Completed", output={"objectives": [{"objective_text": "Count stores"}]})
        self.p2_meta = StageResult("P2", "Completed", output={"dataset_id": "nova_retail", "discovered_tables": ["stores"]})
        self.bundle = DomainContextBundle(
            domain_name="Nova Retail",
            folder_path=ROOT,
            documents={"Nova_Retail_Database_Schema.md": "stores.region uses mixed-case North/South/East/West"},
        )

    def test_generates_sql_from_p3_p2_and_context_and_respects_exec_gate(self) -> None:
        conn = _FakeConnector()
        llm = _FakeLLM({"sql": "SELECT COUNT(*) AS n FROM stores"})
        p4 = P4Engine(conn, interface=_FakeP4Interface(), llm_client=llm)  # type: ignore[arg-type]

        # allow_execution=False -> dry-run ok, NO execution
        r_hold = p4.run(self.p3_plan, workflow_id="w1", run_id="r1", p2_result=self.p2_meta, domain_bundle=self.bundle)
        self.assertEqual(conn.executed, [])
        self.assertIn("stores.region uses mixed-case", llm.last_prompt)
        self.assertIn("Count stores", llm.last_prompt)
        self.assertEqual(r_hold.execution_status, "Held")

        # allow_execution=True -> executes generated SQL
        r_ok = p4.run(
            self.p3_plan,
            workflow_id="w1",
            run_id="r2",
            allow_execution=True,
            p2_result=self.p2_meta,
            domain_bundle=self.bundle,
        )
        self.assertEqual(r_ok.execution_status, "Completed")
        self.assertEqual(len(conn.executed), 1)

    def test_unsafe_generated_sql_blocked_by_policy(self) -> None:
        conn = _FakeConnector()
        p4 = P4Engine(conn, interface=_FakeP4Interface(), llm_client=_FakeLLM({"sql": "DROP TABLE stores"}))  # type: ignore[arg-type]
        res = p4.run(self.p3_plan, workflow_id="w1", run_id="r1", allow_execution=True)
        self.assertEqual(res.execution_status, "Failed")
        self.assertEqual(conn.executed, [])

    def test_invalid_llm_output_and_exception_fail_cleanly(self) -> None:
        conn = _FakeConnector()
        for bad in (["not-dict"], {}, {"sql": "  "}):
            p4 = P4Engine(conn, interface=_FakeP4Interface(), llm_client=_FakeLLM(bad))  # type: ignore[arg-type]
            self.assertEqual(p4.run(self.p3_plan, workflow_id="w1", run_id="r1").execution_status, "Failed")
        p4_exc = P4Engine(conn, interface=_FakeP4Interface(), llm_client=_FakeLLM(exc=RuntimeError("boom")))  # type: ignore[arg-type]
        self.assertEqual(p4_exc.run(self.p3_plan, workflow_id="w1", run_id="r1").execution_status, "Failed")

    def test_missing_llm_holds_and_explicit_sql_bypasses_llm(self) -> None:
        conn = _FakeConnector()
        p4_no_llm = P4Engine(conn, interface=_FakeP4Interface())  # type: ignore[arg-type]
        self.assertEqual(p4_no_llm.run(self.p3_plan, workflow_id="w1", run_id="r1").execution_status, "Held")

        llm = _FakeLLM(exc=RuntimeError("should not be called"))
        p4_exp = P4Engine(conn, interface=_FakeP4Interface(), llm_client=llm)  # type: ignore[arg-type]
        res = p4_exp.run(self.p3_plan, workflow_id="w1", run_id="r1", sql="SELECT 1", allow_execution=True)
        self.assertEqual(res.execution_status, "Completed")

    def test_bigquery_discover_metadata_returns_columns_by_table(self) -> None:
        from types import SimpleNamespace
        from unittest.mock import MagicMock

        client = BigQueryClient(project_id="portfolio-2-enterprise-ai", dataset_id="nova_retail")
        fake_bq = MagicMock()
        tables_result = [SimpleNamespace(table_name="orders", table_type="BASE TABLE")]
        cols_result = [
            SimpleNamespace(table_name="orders", column_name="order_id", data_type="STRING"),
            SimpleNamespace(table_name="orders", column_name="order_timestamp", data_type="TIMESTAMP"),
            SimpleNamespace(table_name="orders", column_name="order_status", data_type="STRING"),
        ]
        q1 = MagicMock()
        q1.result.return_value = tables_result
        q2 = MagicMock()
        q2.result.return_value = cols_result
        fake_bq.query.side_effect = [q1, q2]
        client._client = fake_bq  # type: ignore[assignment]

        res = client.discover_metadata()
        self.assertEqual(res.status, "Passed")
        self.assertEqual(res.details["table_count"], 1)
        self.assertEqual(res.details["column_count"], 3)
        self.assertEqual(res.details["tables"], [{"table_name": "orders", "table_type": "BASE TABLE"}])
        self.assertEqual(
            res.details["columns_by_table"],
            {
                "orders": [
                    {"column_name": "order_id", "data_type": "STRING"},
                    {"column_name": "order_timestamp", "data_type": "TIMESTAMP"},
                    {"column_name": "order_status", "data_type": "STRING"},
                ]
            },
        )
        # Ensure columns query actually requested table_name, column_name, data_type
        cols_sql = fake_bq.query.call_args_list[1][0][0]
        self.assertIn("table_name, column_name, data_type", cols_sql)
        self.assertIn("INFORMATION_SCHEMA.COLUMNS", cols_sql)

    def test_p2_carries_columns_by_table_and_passes_strict_schema(self) -> None:
        from engines.p2_engine import P2Engine

        class _MetaConnector:
            def discover_metadata(self) -> ConnectionCheckResult:
                return ConnectionCheckResult(
                    "mock",
                    "metadata_discovery",
                    "Passed",
                    details={
                        "table_count": 1,
                        "column_count": 2,
                        "tables": [{"table_name": "orders", "table_type": "BASE TABLE"}],
                        "columns_by_table": {
                            "orders": [
                                {"column_name": "order_timestamp", "data_type": "TIMESTAMP"},
                                {"column_name": "order_status", "data_type": "STRING"},
                            ]
                        },
                    },
                )

        p1_ok = StageResult(
            "P1",
            "Completed",
            output={"requirement_id": "REQ-1", "business_question": "Orders by date"},
        )
        p2 = P2Engine(_MetaConnector())  # type: ignore[arg-type]
        res = p2.run(p1_ok, dataset_id="nova_retail")
        self.assertEqual(res.execution_status, "Completed")
        self.assertEqual(res.validation_errors, [])
        self.assertEqual(res.output["selected_features"], [])
        self.assertEqual(res.output["project_3_handoff"]["required_columns"], [])
        self.assertIn("orders", res.output["columns_by_table"])
        self.assertEqual(
            res.output["columns_by_table"]["orders"][0]["column_name"],
            "order_timestamp",
        )

    def test_p4_prompt_retains_schema_even_when_domain_docs_exceed_4000_chars(self) -> None:
        conn = _FakeConnector()
        llm = _FakeLLM({"sql": "SELECT DATE(t1.order_timestamp, 'Asia/Kolkata') AS dt FROM `portfolio-2-enterprise-ai.nova_retail.orders` AS t1"})
        big_bundle = DomainContextBundle(
            domain_name="Nova Retail",
            folder_path=ROOT,
            documents={
                "01_RuleBook.md": "X" * 6000,
                "02_Schema.md": "orders.order_timestamp TIMESTAMP",
            },
        )
        p2_with_cols = StageResult(
            "P2",
            "Completed",
            output={
                "dataset_id": "nova_retail",
                "discovered_tables": ["orders"],
                "columns_by_table": {
                    "orders": [
                        {"column_name": "order_timestamp", "data_type": "TIMESTAMP"},
                        {"column_name": "order_status", "data_type": "STRING"},
                    ]
                },
            },
        )
        p4 = P4Engine(conn, interface=_FakeP4Interface(), llm_client=llm)  # type: ignore[arg-type]
        res = p4.run(
            self.p3_plan,
            workflow_id="w1",
            run_id="r1",
            allow_execution=True,
            p2_result=p2_with_cols,
            domain_bundle=big_bundle,
        )
        self.assertEqual(res.execution_status, "Completed")
        self.assertIn("SCHEMA_COLUMNS:", llm.last_prompt)
        self.assertIn("orders: order_timestamp (TIMESTAMP), order_status (STRING)", llm.last_prompt)

    def test_p4_rejects_nonexistent_and_miscased_columns_before_dry_run(self) -> None:
        conn = _FakeConnector()
        dry_calls: list[str] = []
        orig_dry = conn.dry_run_sql

        def _spy_dry(sql: str) -> ConnectionCheckResult:
            dry_calls.append(sql)
            return orig_dry(sql)

        conn.dry_run_sql = _spy_dry  # type: ignore[method-assign]
        p2_with_cols = StageResult(
            "P2",
            "Completed",
            output={
                "dataset_id": "nova_retail",
                "discovered_tables": ["orders"],
                "columns_by_table": {
                    "orders": [
                        {"column_name": "order_timestamp", "data_type": "TIMESTAMP"},
                        {"column_name": "order_status", "data_type": "STRING"},
                    ]
                },
            },
        )

        # Hallucinated column name (order_date) rejected BEFORE dry-run, SQL preserved in-memory
        bad_sql = "SELECT t1.order_date FROM `portfolio-2-enterprise-ai.nova_retail.orders` AS t1"
        p4_bad = P4Engine(conn, interface=_FakeP4Interface(), llm_client=_FakeLLM({"sql": bad_sql}))  # type: ignore[arg-type]
        r_bad = p4_bad.run(self.p3_plan, workflow_id="w1", run_id="r1", p2_result=p2_with_cols, allow_execution=True)
        self.assertEqual(r_bad.execution_status, "Failed")
        self.assertEqual(dry_calls, [])
        self.assertEqual(conn.executed, [])
        self.assertEqual(r_bad.output["sql"], bad_sql)
        self.assertTrue(any("order_date" in e for e in r_bad.validation_errors))

        # Casing mismatch rejected without silent renaming
        case_sql = "SELECT o.ORDER_STATUS FROM orders AS o"
        p4_case = P4Engine(conn, interface=_FakeP4Interface(), llm_client=_FakeLLM({"sql": case_sql}))  # type: ignore[arg-type]
        r_case = p4_case.run(self.p3_plan, workflow_id="w1", run_id="r2", p2_result=p2_with_cols, allow_execution=True)
        self.assertEqual(r_case.execution_status, "Failed")
        self.assertEqual(dry_calls, [])
        self.assertTrue(any("order_status" in e for e in r_case.validation_errors))

    def test_p4_dry_run_failure_preserves_sql_in_memory_only(self) -> None:
        conn = _FakeConnector()
        conn.dry_run_sql = lambda sql: ConnectionCheckResult(  # type: ignore[method-assign]
            "mock", "sql_dry_run", "Failed", error="400 Name bad_col not found"
        )
        failing_sql = "SELECT bad_col FROM orders"
        p4 = P4Engine(conn, interface=_FakeP4Interface(), llm_client=_FakeLLM({"sql": failing_sql}))  # type: ignore[arg-type]
        res = p4.run(self.p3_plan, workflow_id="w1", run_id="r1", allow_execution=True)
        self.assertEqual(res.execution_status, "Failed")
        self.assertEqual(res.output["sql"], failing_sql)
        self.assertEqual(conn.executed, [])


if __name__ == "__main__":
    unittest.main()
