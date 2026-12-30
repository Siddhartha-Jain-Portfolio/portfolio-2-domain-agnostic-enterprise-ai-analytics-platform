"""Stage 5 M3-M5 comprehensive offline test suite.

Covers:
- SupabaseBudgetStore (BudgetStoreProtocol) & SupabaseUsageStore with fake transactional PG conn.
- PublicControlsManager auth, validation bounds, audit log, 20s cache & multi-instance sharing.
- True rolling 60-second RPM boundary protection (no fixed-minute bucket burst).
- Concurrent question, RPM, and TPM races across multiple threads/instances.
- Retries consuming additional RPM, TPM, and daily attempts.
- TPM estimation formula (UTF-8 / 2.2 + 256 + 4096) & MAX_OUTPUT_TOKENS parity.
- Truncated finish_reason (MAX_TOKENS) rejection.
- Token reconciliation (incl. thoughts_token_count) vs UNCERTAIN hold on timeout/missing metadata.
- Live knowledge calls passing through the same shared rate limiter.
- Shared DB outage fail-closed behaviour & restart persistence.
"""

from __future__ import annotations

import json
import secrets
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from connections.cloud_budget_store import SupabaseBudgetStore, SupabaseUsageStore
from connections.gemini_client import GeminiClient, MAX_OUTPUT_TOKENS as GEMINI_MAX_OUTPUT
from connections.usage_logger import AdminSessionManager, UsageEvent, UsageLogger, hash_admin_password
from context.enterprise_registry import resolve_enterprise_profile
from context.knowledge_responder import answer_enterprise_knowledge_question
from context.public_controls import (
    MAX_OUTPUT_TOKENS,
    PublicControlError,
    PublicControlsManager,
    SQLitePublicControlsStore,
    estimate_gemini_tokens,
    extract_gemini_usage_tokens,
)


class _FakePGCursor:
    """Minimal transactional fake cursor exercising SupabaseBudgetStore / SupabaseUsageStore SQL paths."""

    def __init__(self, state: dict) -> None:
        self._state = state
        self._last_row = None
        self._last_rows = []
        self.queries: list[str] = []

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def execute(self, sql: str, params=()):
        s = " ".join(sql.split())
        self.queries.append(s)
        self._state["all_queries"].append(s)
        if s.startswith("SELECT pg_advisory_xact_lock"):
            self._last_row = (1,)
        elif "FROM budget_reservations WHERE date_utc =" in s:
            d = params[0]
            rows = [r for r in self._state["reservations"].values() if r["date_utc"] == d]
            conf = sum(r["confirmed_billed_bytes"] or 0 for r in rows if r["status"] == "RECONCILED")
            resv = sum(r["reserved_bytes"] for r in rows if r["status"] == "RESERVED")
            self._last_row = (conf, resv)
        elif s.startswith("INSERT INTO budget_reservations"):
            rid, date_utc, ds, uid, purp, est, resv, created, updated = params
            self._state["reservations"][rid] = {
                "reservation_id": rid,
                "date_utc": date_utc,
                "dataset_id": ds,
                "user_id": uid,
                "purpose": purp,
                "estimated_floor_bytes": est,
                "reserved_bytes": resv,
                "confirmed_billed_bytes": None,
                "job_id": None,
                "cached": False,
                "status": "RESERVED",
                "note": None,
                "created_at_utc": created,
                "updated_at_utc": updated,
            }
        elif "FROM budget_reservations WHERE reservation_id =" in s:
            r = self._state["reservations"].get(params[0])
            self._last_row = (r["date_utc"], r["reserved_bytes"], r["confirmed_billed_bytes"], r["status"]) if r else None
        elif "UPDATE budget_reservations SET status = 'RECONCILED'" in s:
            actual, job_id, cached, note, updated, rid = params
            r = self._state["reservations"][rid]
            r.update({"status": "RECONCILED", "confirmed_billed_bytes": actual, "job_id": job_id, "cached": cached, "note": note, "updated_at_utc": updated})
        elif "UPDATE budget_reservations SET status = 'RELEASED'" in s:
            reason, updated, rid = params
            r = self._state["reservations"][rid]
            r.update({"status": "RELEASED", "confirmed_billed_bytes": 0, "note": reason, "updated_at_utc": updated})
        elif s.startswith("INSERT INTO usage_events"):
            eid = params[0]
            if eid not in self._state["events"]:
                self._state["events"][eid] = {
                    "event_id": eid, "timestamp_utc": params[1], "project_id": params[2],
                    "dataset_id": params[3], "operation_type": params[4], "purpose": params[5],
                    "job_id": params[6], "total_bytes_processed": params[7], "total_bytes_billed": params[8],
                    "estimated_cost_usd": params[9], "status": params[10], "error_message": params[11],
                    "sync_status": "synced", "retry_count": 0, "last_error": None,
                }
        elif "FROM usage_events ORDER BY timestamp_utc DESC" in s:
            lim = int(params[0])
            ev = sorted(self._state["events"].values(), key=lambda x: x["timestamp_utc"], reverse=True)[:lim]
            cols = [
                "event_id", "timestamp_utc", "project_id", "dataset_id", "operation_type",
                "purpose", "job_id", "total_bytes_processed", "total_bytes_billed",
                "estimated_cost_usd", "status", "error_message", "sync_status",
                "retry_count", "last_error",
            ]
            self._last_rows = [tuple(e[c] for c in cols) for e in ev]
        elif "operation_type = 'sql_query'" in s:
            ym = params[0]
            ev = [e for e in self._state["events"].values() if e["timestamp_utc"][:7] == ym and e["operation_type"] == "sql_query"]
            self._last_row = (
                len(ev),
                sum(e["total_bytes_processed"] or 0 for e in ev),
                sum(e["total_bytes_billed"] or 0 for e in ev),
            )
        elif "operation_type != 'sql_query'" in s:
            ym = params[0]
            counts: dict[str, int] = {}
            for e in self._state["events"].values():
                if e["timestamp_utc"][:7] == ym and e["operation_type"] != "sql_query":
                    counts[e["operation_type"]] = counts.get(e["operation_type"], 0) + 1
            self._last_rows = list(counts.items())

    def fetchone(self):
        return self._last_row

    def fetchall(self):
        return list(self._last_rows)


class _FakePGConn:
    def __init__(self, state: dict) -> None:
        self._state = state

    def cursor(self):
        return _FakePGCursor(self._state)

    def commit(self):
        return None

    def rollback(self):
        return None

    def close(self):
        return None


class _BrokenControlsStore:
    def get_settings(self):
        raise RuntimeError("supabase paused")

    def save_settings_and_audit(self, *_args, **_kwargs):
        raise RuntimeError("supabase paused")

    def get_audit_log(self, limit: int = 50):
        raise RuntimeError("supabase paused")

    def reserve_question(self, **_kwargs):
        raise RuntimeError("supabase paused")

    def reserve_gemini_attempt(self, **_kwargs):
        raise RuntimeError("supabase paused")

    def reconcile_gemini_attempt(self, **_kwargs):
        raise RuntimeError("supabase paused")

    def get_usage_snapshot(self, **_kwargs):
        raise RuntimeError("supabase paused")


class TestStage5M3M4M5(unittest.TestCase):
    def _make_admin(self):
        pw = secrets.token_urlsafe(16)
        auth = AdminSessionManager(password_hash=hash_admin_password(pw))
        return auth, auth.login(pw)

    def test_01_supabase_budget_and_usage_adapters_full_lifecycle(self) -> None:
        state = {"reservations": {}, "events": {}, "all_queries": []}
        conn_fn = lambda _dsn: _FakePGConn(state)
        bstore = SupabaseBudgetStore("postgresql://fake", connect_fn=conn_fn)

        ok, conf, resv = bstore.reserve_atomic(
            reservation_id="r1",
            date_utc="2026-12-30",
            daily_limit_bytes=100 * 1024 * 1024,
            dataset_id="nova_retail",
            user_id="u1",
            estimated_floor_bytes=20 * 1024 * 1024,
            purpose="readonly_sql_execution",
        )
        self.assertTrue(ok)
        self.assertEqual(resv, 20 * 1024 * 1024)
        self.assertTrue(any("pg_advisory_xact_lock" in q for q in state["all_queries"]))

        rec = bstore.reconcile_atomic(reservation_id="r1", actual_billed_bytes=15 * 1024 * 1024, job_id="j1", cached=False)
        self.assertEqual(rec["daily_confirmed"], 15 * 1024 * 1024)
        dup = bstore.reconcile_atomic(reservation_id="r1", actual_billed_bytes=99 * 1024 * 1024, job_id="j1", cached=False)
        self.assertTrue(dup["duplicate_ignored"])
        self.assertEqual(dup["daily_confirmed"], 15 * 1024 * 1024)

        bstore.reserve_atomic(
            reservation_id="r2", date_utc="2026-12-30", daily_limit_bytes=100 * 1024 * 1024,
            dataset_id="sidra_bank", user_id="u2", estimated_floor_bytes=10 * 1024 * 1024, purpose="test",
        )
        rel = bstore.release_atomic(reservation_id="r2", reason="failed")
        self.assertEqual(rel["status"], "RELEASED")
        self.assertEqual(bstore.get_totals("2026-12-30"), (15 * 1024 * 1024, 0))

        # UsageLogger wired to SupabaseUsageStore
        auth, tok = self._make_admin()
        ustore = SupabaseUsageStore("postgresql://fake", connect_fn=conn_fn)
        ul = UsageLogger(admin_auth=auth, cloud_store=ustore)
        ok_log, _ = ul.log_event_safe(
            UsageEvent(
                project_id="portfolio-2-enterprise-ai", dataset_id="nova_retail",
                operation_type="sql_query", purpose="test", status="Passed",
                job_id="j1", total_bytes_processed=15 * 1024 * 1024, total_bytes_billed=15 * 1024 * 1024,
                timestamp_utc="2026-12-30T10:00:00Z",
            )
        )
        self.assertTrue(ok_log)
        self.assertEqual(len(ul.get_usage_records(tok)), 1)
        summary = ul.get_monthly_summary(tok, "2026-12")
        self.assertEqual(summary["sql_query_count"], 1)
        self.assertEqual(summary["total_bytes_billed"], 15 * 1024 * 1024)

    def test_02_public_controls_auth_validation_audit_and_cache(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            db = Path(td) / "ctrl.sqlite"
            store = SQLitePublicControlsStore(db)
            mgr1 = PublicControlsManager(store=store, cache_ttl_seconds=60.0)
            mgr2 = PublicControlsManager(store=SQLitePublicControlsStore(db), cache_ttl_seconds=0.0)
            auth, tok = self._make_admin()

            # Default safe-closed state
            self.assertFalse(mgr1.get_settings().public_live_queries_enabled)

            # Unauthenticated write rejected
            with self.assertRaises(PermissionError):
                mgr1.update_settings(admin_token=None, admin_auth=auth, updates={"query_cooldown_seconds": 15})

            # Out-of-bounds / locked setting rejected
            with self.assertRaises(ValueError):
                mgr1.update_settings(admin_token=tok, admin_auth=auth, updates={"max_live_questions_per_session": 999})
            with self.assertRaises(ValueError):
                mgr1.update_settings(admin_token=tok, admin_auth=auth, updates={"max_bytes_billed": 1})

            # Valid update writes audit log & invalidates cache immediately
            changes = mgr1.update_settings(
                admin_token=tok,
                admin_auth=auth,
                updates={
                    "public_live_queries_enabled": True,
                    "global_daily_question_limit": 20,
                    "global_daily_gemini_attempt_limit": 100,
                    "rpm_soft_limit": 10,
                    "tpm_soft_limit": 80_000,
                    "query_cooldown_seconds": 15,
                },
                session_ref="admin-test",
            )
            self.assertEqual(len(changes), 6)
            self.assertTrue(mgr1.get_settings().public_live_queries_enabled)
            # Second instance backed by same DB sees updated settings
            self.assertEqual(mgr2.get_settings().query_cooldown_seconds, 15)
            audit = mgr1.get_audit_log(admin_token=tok, admin_auth=auth)
            self.assertEqual(len(audit), 6)
            self.assertTrue(all(a["changed_by_session_ref"] == "admin-test" for a in audit))

    def test_03_rolling_60s_minute_boundary_blocks_burst(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            clock = [58.0]  # 2 seconds before minute rollover!
            mgr = PublicControlsManager(
                store=SQLitePublicControlsStore(Path(td) / "ctrl.sqlite"),
                today_fn=lambda: "2026-12-30",
                now_epoch_fn=lambda: clock[0],
            )
            auth, tok = self._make_admin()
            mgr.update_settings(
                admin_token=tok, admin_auth=auth,
                updates={"public_live_queries_enabled": True, "global_daily_gemini_attempt_limit": 50, "rpm_soft_limit": 2, "tpm_soft_limit": 100_000},
            )
            e1 = mgr.reserve_gemini_attempt(prompt_text="hello")
            e2 = mgr.reserve_gemini_attempt(prompt_text="world")
            mgr.reconcile_gemini_attempt(e1, confirmed_tokens=100)
            mgr.reconcile_gemini_attempt(e2, confirmed_tokens=100)

            # Advance across minute boundary (still only 4 seconds later!) -> MUST BE BLOCKED
            clock[0] = 62.0
            with self.assertRaises(PublicControlError) as ctx:
                mgr.reserve_gemini_attempt(prompt_text="burst")
            self.assertEqual(ctx.exception.reason_code, "RPM_LIMIT_REACHED")

            # Advance past 60s from t=58 -> ALLOWED
            clock[0] = 118.5
            e3 = mgr.reserve_gemini_attempt(prompt_text="after-window")
            self.assertTrue(e3.startswith("gem-"))

    def test_04_concurrent_visitors_and_instances_no_overshoot(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            db = Path(td) / "ctrl.sqlite"
            auth, tok = self._make_admin()
            setup = PublicControlsManager(store=SQLitePublicControlsStore(db), today_fn=lambda: "2026-12-30")
            setup.update_settings(
                admin_token=tok, admin_auth=auth,
                updates={"public_live_queries_enabled": True, "global_daily_question_limit": 1, "global_daily_gemini_attempt_limit": 1, "rpm_soft_limit": 10, "tpm_soft_limit": 100_000},
            )
            q_results: list[bool] = []
            g_results: list[bool] = []
            lock = threading.Lock()

            def try_question():
                m = PublicControlsManager(store=SQLitePublicControlsStore(db), today_fn=lambda: "2026-12-30")
                ok, _ = m.reserve_public_question()
                with lock:
                    q_results.append(ok)

            def try_gemini():
                m = PublicControlsManager(store=SQLitePublicControlsStore(db), today_fn=lambda: "2026-12-30")
                try:
                    m.reserve_gemini_attempt(prompt_text="race")
                    ok = True
                except PublicControlError:
                    ok = False
                with lock:
                    g_results.append(ok)

            threads = [threading.Thread(target=try_question) for _ in range(5)] + [threading.Thread(target=try_gemini) for _ in range(5)]
            for t in threads:
                t.start()
            for t in threads:
                t.join()

            self.assertEqual(q_results.count(True), 1)
            self.assertEqual(g_results.count(True), 1)

    def test_05_retries_reconciliation_uncertain_and_output_cap_parity(self) -> None:
        self.assertEqual(GEMINI_MAX_OUTPUT, MAX_OUTPUT_TOKENS)
        self.assertEqual(MAX_OUTPUT_TOKENS, 4096)
        est_dense = estimate_gemini_tokens("₹1,450,250.75 " * 1000)
        self.assertGreater(est_dense, 4096 + 5000)

        with tempfile.TemporaryDirectory() as td:
            mgr = PublicControlsManager(store=SQLitePublicControlsStore(Path(td) / "ctrl.sqlite"), today_fn=lambda: "2026-12-30")
            auth, tok = self._make_admin()
            mgr.update_settings(
                admin_token=tok, admin_auth=auth,
                updates={"public_live_queries_enabled": True, "global_daily_gemini_attempt_limit": 20, "rpm_soft_limit": 20, "tpm_soft_limit": 100_000, "public_max_retries_per_call": 2},
            )
            gc = GeminiClient.__new__(GeminiClient)
            gc.model = "gemini-3.5-flash-lite"
            gc.max_transient_retries = 2
            gc.retry_delays = (0.0, 0.0)
            gc._sleep_fn = lambda _s: None
            gc._jitter_fn = lambda _a, _b: 0.0
            gc.last_error_info = None
            gc.session_stats = {"calls": 0, "retries": 0, "errors": 0}
            gc.public_controls = mgr

            calls = {"n": 0}

            def flaky():
                calls["n"] += 1
                if calls["n"] < 3:
                    raise RuntimeError("503 Service Unavailable")
                return SimpleNamespace(
                    text='{"ok": true}',
                    candidates=[SimpleNamespace(finish_reason="STOP")],
                    usage_metadata=SimpleNamespace(prompt_token_count=200, candidates_token_count=50, thoughts_token_count=100, total_token_count=350),
                )

            resp = gc._call_with_retry("test_op", flaky, prompt_text="dense json prompt")
            self.assertEqual(extract_gemini_usage_tokens(resp), 350)
            snap = mgr.get_status_snapshot()
            # 2 failed (UNCERTAIN holding full est) + 1 reconciled (350) = 3 attempts & 3 RPM
            self.assertEqual(snap["usage"]["gemini_attempts_today"], 3)
            self.assertEqual(snap["usage"]["rolling_rpm"], 3)
            expected_tpm = 2 * estimate_gemini_tokens("dense json prompt") + 350
            self.assertEqual(snap["usage"]["rolling_tpm"], expected_tpm)

            # Truncated finish_reason rejected
            trunc = SimpleNamespace(candidates=[SimpleNamespace(finish_reason="MAX_TOKENS")])
            self.assertTrue(GeminiClient._is_truncated_response(trunc))

    def test_06_db_outage_fails_closed_and_schema_sql_clean(self) -> None:
        mgr = PublicControlsManager(store=_BrokenControlsStore())
        # Settings read returns safe defaults (disabled)
        self.assertFalse(mgr.get_settings().public_live_queries_enabled)
        # Question & Gemini reservation fail closed
        ok, _ = mgr.reserve_public_question()
        self.assertFalse(ok)
        with self.assertRaises(PublicControlError) as ctx:
            mgr.reserve_gemini_attempt(prompt_text="blocked")
        self.assertEqual(ctx.exception.reason_code, "RATE_LIMITER_UNAVAILABLE")

        # Verify SQL DDL contains all 6 approved tables & zero fixed buckets
        sql_text = (PROJECT_ROOT / "deployment" / "supabase_schema.sql").read_text(encoding="utf-8")
        for tbl in (
            "budget_reservations",
            "usage_events",
            "public_usage_settings",
            "public_settings_audit",
            "global_usage_counters",
            "gemini_rate_events",
        ):
            self.assertIn(f"CREATE TABLE IF NOT EXISTS {tbl}", sql_text)
        self.assertNotIn("gemini_rate_buckets", sql_text)

    def test_07_live_knowledge_call_passes_through_shared_controls(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            mgr = PublicControlsManager(store=SQLitePublicControlsStore(Path(td) / "ctrl.sqlite"), today_fn=lambda: "2026-12-30")
            auth, tok = self._make_admin()
            mgr.update_settings(
                admin_token=tok, admin_auth=auth,
                updates={"public_live_queries_enabled": True, "global_daily_gemini_attempt_limit": 5, "rpm_soft_limit": 5, "tpm_soft_limit": 50_000},
            )
            fake_llm = MagicMock()
            fake_llm.generate_json.side_effect = lambda s, u: (
                mgr.reconcile_gemini_attempt(mgr.reserve_gemini_attempt(prompt_text=f"{s}\n{u}"), confirmed_tokens=400),
                {"answer_markdown": "Currency is INR.", "limitations": []},
            )[1]
            nova_dir = resolve_enterprise_profile("nova_retail", workspace_root=PROJECT_ROOT.parent).domain_folder
            kr = answer_enterprise_knowledge_question("What currency does Nova Retail use?", nova_dir, domain_name="Nova Retail", llm_client=fake_llm)
            self.assertTrue(kr.used_llm)
            self.assertEqual(mgr.get_status_snapshot()["usage"]["gemini_attempts_today"], 1)


if __name__ == "__main__":
    unittest.main()
