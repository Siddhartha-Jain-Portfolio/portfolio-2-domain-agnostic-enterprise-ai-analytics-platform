"""Offline & concurrency tests for Stage 2 DailyBudgetGuard (zero live calls)."""

from __future__ import annotations

import sys
import tempfile
import threading
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from connections import daily_budget_guard as dbg
from connections.daily_budget_guard import (
    BudgetThresholds,
    DAILY_RESET_TIMEZONE,
    DEFAULT_DAILY_BUDGET_BYTES,
    DailyBudgetGuard,
    GIB_BYTES,
    SQLiteBudgetStore,
)

MIB = 1024 * 1024


class TestStage2DailyBudgetGuard(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmp.name) / "budget_test.sqlite"
        self.day = "2026-12-29"
        self.guard = DailyBudgetGuard(
            store=SQLiteBudgetStore(self.db_path),
            daily_limit_bytes=DEFAULT_DAILY_BUDGET_BYTES,
            today_fn=lambda: self.day,
        )

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_01_initial_budget_is_10_gib(self) -> None:
        snap = self.guard.get_snapshot()
        self.assertEqual(snap["daily_limit_bytes"], 10 * GIB_BYTES)
        self.assertEqual(snap["confirmed_billed_bytes"], 0)
        self.assertEqual(snap["active_reserved_bytes"], 0)
        self.assertEqual(snap["remaining_available_bytes"], 10 * GIB_BYTES)
        self.assertEqual(snap["budget_state"], "NORMAL")

    def test_02_successful_reservation(self) -> None:
        d = self.guard.reserve(dataset_id="nova_retail", estimated_floor_bytes=40 * MIB, user_id="u1")
        self.assertTrue(d.allowed)
        self.assertEqual(d.reason_code, "RESERVED")
        self.assertIsNotNone(d.reservation_id)
        self.assertEqual(d.active_reserved_bytes, 40 * MIB)
        self.assertEqual(d.remaining_available_bytes, 10 * GIB_BYTES - 40 * MIB)

    def test_03_reject_when_insufficient_budget(self) -> None:
        small = DailyBudgetGuard(
            store=SQLiteBudgetStore(self.db_path),
            daily_limit_bytes=50 * MIB,
            today_fn=lambda: self.day,
        )
        d = small.reserve(dataset_id="nova_retail", estimated_floor_bytes=60 * MIB, user_id="u1")
        self.assertFalse(d.allowed)
        self.assertEqual(d.reason_code, "INSUFFICIENT_BUDGET")
        self.assertIsNone(d.reservation_id)

    def test_04_multiple_users_share_one_budget(self) -> None:
        g = DailyBudgetGuard(SQLiteBudgetStore(self.db_path), daily_limit_bytes=100 * MIB, today_fn=lambda: self.day)
        d1 = g.reserve(dataset_id="nova_retail", estimated_floor_bytes=60 * MIB, user_id="alice")
        d2 = g.reserve(dataset_id="nova_retail", estimated_floor_bytes=60 * MIB, user_id="bob")
        self.assertTrue(d1.allowed)
        self.assertFalse(d2.allowed)

    def test_05_all_three_enterprises_share_one_budget(self) -> None:
        g = DailyBudgetGuard(SQLiteBudgetStore(self.db_path), daily_limit_bytes=100 * MIB, today_fn=lambda: self.day)
        d_nr = g.reserve(dataset_id="nova_retail", estimated_floor_bytes=30 * MIB, user_id="u1")
        d_sb = g.reserve(dataset_id="sidra_bank", estimated_floor_bytes=40 * MIB, user_id="u2")
        d_sp = g.reserve(dataset_id="sidra_packaging", estimated_floor_bytes=30 * MIB, user_id="u3")
        d_over = g.reserve(dataset_id="nova_retail", estimated_floor_bytes=10 * MIB, user_id="u4")
        self.assertTrue(d_nr.allowed and d_sb.allowed and d_sp.allowed)
        self.assertFalse(d_over.allowed)
        self.assertEqual(d_over.budget_state, "EXHAUSTED")

    def test_06_concurrent_reservation_protection(self) -> None:
        # Two fresh guard instances sharing the same SQLite file race for the final 50 MiB
        g1 = DailyBudgetGuard(SQLiteBudgetStore(self.db_path), daily_limit_bytes=60 * MIB, today_fn=lambda: self.day)
        g2 = DailyBudgetGuard(SQLiteBudgetStore(self.db_path), daily_limit_bytes=60 * MIB, today_fn=lambda: self.day)
        barrier = threading.Barrier(2)
        outcomes: list[bool] = []
        lock = threading.Lock()

        def worker(guard: DailyBudgetGuard, ds: str, uid: str) -> None:
            barrier.wait()
            dec = guard.reserve(dataset_id=ds, estimated_floor_bytes=50 * MIB, user_id=uid)
            with lock:
                outcomes.append(dec.allowed)

        t1 = threading.Thread(target=worker, args=(g1, "nova_retail", "u1"))
        t2 = threading.Thread(target=worker, args=(g2, "sidra_packaging", "u2"))
        t1.start()
        t2.start()
        t1.join()
        t2.join()
        self.assertEqual(sorted(outcomes), [False, True])

    def test_07_reconcile_exact_actual_billed_bytes(self) -> None:
        d = self.guard.reserve(dataset_id="sidra_bank", estimated_floor_bytes=20 * MIB)
        rec = self.guard.reconcile(d.reservation_id, actual_billed_bytes=20 * MIB, job_id="job-1")
        self.assertEqual(rec.status, "RECONCILED")
        self.assertFalse(rec.duplicate_ignored)
        self.assertEqual(rec.daily_confirmed_billed_bytes, 20 * MIB)
        self.assertEqual(rec.daily_active_reserved_bytes, 0)

    def test_08_actual_lower_than_reservation_releases_delta(self) -> None:
        d = self.guard.reserve(dataset_id="nova_retail", estimated_floor_bytes=50 * MIB)
        rec = self.guard.reconcile(d.reservation_id, actual_billed_bytes=20 * MIB, job_id="job-low")
        self.assertEqual(rec.released_delta_bytes, 30 * MIB)
        self.assertEqual(rec.overage_above_reservation_bytes, 0)
        self.assertEqual(rec.daily_confirmed_billed_bytes, 20 * MIB)

    def test_09_actual_higher_than_reservation_records_actual_and_blocks_next(self) -> None:
        g = DailyBudgetGuard(SQLiteBudgetStore(self.db_path), daily_limit_bytes=60 * MIB, today_fn=lambda: self.day)
        d = g.reserve(dataset_id="sidra_packaging", estimated_floor_bytes=45 * MIB)
        rec = g.reconcile(d.reservation_id, actual_billed_bytes=75 * MIB, job_id="job-over")
        self.assertEqual(rec.overage_above_reservation_bytes, 30 * MIB)
        self.assertEqual(rec.daily_confirmed_billed_bytes, 75 * MIB)
        self.assertEqual(rec.budget_state, "EXHAUSTED")
        d2 = g.reserve(dataset_id="nova_retail", estimated_floor_bytes=10 * MIB)
        self.assertFalse(d2.allowed)
        self.assertEqual(d2.reason_code, "BUDGET_EXHAUSTED")

    def test_10_failed_query_releases_reservation_zero_billed(self) -> None:
        d = self.guard.reserve(dataset_id="sidra_bank", estimated_floor_bytes=30 * MIB)
        rel = self.guard.release(d.reservation_id, reason="bq_bad_request")
        self.assertEqual(rel.status, "RELEASED")
        self.assertEqual(rel.daily_confirmed_billed_bytes, 0)
        self.assertEqual(rel.daily_active_reserved_bytes, 0)
        self.assertEqual(rel.remaining_available_bytes, 10 * GIB_BYTES)

    def test_11_cached_query_reconciles_to_zero_billed(self) -> None:
        d = self.guard.reserve(dataset_id="nova_retail", estimated_floor_bytes=20 * MIB)
        rec = self.guard.reconcile(d.reservation_id, actual_billed_bytes=20 * MIB, job_id="job-cache", cached=True)
        self.assertEqual(rec.confirmed_billed_bytes, 0)
        self.assertEqual(rec.released_delta_bytes, 20 * MIB)
        self.assertEqual(rec.daily_confirmed_billed_bytes, 0)

    def test_12_duplicate_reconciliation_ignored(self) -> None:
        d = self.guard.reserve(dataset_id="nova_retail", estimated_floor_bytes=20 * MIB)
        r1 = self.guard.reconcile(d.reservation_id, actual_billed_bytes=20 * MIB, job_id="job-dup")
        r2 = self.guard.reconcile(d.reservation_id, actual_billed_bytes=20 * MIB, job_id="job-dup")
        self.assertFalse(r1.duplicate_ignored)
        self.assertTrue(r2.duplicate_ignored)
        self.assertEqual(r2.daily_confirmed_billed_bytes, 20 * MIB)

    def test_13_daily_reset_on_new_utc_day(self) -> None:
        d1 = self.guard.reserve(dataset_id="nova_retail", estimated_floor_bytes=40 * MIB)
        self.guard.reconcile(d1.reservation_id, actual_billed_bytes=40 * MIB, job_id="job-d1")
        self.day = "2026-12-30"
        snap = self.guard.get_snapshot()
        self.assertEqual(snap["confirmed_billed_bytes"], 0)
        self.assertEqual(snap["remaining_available_bytes"], 10 * GIB_BYTES)

    def test_14_multiple_guard_instances_simulate_multiple_sessions(self) -> None:
        s1 = DailyBudgetGuard(SQLiteBudgetStore(self.db_path), daily_limit_bytes=100 * MIB, today_fn=lambda: self.day)
        s2 = DailyBudgetGuard(SQLiteBudgetStore(self.db_path), daily_limit_bytes=100 * MIB, today_fn=lambda: self.day)
        d1 = s1.reserve(dataset_id="nova_retail", estimated_floor_bytes=60 * MIB)
        s1.reconcile(d1.reservation_id, actual_billed_bytes=60 * MIB, job_id="s1-j1")
        snap2 = s2.get_snapshot()
        self.assertEqual(snap2["confirmed_billed_bytes"], 60 * MIB)
        self.assertEqual(snap2["remaining_available_bytes"], 40 * MIB)

    def test_15_warning_and_exhausted_thresholds(self) -> None:
        g = DailyBudgetGuard(
            SQLiteBudgetStore(self.db_path),
            daily_limit_bytes=100 * MIB,
            thresholds=BudgetThresholds(monitor_pct=50, warning_pct=70, high_usage_pct=85, exhausted_pct=100),
            today_fn=lambda: self.day,
        )
        r1 = g.reserve(dataset_id="nova_retail", estimated_floor_bytes=40 * MIB)
        self.assertEqual(r1.budget_state, "NORMAL")
        r2 = g.reserve(dataset_id="sidra_bank", estimated_floor_bytes=15 * MIB)
        self.assertEqual(r2.budget_state, "MONITOR")
        r3 = g.reserve(dataset_id="sidra_packaging", estimated_floor_bytes=20 * MIB)
        self.assertEqual(r3.budget_state, "WARNING")
        r4 = g.reserve(dataset_id="nova_retail", estimated_floor_bytes=15 * MIB)
        self.assertEqual(r4.budget_state, "HIGH_USAGE")
        r5 = g.reserve(dataset_id="sidra_bank", estimated_floor_bytes=10 * MIB)
        self.assertEqual(r5.budget_state, "EXHAUSTED")

    def test_16_utc_midnight_reset_when_local_date_differs(self) -> None:
        ist = timezone(timedelta(hours=5, minutes=30))
        # Local time (IST) is already 2026-12-30, while UTC is still 2026-12-29
        t_before_1 = datetime(2026, 12, 30, 5, 0, 0, tzinfo=ist)  # 2026-12-29 23:30:00 UTC
        t_before_2 = datetime(2026, 12, 30, 5, 29, 59, tzinfo=ist)  # 2026-12-29 23:59:59 UTC
        t_after = datetime(2026, 12, 30, 5, 30, 1, tzinfo=ist)  # 2026-12-30 00:00:01 UTC

        g = DailyBudgetGuard(SQLiteBudgetStore(self.db_path), daily_limit_bytes=100 * MIB)

        def _fake_now(tz: timezone | None = None) -> datetime:
            return current_time.astimezone(tz) if tz is not None else current_time

        current_time = t_before_1
        with mock.patch.object(dbg, "datetime") as mock_dt:
            mock_dt.now.side_effect = _fake_now
            r1 = g.reserve(dataset_id="nova_retail", estimated_floor_bytes=40 * MIB, user_id="u1")
            self.assertTrue(r1.allowed)
            self.assertEqual(r1.date_utc, "2026-12-29")
            rec1 = g.reconcile(r1.reservation_id, actual_billed_bytes=40 * MIB, job_id="job-utc-1")
            self.assertEqual(rec1.date_utc, "2026-12-29")

            # Reserve just before midnight UTC (already next day in IST)
            current_time = t_before_2
            r_cross = g.reserve(dataset_id="sidra_bank", estimated_floor_bytes=20 * MIB, user_id="u2")
            self.assertEqual(r_cross.date_utc, "2026-12-29")
            snap_still_same_utc = g.get_snapshot()
            self.assertEqual(snap_still_same_utc["date_utc"], "2026-12-29")
            self.assertEqual(snap_still_same_utc["reset_timezone"], DAILY_RESET_TIMEZONE)
            self.assertIn("Pacific Time", snap_still_same_utc["reset_policy"])
            self.assertEqual(snap_still_same_utc["confirmed_billed_bytes"], 40 * MIB)
            self.assertEqual(snap_still_same_utc["active_reserved_bytes"], 20 * MIB)

            # Cross midnight UTC: new UTC day starts clean; late reconciliation stays on 2026-12-29
            current_time = t_after
            rec_cross = g.reconcile(r_cross.reservation_id, actual_billed_bytes=20 * MIB, job_id="job-utc-cross")
            self.assertEqual(rec_cross.date_utc, "2026-12-29")
            self.assertEqual(rec_cross.daily_confirmed_billed_bytes, 60 * MIB)

            snap_new_day = g.get_snapshot()
            self.assertEqual(snap_new_day["date_utc"], "2026-12-30")
            self.assertEqual(snap_new_day["confirmed_billed_bytes"], 0)
            self.assertEqual(snap_new_day["active_reserved_bytes"], 0)
            self.assertEqual(snap_new_day["remaining_available_bytes"], 100 * MIB)
            self.assertFalse(snap_new_day["is_over_budget"])

            snap_prev_day = g.get_snapshot(date_utc="2026-12-29")
            self.assertEqual(snap_prev_day["confirmed_billed_bytes"], 60 * MIB)
            self.assertEqual(snap_prev_day["active_reserved_bytes"], 0)

    def test_17_two_active_reservations_overage_on_first_keeps_second_and_blocks_new(self) -> None:
        g = DailyBudgetGuard(SQLiteBudgetStore(self.db_path), daily_limit_bytes=100 * MIB, today_fn=lambda: self.day)
        r1 = g.reserve(dataset_id="nova_retail", estimated_floor_bytes=40 * MIB, user_id="alice")
        r2 = g.reserve(dataset_id="sidra_bank", estimated_floor_bytes=40 * MIB, user_id="bob")
        self.assertTrue(r1.allowed and r2.allowed)

        # First query actual billing (80 MiB) exceeds its 40 MiB reservation;
        # committed total = 80 MiB confirmed + 40 MiB active (R2) = 120 MiB > 100 MiB limit.
        rec1 = g.reconcile(r1.reservation_id, actual_billed_bytes=80 * MIB, job_id="job-r1-over")
        self.assertEqual(rec1.status, "RECONCILED")
        self.assertEqual(rec1.overage_above_reservation_bytes, 40 * MIB)
        self.assertEqual(rec1.daily_confirmed_billed_bytes, 80 * MIB)
        self.assertEqual(rec1.daily_active_reserved_bytes, 40 * MIB)
        self.assertEqual(rec1.daily_confirmed_overage_bytes, 0)
        self.assertEqual(rec1.daily_committed_overage_bytes, 20 * MIB)
        self.assertTrue(rec1.is_daily_over_budget)
        self.assertEqual(rec1.remaining_available_bytes, 0)
        self.assertEqual(rec1.budget_state, "EXHAUSTED")

        snap = g.get_snapshot()
        self.assertEqual(snap["confirmed_billed_bytes"], 80 * MIB)
        self.assertEqual(snap["active_reserved_bytes"], 40 * MIB)
        self.assertEqual(snap["committed_bytes"], 120 * MIB)
        self.assertEqual(snap["confirmed_overage_bytes"], 0)
        self.assertEqual(snap["committed_overage_bytes"], 20 * MIB)
        self.assertTrue(snap["is_over_budget"])
        self.assertEqual(snap["budget_state"], "EXHAUSTED")

        # New reservation is blocked immediately once exhausted
        r3 = g.reserve(dataset_id="sidra_packaging", estimated_floor_bytes=10 * MIB, user_id="carol")
        self.assertFalse(r3.allowed)
        self.assertEqual(r3.reason_code, "BUDGET_EXHAUSTED")
        self.assertEqual(r3.active_reserved_bytes, 40 * MIB)  # R2 untouched

        # Duplicate reconcile or attempted release of R1 must be ignored (no double-counting / wrong release)
        dup1 = g.reconcile(r1.reservation_id, actual_billed_bytes=80 * MIB, job_id="job-r1-over")
        self.assertTrue(dup1.duplicate_ignored)
        rel1 = g.release(r1.reservation_id, reason="should_ignore_already_reconciled")
        self.assertTrue(rel1.duplicate_ignored)
        self.assertEqual(rel1.status, "RECONCILED")
        self.assertEqual(rel1.daily_confirmed_billed_bytes, 80 * MIB)
        self.assertEqual(rel1.daily_active_reserved_bytes, 40 * MIB)

        # Second reservation finishes normally at its 40 MiB estimate -> confirmed becomes 120 MiB
        rec2 = g.reconcile(r2.reservation_id, actual_billed_bytes=40 * MIB, job_id="job-r2-ok")
        self.assertFalse(rec2.duplicate_ignored)
        self.assertEqual(rec2.daily_confirmed_billed_bytes, 120 * MIB)
        self.assertEqual(rec2.daily_active_reserved_bytes, 0)
        self.assertEqual(rec2.daily_confirmed_overage_bytes, 20 * MIB)
        self.assertEqual(rec2.daily_committed_overage_bytes, 20 * MIB)
        self.assertTrue(rec2.is_daily_over_budget)
        self.assertEqual(rec2.budget_state, "EXHAUSTED")

        # Duplicate reconcile of R2 ignored; totals unchanged
        dup2 = g.reconcile(r2.reservation_id, actual_billed_bytes=40 * MIB, job_id="job-r2-ok")
        self.assertTrue(dup2.duplicate_ignored)
        snap_final = g.get_snapshot()
        self.assertEqual(snap_final["confirmed_billed_bytes"], 120 * MIB)
        self.assertEqual(snap_final["active_reserved_bytes"], 0)
        self.assertEqual(snap_final["confirmed_overage_bytes"], 20 * MIB)
        self.assertEqual(snap_final["committed_overage_bytes"], 20 * MIB)
        self.assertTrue(snap_final["is_over_budget"])

    def test_18_two_active_reservations_overage_on_first_then_second_fails_releases_only_second(self) -> None:
        g = DailyBudgetGuard(SQLiteBudgetStore(self.db_path), daily_limit_bytes=100 * MIB, today_fn=lambda: self.day)
        r1 = g.reserve(dataset_id="nova_retail", estimated_floor_bytes=40 * MIB)
        r2 = g.reserve(dataset_id="sidra_packaging", estimated_floor_bytes=40 * MIB)

        rec1 = g.reconcile(r1.reservation_id, actual_billed_bytes=85 * MIB, job_id="job-r1-over-85")
        self.assertTrue(rec1.is_daily_over_budget)
        self.assertEqual(rec1.daily_committed_overage_bytes, 25 * MIB)
        self.assertEqual(rec1.daily_active_reserved_bytes, 40 * MIB)

        # R2 fails: release only R2, keeping R1's 85 MiB confirmed usage intact
        rel2 = g.release(r2.reservation_id, reason="bq_timeout")
        self.assertFalse(rel2.duplicate_ignored)
        self.assertEqual(rel2.status, "RELEASED")
        self.assertEqual(rel2.released_delta_bytes, 40 * MIB)
        self.assertEqual(rel2.daily_confirmed_billed_bytes, 85 * MIB)
        self.assertEqual(rel2.daily_active_reserved_bytes, 0)
        self.assertEqual(rel2.daily_confirmed_overage_bytes, 0)
        self.assertEqual(rel2.daily_committed_overage_bytes, 0)
        self.assertFalse(rel2.is_daily_over_budget)
        self.assertEqual(rel2.remaining_available_bytes, 15 * MIB)
        self.assertEqual(rel2.budget_state, "HIGH_USAGE")

        # Duplicate release of R2 ignored
        rel2_dup = g.release(r2.reservation_id, reason="retry_release")
        self.assertTrue(rel2_dup.duplicate_ignored)
        self.assertEqual(rel2_dup.released_delta_bytes, 0)
        self.assertEqual(rel2_dup.daily_confirmed_billed_bytes, 85 * MIB)

    def test_19_single_query_confirmed_overage_reported_in_snapshot_and_reconciliation(self) -> None:
        g = DailyBudgetGuard(SQLiteBudgetStore(self.db_path), daily_limit_bytes=60 * MIB, today_fn=lambda: self.day)
        r1 = g.reserve(dataset_id="sidra_packaging", estimated_floor_bytes=40 * MIB)
        rec = g.reconcile(r1.reservation_id, actual_billed_bytes=75 * MIB, job_id="job-single-over")
        self.assertEqual(rec.overage_above_reservation_bytes, 35 * MIB)
        self.assertEqual(rec.daily_confirmed_overage_bytes, 15 * MIB)
        self.assertEqual(rec.daily_committed_overage_bytes, 15 * MIB)
        self.assertTrue(rec.is_daily_over_budget)
        snap = g.get_snapshot()
        self.assertEqual(snap["confirmed_overage_bytes"], 15 * MIB)
        self.assertEqual(snap["committed_overage_bytes"], 15 * MIB)
        self.assertTrue(snap["is_over_budget"])
        self.assertEqual(snap["remaining_available_bytes"], 0)
        self.assertEqual(snap["budget_state"], "EXHAUSTED")


if __name__ == "__main__":
    unittest.main()
