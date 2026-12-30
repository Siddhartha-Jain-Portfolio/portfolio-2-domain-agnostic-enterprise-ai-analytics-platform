"""Offline tests for Stage 4 — DailyBudgetGuard integration & Admin Usage Dashboard."""

from __future__ import annotations

import py_compile
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from connections.bigquery_client import BigQueryClient
from connections.daily_budget_guard import DailyBudgetGuard, SQLiteBudgetStore
from connections.usage_logger import AdminSessionManager, UsageLogger, hash_admin_password
from context.admin_dashboard import (
    build_activity_summary,
    build_daily_budget_view,
    build_enterprise_usage_breakdown,
    format_bytes_human,
)

MIB = 1024 * 1024
GIB = 1024 ** 3


class _FakeJob:
    def __init__(
        self,
        *,
        job_id: str = "job-1",
        rows: list[dict] | None = None,
        processed: int | None = 1024,
        billed: int | None = 20 * MIB,
        cache_hit: bool = False,
        fail_exc: Exception | None = None,
    ) -> None:
        self.job_id = job_id
        self._rows = rows if rows is not None else [{"cnt": 10}]
        self.total_bytes_processed = processed
        self.total_bytes_billed = billed
        self.cache_hit = cache_hit
        self._fail_exc = fail_exc

    def result(self, max_results: int = 100):
        if self._fail_exc is not None:
            raise self._fail_exc
        return list(self._rows)

    def reload(self) -> None:
        pass


class _FakeBQClient:
    def __init__(self, jobs: list[_FakeJob]) -> None:
        self.jobs = list(jobs)
        self.calls = 0

    def query(self, sql: str, job_config=None):
        idx = self.calls
        self.calls += 1
        return self.jobs[idx]


class TestStage4AdminAndBudgetIntegration(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmp.name) / "budget.sqlite"
        self.log_path = Path(self._tmp.name) / "usage.sqlite"
        self.auth = AdminSessionManager(password_hash=hash_admin_password("admin-pw"))
        self.logger = UsageLogger(db_path=self.log_path, admin_auth=self.auth)
        self.day = "2026-12-29"

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _guard(self, limit_bytes: int = 10 * GIB) -> DailyBudgetGuard:
        return DailyBudgetGuard(
            store=SQLiteBudgetStore(self.db_path),
            daily_limit_bytes=limit_bytes,
            today_fn=lambda: self.day,
        )

    def test_01_dry_run_reserve_execute_and_reconcile_actual_billed(self) -> None:
        guard = self._guard(limit_bytes=100 * MIB)
        bq = BigQueryClient(dataset_id="sidra_bank", usage_logger=self.logger, budget_guard=guard, user_id="u1")
        fake = _FakeBQClient([
            _FakeJob(job_id="dry-1", processed=256, billed=0),
            _FakeJob(job_id="exec-1", processed=256, billed=20 * MIB),
        ])
        bq._client = fake

        sql = "SELECT * FROM sidra_bank.loans JOIN sidra_bank.branches USING (branch_id)"
        dry = bq.dry_run_sql(sql)
        self.assertEqual(dry.status, "Passed")
        res = bq.execute_readonly_sql(sql)
        self.assertEqual(res.status, "Passed")
        self.assertEqual(res.details["budget_reserved_floor_bytes"], 20 * MIB)
        self.assertEqual(res.details["budget_reconciliation"]["confirmed_billed_bytes"], 20 * MIB)

        snap = guard.get_snapshot()
        self.assertEqual(snap["confirmed_billed_bytes"], 20 * MIB)
        self.assertEqual(snap["active_reserved_bytes"], 0)
        self.assertEqual(snap["remaining_available_bytes"], 80 * MIB)

    def test_02_failed_query_releases_reservation_zero_billed(self) -> None:
        guard = self._guard(limit_bytes=100 * MIB)
        bq = BigQueryClient(dataset_id="nova_retail", usage_logger=self.logger, budget_guard=guard)
        bq._client = _FakeBQClient([_FakeJob(job_id="fail-1", fail_exc=RuntimeError("BQ boom"))])

        res = bq.execute_readonly_sql("SELECT * FROM nova_retail.orders")
        self.assertEqual(res.status, "Failed")
        snap = guard.get_snapshot()
        self.assertEqual(snap["confirmed_billed_bytes"], 0)
        self.assertEqual(snap["active_reserved_bytes"], 0)
        self.assertEqual(snap["remaining_available_bytes"], 100 * MIB)

    def test_03_cached_query_reconciles_to_zero_billed(self) -> None:
        guard = self._guard(limit_bytes=100 * MIB)
        bq = BigQueryClient(dataset_id="sidra_bank", usage_logger=self.logger, budget_guard=guard)
        bq._client = _FakeBQClient([_FakeJob(job_id="cache-1", processed=0, billed=0, cache_hit=True)])

        res = bq.execute_readonly_sql("SELECT * FROM sidra_bank.branches")
        self.assertEqual(res.status, "Passed")
        self.assertTrue(res.details["cache_hit"])
        self.assertEqual(res.details["budget_reconciliation"]["confirmed_billed_bytes"], 0)
        self.assertEqual(guard.get_snapshot()["confirmed_billed_bytes"], 0)

    def test_04_budget_exhaustion_blocks_before_bq_call(self) -> None:
        guard = self._guard(limit_bytes=10 * MIB)
        r = guard.reserve(dataset_id="nova_retail", estimated_floor_bytes=10 * MIB)
        guard.reconcile(r.reservation_id, actual_billed_bytes=10 * MIB, job_id="j-full")

        bq = BigQueryClient(dataset_id="sidra_packaging", usage_logger=self.logger, budget_guard=guard)
        fake = _FakeBQClient([])
        bq._client = fake

        res = bq.execute_readonly_sql("SELECT * FROM sidra_packaging.suppliers")
        self.assertEqual(res.status, "Blocked")
        self.assertEqual(res.details["budget_reason_code"], "BUDGET_EXHAUSTED")
        self.assertEqual(fake.calls, 0)  # BigQuery NEVER invoked!

    def test_05_overage_recorded_and_next_query_blocked(self) -> None:
        guard = self._guard(limit_bytes=30 * MIB)
        bq = BigQueryClient(dataset_id="sidra_packaging", usage_logger=self.logger, budget_guard=guard)
        bq._client = _FakeBQClient([_FakeJob(job_id="over-1", processed=40 * MIB, billed=45 * MIB)])

        res = bq.execute_readonly_sql("SELECT * FROM sidra_packaging.expenses")
        self.assertEqual(res.status, "Passed")
        self.assertTrue(res.details["budget_reconciliation"]["is_daily_over_budget"])
        self.assertEqual(res.details["budget_reconciliation"]["daily_confirmed_overage_bytes"], 15 * MIB)

        res2 = bq.execute_readonly_sql("SELECT * FROM sidra_packaging.suppliers")
        self.assertEqual(res2.status, "Blocked")
        self.assertEqual(res2.details["budget_reason_code"], "BUDGET_EXHAUSTED")

    def test_06_stats_unavailable_keeps_reservation_active_no_fake_zero(self) -> None:
        guard = self._guard(limit_bytes=100 * MIB)
        bq = BigQueryClient(dataset_id="nova_retail", usage_logger=self.logger, budget_guard=guard)
        bq._client = _FakeBQClient([_FakeJob(job_id="nostat-1", processed=None, billed=None, cache_hit=False)])

        res = bq.execute_readonly_sql("SELECT * FROM nova_retail.stores")
        self.assertEqual(res.status, "Passed")
        self.assertIn("budget_warning", res.details)
        snap = guard.get_snapshot()
        self.assertEqual(snap["confirmed_billed_bytes"], 0)
        self.assertEqual(snap["active_reserved_bytes"], 10 * MIB)  # conservative hold!

    def test_07_concurrent_bq_clients_share_single_budget(self) -> None:
        g1 = self._guard(limit_bytes=15 * MIB)
        g2 = self._guard(limit_bytes=15 * MIB)
        bq1 = BigQueryClient(dataset_id="nova_retail", budget_guard=g1)
        bq2 = BigQueryClient(dataset_id="sidra_bank", budget_guard=g2)
        bq1._client = _FakeBQClient([_FakeJob(job_id="c1", billed=10 * MIB)])
        bq2._client = _FakeBQClient([_FakeJob(job_id="c2", billed=10 * MIB)])
        barrier = threading.Barrier(2)
        statuses: list[str] = []
        lock = threading.Lock()

        def worker(client: BigQueryClient, sql: str) -> None:
            barrier.wait()
            out = client.execute_readonly_sql(sql)
            with lock:
                statuses.append(out.status)

        t1 = threading.Thread(target=worker, args=(bq1, "SELECT * FROM nova_retail.stores"))
        t2 = threading.Thread(target=worker, args=(bq2, "SELECT * FROM sidra_bank.branches"))
        t1.start()
        t2.start()
        t1.join()
        t2.join()
        self.assertEqual(sorted(statuses), ["Blocked", "Passed"])

    def test_08_daily_budget_view_states_reset_note_and_overage(self) -> None:
        self.assertEqual(format_bytes_human(10 * GIB), "10.00 GiB")
        self.assertEqual(format_bytes_human(40 * MIB), "40.00 MiB")
        self.assertEqual(format_bytes_human(None), "Unavailable")

        guard = self._guard(limit_bytes=10 * GIB)
        view = build_daily_budget_view(guard.get_snapshot())
        self.assertEqual(view["daily_limit_human"], "10.00 GiB")
        self.assertEqual(view["state_label"], "NORMAL")
        self.assertIn("00:00 UTC", view["reset_note"])
        self.assertIn("Pacific Time", view["reset_note"])
        self.assertIn("minimum billed-floor", view["soft_cap_note"])

    def test_09_enterprise_breakdown_activity_and_privacy_sanitization(self) -> None:
        raw_records = [
            {"dataset_id": "nova_retail", "operation_type": "sql_query", "status": "Passed", "total_bytes_billed": 20 * MIB, "timestamp_utc": "2026-12-28T10:00:00Z", "sql": "SELECT * FROM secret", "email": "a@b.com"},
            {"dataset_id": "sidra_bank", "operation_type": "sql_query", "status": "Passed", "total_bytes_billed": 40 * MIB, "timestamp_utc": "2026-12-29T10:00:00Z"},
            {"dataset_id": "sidra_packaging", "operation_type": "sql_query", "status": "Passed", "total_bytes_billed": 40 * MIB, "timestamp_utc": "2026-12-29T11:00:00Z"},
            {"dataset_id": "sidra_bank", "operation_type": "failed", "status": "Failed", "total_bytes_billed": None, "timestamp_utc": "2026-12-29T11:05:00Z"},
            {"dataset_id": "nova_retail", "operation_type": "metadata", "status": "Passed", "total_bytes_billed": 0, "timestamp_utc": "2026-12-29T11:10:00Z"},
        ]
        ent = build_enterprise_usage_breakdown(raw_records, ["nova_retail", "sidra_bank", "sidra_packaging"])
        self.assertEqual(len(ent), 3)
        by_ds = {r["Enterprise"]: r for r in ent}
        self.assertEqual(by_ds["nova_retail"]["Share (%)"], 20.0)
        self.assertEqual(by_ds["sidra_bank"]["Share (%)"], 40.0)
        self.assertEqual(by_ds["sidra_packaging"]["Share (%)"], 40.0)
        self.assertEqual(by_ds["sidra_bank"]["Failed"], 1)
        for row in ent:
            self.assertNotIn("sql", row)
            self.assertNotIn("email", row)

        act = build_activity_summary(raw_records, gemini_stats={"calls": 4, "retries": 1, "errors": 1})
        self.assertEqual(act["counts"]["sql_queries"], 3)
        self.assertEqual(act["counts"]["failed_bq"], 1)
        self.assertEqual(len(act["daily_trend"]), 2)
        self.assertTrue(act["gemini"]["tracked"])
        self.assertEqual(act["gemini"]["retries"], 1)

        act_empty = build_activity_summary([], gemini_stats=None)
        self.assertEqual(act_empty["counts"]["sql_queries"], 0)
        self.assertFalse(act_empty["gemini"]["tracked"])
        self.assertIsNone(act_empty["gemini"]["retries"])

    def test_10_cloud_readiness_doc_and_admin_auth_gate(self) -> None:
        doc = ROOT / "connections" / "CLOUD_PERSISTENCE_READINESS.md"
        self.assertTrue(doc.is_file())
        txt = doc.read_text(encoding="utf-8")
        self.assertIn("BudgetStoreProtocol", txt)
        self.assertIn("No cloud database has been provisioned", txt)
        self.assertIn("SQLiteBudgetStore", txt)

        # Admin auth remains enforced
        with self.assertRaises(PermissionError):
            self.logger.get_usage_records(None)
        tok = self.auth.login("admin-pw")
        self.assertEqual(self.logger.get_usage_records(tok), [])
        self.auth.logout(tok)
        with self.assertRaises(PermissionError):
            self.logger.get_usage_records(tok)

        py_compile.compile(str(ROOT / "app.py"), doraise=True)
        py_compile.compile(str(ROOT / "context" / "admin_dashboard.py"), doraise=True)
        py_compile.compile(str(ROOT / "connections" / "bigquery_client.py"), doraise=True)


if __name__ == "__main__":
    unittest.main()
