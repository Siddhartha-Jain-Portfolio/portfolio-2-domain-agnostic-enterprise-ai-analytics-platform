"""Strictly offline tests for Part B: B-03 (MAX_BYTES_BILLED), B-04 check, and NEW-15 (UsageLogger & AdminAuth)."""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from connections.bigquery_client import BigQueryClient, DEFAULT_MAX_BYTES_BILLED
from connections.gemini_client import DEFAULT_MODEL as GEMINI_DEFAULT_MODEL
from connections.usage_logger import (
    AdminSessionManager,
    UsageEvent,
    UsageLogger,
    estimate_on_demand_cost_usd,
    hash_admin_password,
    verify_admin_password,
)


class _FakeJob:
    def __init__(self, job_id: str, processed: int | None, billed: int | None) -> None:
        self.job_id = job_id
        self.total_bytes_processed = processed
        self.total_bytes_billed = billed

    def result(self, max_results: int = 100) -> list[dict[str, int]]:
        return [{"ok": 1}]

    def reload(self) -> None:
        pass


class _FakeBQSDKClient:
    def __init__(self, job: _FakeJob) -> None:
        self.job = job
        self.last_job_config = None

    def query(self, sql: str, job_config=None) -> _FakeJob:  # type: ignore[no-untyped-def]
        self.last_job_config = job_config
        return self.job


class TestPartBB03AndNew15(unittest.TestCase):
    def test_01_b04_runtime_model_constant(self) -> None:
        self.assertEqual(GEMINI_DEFAULT_MODEL, "gemini-3.5-flash-lite")

    def test_02_b03_max_bytes_billed_default_and_env_override(self) -> None:
        with mock.patch.dict(os.environ, {"MAX_BYTES_BILLED": ""}, clear=False):
            bq = BigQueryClient()
            self.assertEqual(bq.max_bytes_billed, DEFAULT_MAX_BYTES_BILLED)
            self.assertEqual(bq.max_bytes_billed, 100 * 1024 * 1024)

        with mock.patch.dict(os.environ, {"MAX_BYTES_BILLED": "524288000"}, clear=False):
            bq2 = BigQueryClient()
            self.assertEqual(bq2.max_bytes_billed, 524288000)

        with self.assertRaises(ValueError):
            BigQueryClient(max_bytes_billed=0)

    def test_03_b03_dry_run_blocks_over_cap_and_logs_non_billable(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "usage.sqlite"
            pw_hash = hash_admin_password("secret-pass")
            auth = AdminSessionManager(password_hash=pw_hash)
            logger = UsageLogger(db_path=db, admin_auth=auth)
            bq = BigQueryClient(max_bytes_billed=1000, usage_logger=logger)
            bq._client = _FakeBQSDKClient(_FakeJob("dry-1", processed=2000, billed=0))  # type: ignore[assignment]

            res = bq.dry_run_sql("SELECT 1")
            self.assertEqual(res.status, "Blocked")
            self.assertIn("exceeds MAX_BYTES_BILLED", res.error or "")

            token = auth.login("secret-pass")
            summary = logger.get_monthly_summary(token, "2026-12")
            self.assertEqual(summary["sql_query_count"], 0)
            self.assertEqual(summary["total_bytes_billed"], 0)

    def test_04_new15_execute_logs_both_bytes_and_handles_stats_unavailable(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "usage.sqlite"
            pw_hash = hash_admin_password("admin-123")
            auth = AdminSessionManager(password_hash=pw_hash)
            logger = UsageLogger(db_path=db, admin_auth=auth)
            bq = BigQueryClient(max_bytes_billed=50_000_000, usage_logger=logger)
            fake_sdk = _FakeBQSDKClient(_FakeJob("job-101", processed=12000, billed=10485760))
            bq._client = fake_sdk  # type: ignore[assignment]

            res = bq.execute_readonly_sql("SELECT 1", max_rows=5)
            self.assertEqual(res.status, "Passed")
            self.assertEqual(fake_sdk.last_job_config.maximum_bytes_billed, 50_000_000)

            # Duplicate event_id does not create duplicate row
            logger.log_event_safe(
                UsageEvent(
                    project_id="portfolio-2-enterprise-ai",
                    dataset_id="nova_retail",
                    operation_type="sql_query",
                    purpose="readonly_sql_execution",
                    status="Passed",
                    job_id="job-101",
                    total_bytes_processed=12000,
                    total_bytes_billed=10485760,
                )
            )
            # stats_unavailable case (billed is None)
            bq._client = _FakeBQSDKClient(_FakeJob("job-102", processed=500, billed=None))  # type: ignore[assignment]
            self.assertEqual(bq.execute_readonly_sql("SELECT 2").status, "Passed")

            token = auth.login("admin-123")
            records = logger.get_usage_records(token)
            self.assertEqual(len(records), 2)
            op_types = {r["operation_type"] for r in records}
            self.assertEqual(op_types, {"sql_query", "stats_unavailable"})

            # Non-billable metadata/dry_run/cancelled/failed events
            for op in ("metadata", "dry_run", "cancelled", "failed"):
                logger.log_event_safe(
                    UsageEvent(
                        project_id="portfolio-2-enterprise-ai",
                        dataset_id="nova_retail",
                        operation_type=op,  # type: ignore[arg-type]
                        purpose=f"test_{op}",
                        status="Passed" if op in ("metadata", "dry_run") else "Failed",
                        total_bytes_processed=100,
                        total_bytes_billed=0,
                        timestamp_utc="2026-12-21T00:00:00Z",
                    )
                )

            summary = logger.get_monthly_summary(token, "2026-12", storage_bytes_snapshot=1024)
            self.assertEqual(summary["non_billable_operation_counts"].get("metadata"), 1)
            self.assertEqual(summary["non_billable_operation_counts"].get("dry_run"), 1)
            self.assertEqual(summary["estimated_cost_usd"], 0.0)
            self.assertIsNotNone(summary["remaining_free_storage_bytes"])
            self.assertGreater(estimate_on_demand_cost_usd(2 * (1024 ** 4)), 0.0)

    def test_05_new15_non_fatal_logging_failure(self) -> None:
        class _BrokenLogger:
            def log_event_safe(self, _event: UsageEvent) -> tuple[bool, str]:
                return False, "Simulated disk error"

        bq = BigQueryClient(usage_logger=_BrokenLogger())  # type: ignore[arg-type]
        bq._client = _FakeBQSDKClient(_FakeJob("job-ok", processed=10, billed=10))  # type: ignore[assignment]
        res = bq.execute_readonly_sql("SELECT 1")
        self.assertEqual(res.status, "Passed")
        self.assertIn("usage_log_warning", res.details)

    def test_06_new15_admin_auth_blocks_unauthenticated_and_expired(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "usage.sqlite"
            pw_hash = hash_admin_password("strong-pw")
            self.assertTrue(verify_admin_password("strong-pw", pw_hash))
            self.assertFalse(verify_admin_password("wrong-pw", pw_hash))

            auth = AdminSessionManager(password_hash=pw_hash, ttl_seconds=60)
            logger = UsageLogger(db_path=db, admin_auth=auth)

            with self.assertRaises(PermissionError):
                auth.login("wrong-pw")
            with self.assertRaises(PermissionError):
                logger.get_usage_records(None)
            with self.assertRaises(PermissionError):
                logger.get_usage_records("forged-token")
            with self.assertRaises(PermissionError):
                logger.get_monthly_summary("forged-token", "2026-12")
            with self.assertRaises(PermissionError):
                logger.get_pending_sync_records("forged-token")

            token = auth.login("strong-pw")
            self.assertEqual(logger.get_usage_records(token), [])
            sync_res = logger.sync_pending_to_bigquery(token)
            self.assertEqual(sync_res["status"], "skipped")

            auth.logout(token)
            with self.assertRaises(PermissionError):
                logger.get_usage_records(token)

    def test_07_new15_rejects_is_admin_kwarg_and_no_raw_sql_or_customer_data(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "usage.sqlite"
            pw_hash = hash_admin_password("strong-pw")
            auth = AdminSessionManager(password_hash=pw_hash, ttl_seconds=60)
            logger = UsageLogger(db_path=db, admin_auth=auth)

            # 1. Caller-supplied is_admin=True cannot grant admin access (opaque token only)
            with self.assertRaises(TypeError):
                logger.get_usage_records(None, is_admin=True)  # type: ignore[call-arg]
            with self.assertRaises(TypeError):
                logger.get_monthly_summary(None, "2026-12", is_admin=True)  # type: ignore[call-arg]

            # 2. Usage records expose metadata only — no raw SQL or customer-level data
            bq = BigQueryClient(usage_logger=logger)
            bq._client = _FakeBQSDKClient(_FakeJob("job-sec-1", processed=256, billed=0))  # type: ignore[assignment]
            self.assertEqual(bq.execute_readonly_sql("SELECT email, phone FROM customers").status, "Passed")

            token = auth.login("strong-pw")
            records = logger.get_usage_records(token)
            self.assertEqual(len(records), 1)
            forbidden_keys = {"sql", "query", "query_text", "raw_sql", "email", "phone", "customer_id", "rows"}
            rec = records[0]
            self.assertFalse(forbidden_keys.intersection(rec.keys()))
            serialized = " ".join(str(v) for v in rec.values()).upper()
            self.assertNotIn("SELECT ", serialized)
            self.assertNotIn("CUSTOMERS", serialized)


if __name__ == "__main__":
    unittest.main(verbosity=2)
