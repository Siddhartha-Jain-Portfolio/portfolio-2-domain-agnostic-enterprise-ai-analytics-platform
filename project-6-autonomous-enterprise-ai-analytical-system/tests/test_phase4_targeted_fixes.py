"""Offline verification tests for Phase 4 Targeted Retrieval and Analytical Grain Corrections."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
ENTERPRISE_DIR = PROJECT_ROOT.parent / "02 Enterprise Documents (Nova Retail)"

if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from context.business_rule_retriever import load_structured_rules_from_json, retrieve_business_rules
from engines.p4_engine import P4Engine
from projects.contracts import StageResult
from projects.domain_context import load_domain_context
from validation.rule_alignment import StructuredRule, check_sql_rule_alignment


class _DummyConnector:
    project_id = "portfolio-2-enterprise-ai"
    dataset_id = "nova_retail"

    def validate_sql_policy(self, sql: str) -> tuple[bool, str]:
        return True, "ok"


class _CapturingLLM:
    def __init__(self) -> None:
        self.sys_prompts: list[str] = []

    def generate_json(self, system_prompt: str, user_prompt: str) -> dict:
        self.sys_prompts.append(system_prompt)
        return {"sql": "SELECT product_id, SUM(available_stock) AS total_available_stock FROM inventory GROUP BY product_id"}


class TestPhase4TargetedFixes(unittest.TestCase):
    def test_mandatory_rule_contract_preserved_and_reported(self) -> None:
        bundle = load_domain_context(ENTERPRISE_DIR, domain_name="Nova Retail")
        pkg = retrieve_business_rules(
            "What was the total number of fulfilled orders in the first half of 2025?",
            bundle,
            max_chars=4000,
        )
        # Existing contract retains rule_id mandatory rules and explicitly reports any omissions
        self.assertTrue(pkg.selected_chunks)
        self.assertIn("Asia/Kolkata", pkg.conventions_text)
        self.assertFalse(pkg.retrieval_complete)
        self.assertTrue(pkg.omitted_mandatory_refs)

    def test_safeguard_c_still_blocks_rule_aligned_on_omissions(self) -> None:
        raw = load_structured_rules_from_json(ENTERPRISE_DIR / "structured" / "nova_retail_business_rules_structured.json")
        rules = [StructuredRule.from_dict(r) for r in raw]
        sql = (
            "SELECT (SUM(oi.line_net_total) - SUM(oi.quantity * p.unit_cost)) / SUM(oi.line_net_total) * 100 "
            "FROM orders o JOIN order_items oi ON o.order_id = oi.order_id "
            "JOIN products p ON oi.product_id = p.product_id "
            "WHERE o.order_status = 'FULFILLED' AND DATE(o.order_timestamp, 'Asia/Kolkata') >= '2025-01-01'"
        )
        rep = check_sql_rule_alignment(
            "Calculate KPI-FIN-01",
            sql,
            rules,
            retrieval_complete=False,
            omitted_mandatory_refs=["BR-SALES-04"],
        )
        self.assertEqual(rep.overall_state, "RULE_UNVERIFIED")

    def test_p4_prompt_enforces_requested_analytical_grain(self) -> None:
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
            output={
                "dataset_id": "nova_retail",
                "columns_by_table": {
                    "inventory": [
                        {"column_name": "product_id", "data_type": "STRING"},
                        {"column_name": "available_stock", "data_type": "INT64"},
                    ]
                },
            },
        )
        p3_res = StageResult(
            stage="P3",
            execution_status="Completed",
            spec_version="1.0",
            si_version="1.0",
            schema_version="1.0",
            sources_loaded=True,
            validation_performed=True,
            output={"requirement": {"requirement_text": "Current inventory quantity by product"}},
        )
        res = engine.run(
            p3_res,
            p2_result=p2_res,
            workflow_id="wf-p4-grain",
            run_id="run-1",
            allow_execution=False,
        )
        self.assertEqual(len(llm.sys_prompts), 1)
        self.assertIn("exact requested analytical grain", llm.sys_prompts[0])
        self.assertIn("GROUP BY only the requested dimension(s)", llm.sys_prompts[0])


if __name__ == "__main__":
    unittest.main()
