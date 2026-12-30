"""Offline verification tests for B-02 Stage 4 query inventory v1.1 and P5 integration readiness."""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from connections.bigquery_client import BigQueryClient
from validation.evidence_framework import ValidationObservation


class TestB02Stage4Preparation(unittest.TestCase):
    def setUp(self) -> None:
        self.pkg_path = ROOT / "configs" / "nova_retail_stage4_queries_v1.2.json"
        self.pkg = json.loads(self.pkg_path.read_text(encoding="utf-8"))
        self.by_id = {q["query_id"]: q for q in self.pkg["queries"]}

    def test_version_safety_controls_and_pending_decisions(self) -> None:
        self.assertEqual(self.pkg["version"], "v1.2")
        self.assertTrue((ROOT / "configs" / "nova_retail_stage4_queries.json").exists())
        self.assertTrue((ROOT / "configs" / "nova_retail_stage4_queries_v1.1.json").exists())
        self.assertEqual(self.pkg["project_id"], "portfolio-2-enterprise-ai")
        self.assertEqual(self.pkg["dataset_id"], "nova_retail")
        self.assertEqual(self.pkg["max_bytes_billed"], 104857600)
        self.assertTrue(self.pkg["dry_run_required"])
        self.assertTrue(self.pkg["read_only"])
        self.assertTrue(self.pkg["usage_logger_required"])
        self.assertEqual(self.pkg["execution_status"], "PREPARED_NOT_EXECUTED")
        self.assertEqual(self.pkg["pending_decisions"], ["D-01", "D-02", "D-03", "D-04", "D-05", "D-06"])

    def test_all_proposed_sql_passes_readonly_policy(self) -> None:
        checked = 0
        for q in self.pkg["queries"]:
            sql = q.get("sql")
            if sql is not None:
                ok, reason = BigQueryClient.validate_sql_policy(sql)
                self.assertTrue(ok, f"{q['query_id']} failed SQL policy: {reason}")
                checked += 1
        self.assertEqual(checked, 6)

    def test_v1_1_sql_refinements(self) -> None:
        # NR-MQ1-001 distinguishes missing table/column, unexpected column, type mismatch
        s1 = self.by_id["NR-MQ1-001"]["sql"]
        self.assertIn("INFORMATION_SCHEMA.TABLES", s1)
        self.assertIn("INFORMATION_SCHEMA.COLUMNS", s1)
        self.assertIn("MISSING_TABLE", s1)
        self.assertIn("MISSING_COLUMN", s1)
        self.assertIn("UNEXPECTED_COLUMN", s1)
        self.assertIn("TYPE_MISMATCH", s1)
        self.assertIn("FULL OUTER JOIN", s1)
        self.assertEqual(len(self.by_id["NR-MQ1-002"]["source_tables"]), 10)
        self.assertIn("row_diff", self.by_id["NR-MQ1-002"]["sql"])

        # NR-MQ1-003 separates null_pk_cnt, dup_key_values, excess_dup_rows
        s3 = self.by_id["NR-MQ1-003"]["sql"]
        self.assertIn("null_pk_cnt", s3)
        self.assertIn("dup_key_values", s3)
        self.assertIn("excess_dup_rows", s3)

        # NR-MQ2-B01 accurately states diagnostic fulfilled-order count (not AOV)
        b01 = self.by_id["NR-MQ2-B01"]
        self.assertIn("fulfilled", b01["objective"].lower())
        self.assertIn("not calculate average order value", b01["objective"].lower())

        # NR-MQ2-GT-001 uses explicit documented columns (no SELECT *)
        gt = self.by_id["NR-MQ2-GT-001"]["sql"]
        self.assertNotIn("SELECT *", gt)
        self.assertIn("benchmark_value", gt)
        self.assertIn("measurement_period_start", gt)

    def test_controlled_holds_preserved_without_sql(self) -> None:
        for hold_id in ("NR-MQ2-B03-HOLD", "NR-MQ2-B04-HOLD", "NR-MQ2-B06-HOLD", "NR-MQ2-B10-HOLD"):
            self.assertEqual(self.by_id[hold_id]["status"], "BLOCKED_HOLD")
            self.assertIsNone(self.by_id[hold_id]["sql"])

    def test_observation_structure_compatible_with_framework(self) -> None:
        q = self.pkg["queries"][0]
        obs = ValidationObservation(
            observation_id=f"obs-{q['query_id']}",
            check_id=q["criterion_or_rule_ref"],
            enterprise_id=self.pkg["enterprise_id"],
            dataset_id=self.pkg["dataset_id"],
            status="NOT_RUN",
            summary="Prepared offline; awaiting Owner approval.",
        )
        self.assertEqual(obs.status, "NOT_RUN")


if __name__ == "__main__":
    unittest.main()
