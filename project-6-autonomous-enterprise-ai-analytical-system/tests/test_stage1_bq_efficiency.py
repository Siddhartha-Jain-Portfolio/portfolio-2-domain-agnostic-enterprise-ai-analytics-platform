"""Offline unit tests for Stage 1 BigQuery efficiency & dry-run billed-floor hardening."""

from __future__ import annotations

import sys
import time
import unittest
from pathlib import Path
from unittest.mock import MagicMock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from connections.bigquery_client import (
    BigQueryClient,
    DEFAULT_MAX_BYTES_BILLED,
    MIN_BILLING_PER_TABLE_BYTES,
    clear_metadata_cache,
    count_referenced_tables,
    estimate_minimum_billed_bytes,
)


def _mock_meta_client(tables_list: list[tuple[str, str]], cols_list: list[tuple[str, str, str]]) -> MagicMock:
    mock_bq = MagicMock()
    calls = {"n": 0}

    def fake_query(sql: str, job_config=None):
        calls["n"] += 1
        job = MagicMock()
        job.job_id = f"meta-job-{calls['n']}"
        job.total_bytes_processed = 1024
        job.total_bytes_billed = 0
        if "INFORMATION_SCHEMA.TABLES" in sql:
            rows = [MagicMock(table_name=t, table_type=tt) for t, tt in tables_list]
        else:
            rows = [MagicMock(table_name=t, column_name=c, data_type=dt) for t, c, dt in cols_list]
        job.result.return_value = rows
        return job

    mock_bq.query.side_effect = fake_query
    return mock_bq


class TestStage1BigQueryEfficiency(unittest.TestCase):
    def setUp(self) -> None:
        clear_metadata_cache()

    def tearDown(self) -> None:
        clear_metadata_cache()

    def test_01_metadata_cache_hit_and_max_bytes_billed(self) -> None:
        bq = BigQueryClient(dataset_id="nova_retail", metadata_cache_ttl_seconds=60)
        mock_c = _mock_meta_client([("orders", "BASE TABLE")], [("orders", "order_id", "STRING")])
        bq._client = mock_c

        r1 = bq.discover_metadata()
        self.assertEqual(r1.status, "Passed")
        self.assertFalse(r1.details["cache_hit"])
        self.assertEqual(r1.details["bytes_processed"], 2048)
        self.assertEqual(r1.details["max_bytes_billed"], DEFAULT_MAX_BYTES_BILLED)
        self.assertEqual(mock_c.query.call_count, 2)
        for call in mock_c.query.call_args_list:
            self.assertEqual(call.kwargs["job_config"].maximum_bytes_billed, DEFAULT_MAX_BYTES_BILLED)

        # Second call returns cached result with ZERO BigQuery calls
        r2 = bq.discover_metadata()
        self.assertTrue(r2.details["cache_hit"])
        self.assertEqual(mock_c.query.call_count, 2)

        # force_refresh bypasses cache
        r3 = bq.discover_metadata(force_refresh=True)
        self.assertFalse(r3.details["cache_hit"])
        self.assertEqual(mock_c.query.call_count, 4)

    def test_02_metadata_cache_isolation_across_three_enterprises(self) -> None:
        configs = {
            "nova_retail": [("orders", "BASE TABLE")],
            "sidra_bank": [("loans", "BASE TABLE")],
            "sidra_packaging": [("production_records", "BASE TABLE")],
        }
        for ds, tbls in configs.items():
            bq = BigQueryClient(dataset_id=ds, metadata_cache_ttl_seconds=60)
            bq._client = _mock_meta_client(tbls, [(tbls[0][0], "id", "STRING")])
            res = bq.discover_metadata()
            self.assertEqual(res.details["tables"][0]["table_name"], tbls[0][0])

        # Re-query with fresh client instances — all 3 hit their own isolated cache entry
        for ds, tbls in configs.items():
            bq2 = BigQueryClient(dataset_id=ds, metadata_cache_ttl_seconds=60)
            bq2._client = MagicMock()
            res2 = bq2.discover_metadata()
            self.assertTrue(res2.details["cache_hit"])
            self.assertEqual(res2.details["tables"][0]["table_name"], tbls[0][0])
            self.assertEqual(bq2._client.query.call_count, 0)

    def test_03_metadata_cache_expiry(self) -> None:
        bq = BigQueryClient(dataset_id="sidra_bank", metadata_cache_ttl_seconds=1)
        mock_c = _mock_meta_client([("loans", "BASE TABLE")], [("loans", "loan_id", "STRING")])
        bq._client = mock_c
        bq.discover_metadata()
        self.assertEqual(mock_c.query.call_count, 2)
        time.sleep(1.05)
        res = bq.discover_metadata()
        self.assertFalse(res.details["cache_hit"])
        self.assertEqual(mock_c.query.call_count, 4)

    def test_04_billed_floor_estimator_examples(self) -> None:
        # 1 tiny table (0.01 MB processed -> 10 MiB billed floor)
        e1 = estimate_minimum_billed_bytes(10_240, "SELECT * FROM `p.d.t1`")
        self.assertEqual(e1["referenced_tables_count"], 1)
        self.assertEqual(e1["estimated_billed_bytes"], 1 * MIN_BILLING_PER_TABLE_BYTES)

        # 4 tiny tables (0.09 MB processed -> 40 MiB billed floor)
        sql4 = "SELECT * FROM `p.d.t1` JOIN `p.d.t2` USING(id) JOIN `p.d.t3` USING(id) JOIN `p.d.t4` USING(id)"
        e4 = estimate_minimum_billed_bytes(90_000, sql4)
        self.assertEqual(e4["referenced_tables_count"], 4)
        self.assertEqual(e4["estimated_billed_bytes"], 4 * MIN_BILLING_PER_TABLE_BYTES)

        # 7 tiny tables with CTE (CTE excluded, 7 base tables -> 70 MiB billed floor)
        sql7 = (
            "WITH cte AS (SELECT * FROM `p.d.t1` JOIN `p.d.t2` USING(id)) "
            "SELECT * FROM cte JOIN `p.d.t3` USING(id) JOIN `p.d.t4` USING(id) "
            "JOIN `p.d.t5` USING(id) JOIN `p.d.t6` USING(id) JOIN `p.d.t7` USING(id)"
        )
        e7 = estimate_minimum_billed_bytes(250_000, sql7)
        self.assertEqual(e7["referenced_tables_count"], 7)
        self.assertEqual(e7["estimated_billed_bytes"], 7 * MIN_BILLING_PER_TABLE_BYTES)

        # Large scan exceeding table floor rounds up to 1 MiB
        e_big = estimate_minimum_billed_bytes(25_100_000, "SELECT * FROM `p.d.t1`")
        self.assertGreater(e_big["estimated_billed_bytes"], 24 * 1024 * 1024 - 1)
        self.assertEqual(e_big["estimated_billed_bytes"] % (1024 * 1024), 0)

    def test_05_dry_run_blocks_11_table_join_over_100_mib_floor(self) -> None:
        bq = BigQueryClient(dataset_id="sidra_packaging")
        mock_c = MagicMock()
        job = MagicMock(job_id="dry-11", total_bytes_processed=500_000)
        mock_c.query.return_value = job
        bq._client = mock_c

        joins = " ".join(f"JOIN `p.sidra_packaging.t{i}` USING(id)" for i in range(2, 12))
        sql11 = f"SELECT * FROM `p.sidra_packaging.t1` {joins}"
        self.assertEqual(len(count_referenced_tables(sql11)), 11)
        res = bq.dry_run_sql(sql11)
        self.assertEqual(res.status, "Blocked")
        self.assertEqual(res.details["bytes_processed_estimate"], 500_000)
        self.assertEqual(res.details["minimum_billed_floor_bytes"], 11 * MIN_BILLING_PER_TABLE_BYTES)
        self.assertEqual(res.details["estimated_billed_bytes"], 11 * MIN_BILLING_PER_TABLE_BYTES)
        self.assertFalse(res.details["is_authoritative_billing"])

    def test_06_mixed_large_and_small_tables_floor_not_overstated(self) -> None:
        # 1 large table (~45 MiB scanned) + 3 tiny tables (~0.01 MiB each) = 4 referenced tables.
        # Actual BigQuery billing could reach ~45 MiB + 3 * 10 MiB = ~75 MiB, while the floor
        # formula yields max(4 * 10 MiB, 45 MiB) = 45 MiB — explicitly flagged non-authoritative.
        sql_mixed = (
            "SELECT * FROM `p.d.large_facts` "
            "JOIN `p.d.small_dim1` USING(id) "
            "JOIN `p.d.small_dim2` USING(id) "
            "JOIN `p.d.small_dim3` USING(id)"
        )
        est = estimate_minimum_billed_bytes(45 * 1024 * 1024, sql_mixed)
        self.assertEqual(est["referenced_tables_count"], 4)
        self.assertEqual(est["minimum_floor_bytes"], 40 * 1024 * 1024)
        self.assertEqual(est["minimum_billed_floor_bytes"], 45 * 1024 * 1024)
        self.assertFalse(est["is_authoritative_billing"])
        self.assertIn("NOT a complete prediction", est["estimate_basis"])


if __name__ == "__main__":
    unittest.main()
