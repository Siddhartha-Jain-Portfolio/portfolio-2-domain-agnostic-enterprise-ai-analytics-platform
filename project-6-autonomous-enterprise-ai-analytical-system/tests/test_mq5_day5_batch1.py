"""Offline unit tests for MQ5 Day 5 Batch 1 (zero live Gemini or BigQuery calls)."""

from __future__ import annotations

import py_compile
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from connections.gemini_client import GeminiClient, assemble_domain_context_prompt
from connections.llm_client import LLMClientProtocol
from engines.p1_engine import P1Engine
from engines.p3_engine import P3Engine
from projects.contracts import AnalyticsRequest, AnalyticsResponse, InterfaceStatus, StageResult
from projects.domain_context import DomainContextBundle
from ui_formatter import format_analytics_response


class _FakeInterface:
    def __init__(self, project: str, schema: dict | None = None) -> None:
        self.project = project
        self.schema = schema

    def get_status(self) -> InterfaceStatus:
        return InterfaceStatus(self.project, "v1.0", "v1.0", "v1.0", True, ["validation"], [])

    def load_sources(self) -> dict:
        return {"schema": self.schema} if self.schema is not None else {}

    def validate_instance(self, _inst: dict) -> list[str]:
        return []


class TestMQ5Day5Batch1(unittest.TestCase):
    def test_gemini_client_satisfies_llm_protocol_and_handles_errors(self) -> None:
        client = GeminiClient()
        self.assertIsInstance(client, LLMClientProtocol)

        # Missing API key raises RuntimeError clearly
        client._client = None
        with self.assertRaises(RuntimeError):
            client.generate_json("sys", "usr")

        # Invalid JSON raises ValueError
        fake_bad_json = SimpleNamespace(models=SimpleNamespace(generate_content=lambda **kw: SimpleNamespace(text="not json")))
        client._client = fake_bad_json  # type: ignore[assignment]
        with self.assertRaises(ValueError):
            client.generate_json("sys", "usr")

        # Non-dict JSON raises ValueError
        fake_list = SimpleNamespace(models=SimpleNamespace(generate_content=lambda **kw: SimpleNamespace(text="[1, 2]")))
        client._client = fake_list  # type: ignore[assignment]
        with self.assertRaises(ValueError):
            client.generate_json("sys", "usr")

        # Valid dict JSON succeeds
        fake_ok = SimpleNamespace(models=SimpleNamespace(generate_content=lambda **kw: SimpleNamespace(text='{"requirement_id": "R1"}')))
        client._client = fake_ok  # type: ignore[assignment]
        self.assertEqual(client.generate_json("sys", "usr"), {"requirement_id": "R1"})

    def test_p1_prompt_includes_bounded_domain_context(self) -> None:
        captured: dict[str, str] = {}

        class _CapLLM:
            def generate_json(self, sys_p: str, usr_p: str) -> dict:
                captured["sys"] = sys_p
                captured["usr"] = usr_p
                return {"requirement_id": "R1"}

        bundle = SimpleNamespace(
            domain_name="Nova Retail",
            documents={"schema.md": SimpleNamespace(name="schema.md", content="orders.order_status")},
        )
        p1_schema = {"type": "object", "required": ["artifact_identity", "business_problem_blueprint"], "additionalProperties": False}
        p1 = P1Engine(llm_client=_CapLLM(), interface=_FakeInterface("P1", schema=p1_schema))  # type: ignore[arg-type]
        res = p1.run("Sales in West?", domain_bundle=bundle)  # type: ignore[arg-type]
        self.assertEqual(res.execution_status, "Completed")
        self.assertIn("MANDATORY JSON SCHEMA", captured["sys"])
        self.assertIn("artifact_identity", captured["sys"])
        self.assertIn("business_problem_blueprint", captured["sys"])
        self.assertIn("Nova Retail", captured["usr"])

    def test_p3_prompt_includes_actual_p1_p2_content(self) -> None:
        captured: dict[str, str] = {}

        class _CapLLM:
            def generate_json(self, sys_p: str, usr_p: str) -> dict:
                captured["sys"] = sys_p
                captured["usr"] = usr_p
                return {"sql": "SELECT 1"}

        p1 = StageResult("P1", "Completed", output={"requirement_id": "R99", "topic": "west_sales"})
        p2 = StageResult("P2", "Completed", output={"discovered_tables": ["orders", "stores"]})
        p3_schema = {"type": "object", "required": ["execution_spec"], "additionalProperties": False}
        p3 = P3Engine(llm_client=_CapLLM(), interface=_FakeInterface("P3", schema=p3_schema))  # type: ignore[arg-type]
        res = p3.run(p1, p2)
        self.assertEqual(res.execution_status, "Completed")
        self.assertIn("west_sales", captured["usr"])
        self.assertIn("orders", captured["usr"])
        self.assertIn("MANDATORY JSON SCHEMA", captured["sys"])
        self.assertIn("execution_spec", captured["sys"])
        self.assertIn("Do NOT generate or execute SQL", captured["sys"])

    def test_ui_formatter_exposes_question_sql_and_rows(self) -> None:
        resp = AnalyticsResponse(
            request=AnalyticsRequest(user_query="West sales?", dataset_id="nova_retail"),
            overall_status="Completed",
            stage_results={
                "P4": StageResult(
                    "P4",
                    "Completed",
                    output={"sql": "SELECT region FROM stores", "rows": [{"region": "West"}]},
                )
            },
        )
        view = format_analytics_response(resp)
        self.assertEqual(view["question"], "West sales?")
        self.assertEqual(view["executed_sql"], "SELECT region FROM stores")
        self.assertEqual(view["result_rows"], [{"region": "West"}])

        # validation_errors retained in stage view
        err_resp = AnalyticsResponse(
            request=AnalyticsRequest(user_query="Q", dataset_id="nova_retail"),
            overall_status="Failed",
            stage_results={"P1": StageResult("P1", "Failed", validation_errors=["missing artifact_identity"])},
        )
        err_view = format_analytics_response(err_resp)
        self.assertEqual(err_view["stages"][0]["validation_error_count"], 1)
        self.assertEqual(err_view["stages"][0]["validation_errors"], ["missing artifact_identity"])

    def test_app_py_defaults_live_mode_false_and_compiles(self) -> None:
        src = (ROOT / "app.py").read_text(encoding="utf-8")
        self.assertIn("value=False", src)
        self.assertIn("post_p4_validator=None", src)
        self.assertIn("run_ad_hoc_checks", src)
        py_compile.compile(str(ROOT / "app.py"), doraise=True)

    def test_real_domain_context_bundle_dict_handling_and_limit(self) -> None:
        real_bundle = DomainContextBundle(
            domain_name="Nova Retail",
            folder_path=ROOT,
            documents={
                "Nova_Retail_Database_Schema.md": "orders.order_status is the real column name. " + ("X" * 5000),
            },
        )
        prompt = assemble_domain_context_prompt(real_bundle, max_chars=4000)
        self.assertIn("[Nova_Retail_Database_Schema.md]", prompt)
        self.assertIn("orders.order_status is the real column name.", prompt)
        self.assertEqual(len(prompt), 4000)


if __name__ == "__main__":
    unittest.main()
