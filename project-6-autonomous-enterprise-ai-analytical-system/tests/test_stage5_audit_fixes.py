"""Stage 5 M2-M6 targeted audit-fix tests (100% offline)."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import app as project_app
from connections.gemini_client import GeminiClient
from context.public_controls import (
    PublicControlsManager,
    SQLitePublicControlsStore,
    SupabasePublicControlsStore,
)


class _RecordingCursor:
    def __init__(self, log: list[str]) -> None:
        self._log = log
        self._row = None

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def execute(self, sql: str, _params=()):
        s = " ".join(sql.split())
        self._log.append(s)
        if "SELECT pg_advisory_xact_lock" in s:
            self._row = (1,)
        elif "SELECT gemini_attempts" in s:
            self._row = (0,)
        elif "SELECT COUNT(*)" in s:
            self._row = (0, 0)
        elif "SELECT live_questions_submitted, gemini_attempts" in s:
            self._row = (0, 0)
        else:
            self._row = None

    def fetchone(self):
        return self._row


class _RecordingConn:
    def __init__(self, log: list[str]) -> None:
        self._log = log

    def cursor(self):
        return _RecordingCursor(self._log)

    def commit(self):
        return None

    def rollback(self):
        return None

    def close(self):
        return None


class TestStage5AuditFixes(unittest.TestCase):
    def test_01_supabase_schema_enables_rls_and_revokes_public_roles(self) -> None:
        sql = (PROJECT_ROOT / "deployment" / "supabase_schema.sql").read_text(encoding="utf-8")
        tables = (
            "budget_reservations",
            "usage_events",
            "public_usage_settings",
            "public_settings_audit",
            "global_usage_counters",
            "gemini_rate_events",
        )
        for tbl in tables:
            self.assertIn(f"ALTER TABLE {tbl} ENABLE ROW LEVEL SECURITY;", sql)
            self.assertIn(f"REVOKE ALL ON TABLE {tbl} FROM anon, authenticated;", sql)
        self.assertIn("REVOKE ALL ON SEQUENCE public_settings_audit_audit_id_seq FROM anon, authenticated;", sql)
        self.assertNotIn("CREATE POLICY", sql.upper())

    def test_02_hosted_mode_refuses_missing_or_invalid_dsn_no_sqlite_fallback(self) -> None:
        for bad_dsn in (None, "", "   ", "sqlite:///local.db", "https://example.supabase.co"):
            ready, err, ul, bg, pc = project_app._init_runtime_stores(
                app_env="hosted",
                supabase_dsn=bad_dsn,
                admin_auth=None,
            )
            self.assertFalse(ready, f"Expected fail-closed for DSN={bad_dsn!r}")
            self.assertIsNotNone(err)
            self.assertIsNone(ul)
            self.assertIsNone(bg)
            self.assertIsNone(pc)

        # Valid postgres DSN wires Supabase stores (never SQLite)
        ready, err, ul, bg, pc = project_app._init_runtime_stores(
            app_env="hosted",
            supabase_dsn="postgresql://user:pass@pooler.supabase.com:6543/postgres",
            admin_auth=None,
        )
        self.assertTrue(ready)
        self.assertIsNone(err)
        self.assertIsNotNone(ul.cloud_store)
        self.assertEqual(type(bg.store).__name__, "SupabaseBudgetStore")
        self.assertEqual(type(pc.store).__name__, "SupabasePublicControlsStore")

        # Local mode preserves SQLite stores
        ready_l, err_l, ul_l, bg_l, pc_l = project_app._init_runtime_stores(
            app_env="local",
            supabase_dsn=None,
            admin_auth=None,
        )
        self.assertTrue(ready_l)
        self.assertIsNone(err_l)
        self.assertIsNone(ul_l.cloud_store)
        self.assertEqual(type(bg_l.store).__name__, "SQLiteBudgetStore")
        self.assertEqual(type(pc_l.store).__name__, "SQLitePublicControlsStore")

    def test_03_supabase_rolling_window_uses_postgres_now(self) -> None:
        log: list[str] = []
        store = SupabasePublicControlsStore("postgresql://fake", connect_fn=lambda _dsn: _RecordingConn(log))
        allowed, code, _ = store.reserve_gemini_attempt(
            event_id="ev-1",
            date_utc="2026-12-30",
            daily_attempt_limit=10,
            rpm_limit=10,
            tpm_limit=100_000,
            estimated_tokens=5000,
            now_epoch=1234.0,
            now_iso="1970-01-01T00:00:00Z",
        )
        self.assertTrue(allowed)
        self.assertEqual(code, "ALLOWED")
        joined = "\n".join(log)
        self.assertIn("NOW() - INTERVAL '60 seconds'", joined)
        self.assertIn("VALUES (%s, NOW(), %s, NULL, 'RESERVED', NOW())", joined)
        self.assertNotIn("1970-01-01T00:00:00Z", joined)

        log.clear()
        store.reconcile_gemini_attempt(event_id="ev-1", confirmed_tokens=300, now_iso="1970-01-01T00:00:00Z")
        self.assertIn("updated_at_utc = NOW()", log[0])

        log.clear()
        store.get_usage_snapshot(date_utc="2026-12-30", now_epoch=1234.0)
        self.assertIn("NOW() - INTERVAL '60 seconds'", "\n".join(log))

    def test_04_non_structured_summary_rejects_truncated_output(self) -> None:
        gc = GeminiClient.__new__(GeminiClient)
        gc.model = "gemini-3.5-flash-lite"
        gc.max_transient_retries = 0
        gc.retry_delays = (0.0,)
        gc._sleep_fn = lambda _s: None
        gc._jitter_fn = lambda _a, _b: 0.0
        gc.last_error_info = None
        gc.session_stats = {"calls": 0, "retries": 0, "errors": 0}
        gc.public_controls = None
        gc._client = MagicMock()
        gc._client.models.generate_content.return_value = SimpleNamespace(
            text="Partial cut off summary",
            candidates=[SimpleNamespace(finish_reason="MAX_TOKENS")],
        )
        with self.assertRaises(ValueError) as ctx:
            gc.summarize_analytical_result("Q", "SELECT 1", [{"a": 1}], "N/A", return_structured=False)
        self.assertIn("truncated", str(ctx.exception).lower())

    def test_05_generate_json_respects_public_max_retries_zero(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            mgr = PublicControlsManager(store=SQLitePublicControlsStore(Path(td) / "ctrl.sqlite"), today_fn=lambda: "2026-12-30")
            mgr.store.save_settings_and_audit(
                {
                    "public_live_queries_enabled": True,
                    "global_daily_gemini_attempt_limit": 20,
                    "rpm_soft_limit": 20,
                    "tpm_soft_limit": 200_000,
                    "public_max_retries_per_call": 0,
                },
                session_ref="test",
                now_iso="2026-12-30T00:00:00Z",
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
            gc._client = MagicMock()
            gc._client.models.generate_content.side_effect = RuntimeError("503 Service Unavailable")
            with self.assertRaises(RuntimeError):
                gc.generate_json("sys", "usr")
            # public_max_retries_per_call=0 -> exactly 1 gated HTTP attempt!
            self.assertEqual(mgr.get_status_snapshot()["usage"]["gemini_attempts_today"], 1)


if __name__ == "__main__":
    unittest.main()
