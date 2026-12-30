"""12-scenario tests for dynamic analytical validation of NEW (non-B01-B10) business questions.

All fixtures are synthetic test cases, NOT Nova Retail findings.
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from engines.p5_engine import P5Engine
from projects.contracts import InterfaceStatus, StageResult, ValidationStateRecord
from validation.post_p4_validator import validate_post_p4_output


class _FakeP5Interface:
    def get_status(self) -> InterfaceStatus:
        return InterfaceStatus("P5", "v1.3", "v1.0", "v1.0", True, ["validation"], [])

    def load_sources(self) -> dict:
        return {}

    def validate_state_record(self, record: ValidationStateRecord) -> list[str]:
        return record.validate()


class TestB02DynamicValidation(unittest.TestCase):
    def setUp(self) -> None:
        self.p5 = P5Engine(interface=_FakeP5Interface())  # type: ignore[arg-type]
        self.p1 = StageResult("P1", "Completed", output={"requirement_id": "NEW-Q-901"})
        self.p2 = StageResult("P2", "Completed", output={"discovered_tables": ["orders", "customers"]})
        self.base_p3 = {
            "kpi_ref": "KPI-NEW-LOYALTY-REV",
            "required_tables": ["orders", "customers"],
            "required_columns": ["loyalty_tier", "net_rev"],
            "required_filters": ["order_status = 'FULFILLED'"],
            "required_joins": ["orders.customer_id = customers.customer_id"],
            "required_aggregations": ["GROUP BY loyalty_tier"],
            "expected_kpi_formula": "SUM(orders.net_amount)",
            "expected_metric_key": "net_rev",
            "expected_metric_value": 5000.0,
            "business_rule_ref": "BR-NEW-01",
            "mq2_check_ref": "CHK-NEW-01",
        }
        self.good_sql = (
            "SELECT c.loyalty_tier, SUM(orders.net_amount) AS net_rev "
            "FROM orders JOIN customers ON orders.customer_id = customers.customer_id "
            "WHERE order_status = 'FULFILLED' GROUP BY loyalty_tier"
        )

    def _run_p5(self, p3_out: dict, p4_out: dict, status: str = "Completed", **kw):
        p3 = StageResult("P3", "Completed", output=p3_out)
        p4 = StageResult("P4", status, output=p4_out)  # type: ignore[arg-type]
        val = validate_post_p4_output(self.p1, self.p2, p3, p4, **kw)
        p5_res = self.p5.run(
            p4,
            dqf_count=val.dqf_count,
            rv_count=val.rv_count,
            counted_findings=val.counted_findings,
            check_statuses=val.check_statuses,
            correction_status=val.correction_status,
            revalidation_completed=val.revalidation_completed,
        )
        return val, p5_res

    def test_01_correct_new_question_output(self) -> None:
        _, res = self._run_p5(self.base_p3, {"sql": self.good_sql, "rows": [{"loyalty_tier": "GOLD", "net_rev": 5000.0}]})
        self.assertEqual(res.output.release_state, "RELEASE_VERIFIED")
        self.assertEqual(res.output.confidence_score, 100.0)

    def test_02_missing_required_table_is_dqf(self) -> None:
        bad_sql = "SELECT loyalty_tier, SUM(orders.net_amount) AS net_rev FROM orders WHERE order_status = 'FULFILLED' GROUP BY loyalty_tier"
        val, _ = self._run_p5(self.base_p3, {"sql": bad_sql, "rows": [{"loyalty_tier": "GOLD", "net_rev": 5000.0}]})
        self.assertEqual(val.dqf_count, 1)

    def test_03_commented_out_filter_detected_as_rv(self) -> None:
        bad_sql = (
            "SELECT loyalty_tier, SUM(orders.net_amount) AS net_rev "
            "FROM orders JOIN customers ON orders.customer_id = customers.customer_id "
            "-- WHERE order_status = 'FULFILLED'\n"
            "GROUP BY loyalty_tier"
        )
        val, res = self._run_p5(self.base_p3, {"sql": bad_sql, "rows": [{"loyalty_tier": "GOLD", "net_rev": 5000.0}]})
        self.assertEqual(val.rv_count, 1)
        self.assertEqual(res.output.release_state, "HELD_BLOCKED")
        self.assertEqual(res.output.confidence_score, 75.0)

    def test_04_missing_join_detected_as_rv(self) -> None:
        bad_sql = (
            "SELECT loyalty_tier, SUM(orders.net_amount) AS net_rev "
            "FROM orders JOIN customers ON 1=1 "
            "WHERE order_status = 'FULFILLED' GROUP BY loyalty_tier"
        )
        val, _ = self._run_p5(self.base_p3, {"sql": bad_sql, "rows": [{"loyalty_tier": "GOLD", "net_rev": 5000.0}]})
        self.assertEqual(val.rv_count, 1)

    def test_05_missing_aggregation_detected_as_rv(self) -> None:
        bad_sql = (
            "SELECT loyalty_tier, SUM(orders.net_amount) AS net_rev "
            "FROM orders JOIN customers ON orders.customer_id = customers.customer_id "
            "WHERE order_status = 'FULFILLED'"
        )
        val, _ = self._run_p5(self.base_p3, {"sql": bad_sql, "rows": [{"loyalty_tier": "GOLD", "net_rev": 5000.0}]})
        self.assertEqual(val.rv_count, 1)

    def test_06_wrong_kpi_formula_detected_as_rv(self) -> None:
        bad_sql = self.good_sql.replace("SUM(orders.net_amount)", "AVG(orders.net_amount)")
        val, _ = self._run_p5(self.base_p3, {"sql": bad_sql, "rows": [{"loyalty_tier": "GOLD", "net_rev": 5000.0}]})
        self.assertEqual(val.rv_count, 1)

    def test_07_wrong_metric_value_detected_as_rv(self) -> None:
        val, res = self._run_p5(self.base_p3, {"sql": self.good_sql, "rows": [{"loyalty_tier": "GOLD", "net_rev": 9999.0}]})
        self.assertEqual(val.rv_count, 1)
        self.assertEqual(res.output.confidence_score, 75.0)

    def test_08_valid_empty_result_with_known_schema(self) -> None:
        p3 = dict(self.base_p3)
        p3.pop("expected_metric_key")
        p3.pop("expected_metric_value")
        _, res = self._run_p5(p3, {"sql": self.good_sql, "rows": [], "output_schema": ["loyalty_tier", "net_rev"]})
        self.assertEqual(res.output.release_state, "RELEASE_VERIFIED")

    def test_09_empty_result_without_schema_held_unresolved(self) -> None:
        p3 = dict(self.base_p3)
        p3.pop("expected_metric_key")
        p3.pop("expected_metric_value")
        _, res = self._run_p5(p3, {"sql": self.good_sql, "rows": []})
        self.assertEqual(res.output.release_state, "HELD_UNRESOLVED")
        self.assertIsNone(res.output.confidence_score)

    def test_10_unmapped_rule_kept_potential_and_held(self) -> None:
        p3 = dict(self.base_p3)
        p3.pop("business_rule_ref")
        bad_sql = self.good_sql.replace("WHERE order_status = 'FULFILLED'", "")
        val, res = self._run_p5(p3, {"sql": bad_sql, "rows": [{"loyalty_tier": "GOLD", "net_rev": 5000.0}]})
        self.assertTrue(any(f.classification_status == "POTENTIAL" for f in val.findings))
        self.assertEqual(res.output.release_state, "HELD_UNRESOLVED")
        self.assertIsNone(res.output.confidence_score)

    def test_11_correction_with_revalidation(self) -> None:
        _, res = self._run_p5(
            self.base_p3,
            {"sql": self.good_sql, "rows": [{"loyalty_tier": "GOLD", "net_rev": 5000.0}]},
            correction_status="CORRECTION_SUCCEEDED",
            revalidation_completed=True,
        )
        self.assertEqual(res.output.release_state, "RELEASE_VERIFIED")
        self.assertTrue(res.output.revalidation_completed)

    def test_12_p4_failure_blocks_p5(self) -> None:
        _, res = self._run_p5(self.base_p3, {}, status="Failed")
        self.assertEqual(res.execution_status, "Blocked")


if __name__ == "__main__":
    unittest.main()
