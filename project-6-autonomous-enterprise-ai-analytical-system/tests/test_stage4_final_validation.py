"""Stage 4 Final Validation tests — admin auth lifecycle, budget restart/corruption safety,
midnight rollover, failed reconciliation, and normal-user failure messaging (100% offline).
"""

from __future__ import annotations

import secrets
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import MagicMock

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from connections.bigquery_client import BigQueryClient
from connections.daily_budget_guard import (
    DEFAULT_DAILY_BUDGET_BYTES,
    DailyBudgetGuard,
    SQLiteBudgetStore,
)
from connections.usage_logger import (
    AdminSessionManager,
    UsageEvent,
    UsageLogger,
    hash_admin_password,
)
from context.admin_dashboard import build_activity_summary, build_daily_budget_view, build_enterprise_usage_breakdown
from context.ux_helpers import classify_failure_for_business


class _BrokenStore:
    def get_totals(self, date_utc: str) -> tuple[int, int]:
        raise RuntimeError("sqlite database disk image is malformed")

    def reserve_atomic(self, **_kwargs):
        raise RuntimeError("sqlite database disk image is malformed")

    def reconcile_atomic(self, **_kwargs):
        raise RuntimeError("reconcile boom")

    def release_atomic(self, **_kwargs):
        raise RuntimeError("release boom")


class _FailReconcileStore(SQLiteBudgetStore):
    def reconcile_atomic(self, **_kwargs):
        raise RuntimeError("simulated transient reconciliation failure")


class TestStage4FinalValidation(unittest.TestCase):
    def test_01_normal_user_budget_exhaustion_and_safety_messages(self) -> None:
        exhausted = classify_failure_for_business(
            "Daily analytics allowance exhausted; new queries are paused until 00:00 UTC reset.",
            live_mode=True,
        )
        self.assertFalse(exhausted.can_retry)
        self.assertEqual(exhausted.tone, "info")
        self.assertIn("00:00 UTC", exhausted.message)
        self.assertNotIn("SELECT", exhausted.message)
        self.assertNotIn("reservation", exhausted.message.lower())

        insufficient = classify_failure_for_business(
            "Insufficient remaining daily budget (5242880 B available, 10485760 B minimum floor required).",
            live_mode=True,
        )
        self.assertFalse(insufficient.can_retry)
        self.assertNotIn("5242880", insufficient.message)
        self.assertNotIn("10485760", insufficient.message)

        guard_down = classify_failure_for_business(
            "Daily budget check failed safely; query not executed (database locked).",
            live_mode=True,
        )
        self.assertFalse(guard_down.can_retry)
        self.assertEqual(guard_down.tone, "warning")
        self.assertNotIn("sqlite", guard_down.message.lower())

        other_err = classify_failure_for_business("Unexpected backend error", live_mode=True)
        self.assertTrue(other_err.can_retry)

    def test_02_admin_session_full_lifecycle_ephemeral_password(self) -> None:
        # Unset hash fails closed
        disabled = AdminSessionManager(password_hash="")
        with self.assertRaises(PermissionError):
            disabled.login("anything")

        # Ephemeral password generated strictly in memory (never hardcoded or logged)
        ephemeral_pw = secrets.token_urlsafe(18)
        pw_hash = hash_admin_password(ephemeral_pw)
        self.assertTrue(pw_hash.startswith("scrypt$"))

        auth = AdminSessionManager(password_hash=pw_hash, ttl_seconds=1)
        with tempfile.TemporaryDirectory() as td:
            logger = UsageLogger(db_path=Path(td) / "u.sqlite", admin_auth=auth)

            # Direct access without token blocked
            with self.assertRaises(PermissionError):
                logger.get_usage_records(None)
            with self.assertRaises(PermissionError):
                logger.get_monthly_summary("forged-token", "2026-12")

            # Wrong password rejected
            with self.assertRaises(PermissionError):
                auth.login(ephemeral_pw + "-wrong")

            # Correct password succeeds and grants access
            tok = auth.login(ephemeral_pw)
            self.assertEqual(logger.get_usage_records(tok), [])

            # Logout invalidates token immediately
            auth.logout(tok)
            with self.assertRaises(PermissionError):
                logger.get_usage_records(tok)

            # Session expiry forces re-authentication
            tok2 = auth.login(ephemeral_pw)
            time.sleep(1.15)
            with self.assertRaises(PermissionError):
                logger.get_usage_records(tok2)

    def test_03_budget_starts_automatically_and_persists_across_restarts(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            db_path = Path(td) / "budget.sqlite"
            current_day = ["2026-12-29"]
            g1 = DailyBudgetGuard(store=SQLiteBudgetStore(db_path), today_fn=lambda: current_day[0])

            # Available from start of UTC day with zero queries executed
            s0 = g1.get_snapshot()
            self.assertEqual(s0["date_utc"], "2026-12-29")
            self.assertEqual(s0["confirmed_billed_bytes"], 0)
            self.assertEqual(s0["active_reserved_bytes"], 0)
            self.assertEqual(s0["remaining_available_bytes"], DEFAULT_DAILY_BUDGET_BYTES)
            self.assertEqual(s0["budget_state"], "NORMAL")

            # Reserve & reconcile a 20 MiB query
            d = g1.reserve(dataset_id="nova_retail", estimated_floor_bytes=10 * 1024 * 1024, user_id="u1")
            self.assertTrue(d.allowed)
            g1.reconcile(d.reservation_id, actual_billed_bytes=20 * 1024 * 1024, job_id="job-1")

            # Re-instantiate store & guard (simulates app or OS restart)
            g2 = DailyBudgetGuard(store=SQLiteBudgetStore(db_path), today_fn=lambda: current_day[0])
            s1 = g2.get_snapshot()
            self.assertEqual(s1["confirmed_billed_bytes"], 20 * 1024 * 1024)
            self.assertEqual(s1["remaining_available_bytes"], DEFAULT_DAILY_BUDGET_BYTES - 20 * 1024 * 1024)

            # Duplicate reconciliation ignored (no double-counting)
            dup = g2.reconcile(d.reservation_id, actual_billed_bytes=20 * 1024 * 1024, job_id="job-1")
            self.assertTrue(dup.duplicate_ignored)
            self.assertEqual(g2.get_snapshot()["confirmed_billed_bytes"], 20 * 1024 * 1024)

            # Reserve just before midnight, reconcile after midnight -> settles on 2026-12-29
            d_mid = g2.reserve(dataset_id="sidra_bank", estimated_floor_bytes=10 * 1024 * 1024, user_id="u2")
            current_day[0] = "2026-12-30"
            rec_mid = g2.reconcile(d_mid.reservation_id, actual_billed_bytes=15 * 1024 * 1024, job_id="job-mid")
            self.assertEqual(rec_mid.date_utc, "2026-12-29")
            # New UTC day starts fresh at 0 / full 10 GiB while previous day keeps 35 MiB
            self.assertEqual(g2.get_snapshot("2026-12-30")["confirmed_billed_bytes"], 0)
            self.assertEqual(g2.get_snapshot("2026-12-30")["remaining_available_bytes"], DEFAULT_DAILY_BUDGET_BYTES)
            self.assertEqual(g2.get_snapshot("2026-12-29")["confirmed_billed_bytes"], 35 * 1024 * 1024)

    def test_04_corrupted_budget_db_fails_closed_without_calling_bq(self) -> None:
        guard = DailyBudgetGuard(store=_BrokenStore())
        bq = BigQueryClient(dataset_id="nova_retail", budget_guard=guard)
        mock_client = MagicMock()
        bq._client = mock_client

        res = bq.execute_readonly_sql("SELECT COUNT(*) FROM `portfolio-2-enterprise-ai.nova_retail.orders`")
        self.assertEqual(res.status, "Blocked")
        self.assertIn("Daily budget check failed safely", res.error or "")
        mock_client.query.assert_not_called()

    def test_05_failed_reconciliation_preserves_active_reservation(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            db_path = Path(td) / "budget.sqlite"
            guard = DailyBudgetGuard(store=_FailReconcileStore(db_path))
            bq = BigQueryClient(dataset_id="sidra_bank", budget_guard=guard)

            mock_job = MagicMock()
            mock_job.job_id = "job-fail-rec"
            mock_job.total_bytes_processed = 12 * 1024 * 1024
            mock_job.total_bytes_billed = 12 * 1024 * 1024
            mock_job.cache_hit = False
            mock_job.result.return_value = [{"cnt": 1}]
            mock_client = MagicMock()
            mock_client.query.return_value = mock_job
            bq._client = mock_client

            res = bq.execute_readonly_sql("SELECT COUNT(*) AS cnt FROM `portfolio-2-enterprise-ai.sidra_bank.loans`")
            self.assertEqual(res.status, "Passed")
            self.assertIn("budget_warning", res.details)
            # Reservation MUST remain active (not silently lost)
            snap = guard.get_snapshot()
            self.assertEqual(snap["confirmed_billed_bytes"], 0)
            self.assertEqual(snap["active_reserved_bytes"], 10 * 1024 * 1024)

    def test_06_admin_dashboard_handles_over_200_records_and_blocked_metric(self) -> None:
        auth = AdminSessionManager(password_hash=hash_admin_password(secrets.token_urlsafe(12)))
        with tempfile.TemporaryDirectory() as td:
            logger = UsageLogger(db_path=Path(td) / "u.sqlite", admin_auth=auth)
            for i in range(215):
                logger.log_event_safe(
                    UsageEvent(
                        project_id="portfolio-2-enterprise-ai",
                        dataset_id="nova_retail",
                        operation_type="sql_query",
                        purpose="test",
                        status="Passed",
                        job_id=f"job-{i}",
                        total_bytes_billed=10 * 1024 * 1024,
                    )
                )
            logger.log_event_safe(
                UsageEvent(
                    project_id="portfolio-2-enterprise-ai",
                    dataset_id="sidra_bank",
                    operation_type="cancelled",
                    purpose="readonly_sql_execution",
                    status="Blocked",
                    error_message="BUDGET_EXHAUSTED",
                )
            )
            # Read with limit=1000 matching app.py
            pw_temp = secrets.token_urlsafe(16)
            auth2 = AdminSessionManager(password_hash=hash_admin_password(pw_temp))
            logger.admin_auth = auth2
            tok = auth2.login(pw_temp)
            recs = logger.get_usage_records(tok, limit=1000)
            self.assertEqual(len(recs), 216)

            ent = build_enterprise_usage_breakdown(recs, ["nova_retail", "sidra_bank", "sidra_packaging"])
            nova = next(r for r in ent if r["Enterprise"] == "nova_retail")
            bank = next(r for r in ent if r["Enterprise"] == "sidra_bank")
            self.assertEqual(nova["SQL Queries"], 215)
            self.assertEqual(bank["Blocked"], 1)

            act = build_activity_summary(recs, gemini_stats=None)
            self.assertEqual(act["counts"]["blocked"], 1)
            self.assertEqual(act["counts"]["sql_queries"], 215)
            self.assertFalse(act["gemini"]["tracked"])

            # Snapshot view zero-usage state honesty
            bview = build_daily_budget_view(DailyBudgetGuard(store=SQLiteBudgetStore(Path(td) / "b.sqlite")).get_snapshot())
            self.assertEqual(bview["confirmed_human"], "0 B")
            self.assertEqual(bview["reserved_human"], "0 B")
            self.assertEqual(bview["remaining_human"], "10.00 GiB")


if __name__ == "__main__":
    unittest.main()
