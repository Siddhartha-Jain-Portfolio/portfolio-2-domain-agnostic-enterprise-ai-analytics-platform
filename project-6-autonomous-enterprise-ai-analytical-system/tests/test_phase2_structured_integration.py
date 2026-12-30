"""Offline verification tests for Phase 2 Structured Enterprise Knowledge Integration."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
ENTERPRISE_DIR = PROJECT_ROOT.parent / "02 Enterprise Documents (Nova Retail)"

if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from context.structured_knowledge import (
    format_relevant_conventions,
    format_relevant_schema_semantics,
    load_schema_semantics,
    load_structured_conventions,
)
from engines.p4_engine import P4Engine
from projects.contracts import StageResult
from projects.domain_context import DomainContextBundle, load_domain_context


class _DummyConnector:
    project_id = "portfolio-2-enterprise-ai"
    dataset_id = "nova_retail"

    def validate_sql_policy(self, sql: str) -> tuple[bool, str]:
        return True, "ok"


class _CapturingLLM:
    def __init__(self) -> None:
        self.calls: list[tuple[str, str]] = []

    def generate_json(self, system_prompt: str, user_prompt: str) -> dict:
        self.calls.append((system_prompt, user_prompt))
        return {"sql": "SELECT COUNT(*) AS cnt FROM orders WHERE order_status = 'FULFILLED'"}


class TestPhase2StructuredIntegration(unittest.TestCase):
    def test_loads_valid_conventions_and_schema_semantics(self) -> None:
        convs = load_structured_conventions(ENTERPRISE_DIR)
        sem = load_schema_semantics(ENTERPRISE_DIR)
        self.assertIsInstance(convs, dict)
        self.assertIsInstance(sem, dict)
        self.assertEqual(convs["enterprise_id"], "nova_retail")
        self.assertEqual(sem["enterprise_id"], "nova_retail")

    def test_missing_and_invalid_json_handled_safely(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tpath = Path(tmp)
            self.assertIsNone(load_structured_conventions(tpath))
            self.assertIsNone(load_schema_semantics(tpath))
            sdir = tpath / "structured"
            sdir.mkdir()
            (sdir / "enterprise_conventions.json").write_text("{invalid json", encoding="utf-8")
            (sdir / "schema_semantics.json").write_text("{invalid json", encoding="utf-8")
            self.assertIsNone(load_structured_conventions(tpath))
            self.assertIsNone(load_schema_semantics(tpath))

    def test_conventions_selection_and_pending_exclusion(self) -> None:
        convs = load_structured_conventions(ENTERPRISE_DIR)
        tz_block = format_relevant_conventions(convs, "What were monthly orders in H1 2025?")
        self.assertIn("Asia/Kolkata", tz_block)
        self.assertIn("Calendar Year", tz_block)
        # Pending CONV-DATE-03 must NEVER be emitted as approved
        self.assertNotIn("CONV-DATE-03", tz_block)

        curr_block = format_relevant_conventions(convs, "What is the total revenue?")
        self.assertIn("INR", curr_block)

        irrelevant = format_relevant_conventions(convs, "Who is the CEO?")
        self.assertEqual(irrelevant, "")

    def test_schema_semantics_p4_vs_p3_selection(self) -> None:
        sem = load_schema_semantics(ENTERPRISE_DIR)
        p4_orders = format_relevant_schema_semantics(sem, "How many fulfilled orders were placed?", stage="P4")
        self.assertIn("FULFILLED", p4_orders)
        self.assertIn("JOIN_RELATIONSHIPS:", p4_orders)
        self.assertIn("enforced=False", p4_orders)

        p4_inv = format_relevant_schema_semantics(sem, "What is current inventory stock?", stage="P4")
        self.assertIn("SNAPSHOT (current state only)", p4_inv)

        p3_inv = format_relevant_schema_semantics(sem, "What is current inventory stock?", stage="P3")
        self.assertIn("SNAPSHOT (current state only)", p3_inv)
        self.assertNotIn("JOIN_RELATIONSHIPS:", p3_inv)

    def test_p4_engine_injects_structured_knowledge_in_single_llm_call(self) -> None:
        bundle = load_domain_context(ENTERPRISE_DIR, domain_name="Nova Retail")
        llm = _CapturingLLM()
        engine = P4Engine(connector=_DummyConnector(), llm_client=llm)
        p2_res = StageResult(
            stage="P2",
            execution_status="Completed",
            spec_version="1.0",
            si_version="1.0",
            schema_version="1.0",
            sources_loaded=True,
            validation_performed=True,
            output={"dataset_id": "nova_retail", "columns_by_table": {"orders": [{"column_name": "order_id", "data_type": "STRING"}]}},
        )
        p3_res = StageResult(
            stage="P3",
            execution_status="Completed",
            spec_version="1.0",
            si_version="1.0",
            schema_version="1.0",
            sources_loaded=True,
            validation_performed=True,
            output={"requirement": {"requirement_text": "Count fulfilled orders in H1 2025"}},
        )
        engine.run(
            p3_res,
            p2_result=p2_res,
            domain_bundle=bundle,
            workflow_id="wf-phase2-test",
            run_id="run-1",
            allow_execution=False,
        )
        self.assertEqual(len(llm.calls), 1)
        _, usr_prompt = llm.calls[0]
        self.assertIn("STRUCTURED_ENTERPRISE_CONVENTIONS", usr_prompt)
        self.assertIn("Asia/Kolkata", usr_prompt)
        self.assertIn("SCHEMA_SEMANTICS", usr_prompt)
        self.assertIn("FULFILLED", usr_prompt)
        self.assertNotIn("CONV-DATE-03", usr_prompt)

    def test_domain_agnostic_empty_bundle_never_assumes_nova_retail(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            bundle = DomainContextBundle(domain_name="Synthetic", folder_path=Path(tmp), documents={})
            self.assertEqual(format_relevant_conventions(load_structured_conventions(bundle.folder_path), "revenue date"), "")
            self.assertEqual(format_relevant_schema_semantics(load_schema_semantics(bundle.folder_path), "orders"), "")


if __name__ == "__main__":
    unittest.main()
