"""Offline unit and security tests for MQ5 Day 4 — Streamlit Interface Integration."""

from __future__ import annotations

import py_compile
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from connections.usage_logger import AdminSessionManager, UsageLogger, hash_admin_password
from projects.contracts import AnalyticsRequest, AnalyticsResponse, ErrorRecord, StageResult, ValidationStateRecord
from ui_formatter import (
    format_analytics_response,
    format_secret_status,
    format_validation_state,
    resolve_secret,
    sanitize_usage_records,
)


class TestMQ5Day4Streamlit(unittest.TestCase):
    def test_new07_secret_fallback_and_safe_status(self) -> None:
        # Env wins over st.secrets
        self.assertEqual(resolve_secret("K", env={"K": "env-val"}, st_secrets={"K": "st-val"}), "env-val")
        # Fallback to st.secrets when env missing/blank
        self.assertEqual(resolve_secret("K", env={"K": ""}, st_secrets={"K": "st-val"}), "st-val")
        # Safe status never exposes secret value
        status = format_secret_status("K", env={"K": "super-secret-value"})
        self.assertEqual(status, "Configured")
        self.assertNotIn("super-secret-value", status)
        self.assertEqual(format_secret_status("K", env={}, st_secrets={}), "Missing")

    def test_b02_honest_display_never_invents_zeros(self) -> None:
        # None state -> HELD_UNRESOLVED, all Unavailable
        out_none = format_validation_state(None)
        self.assertEqual(out_none["release_state"], "HELD_UNRESOLVED")
        self.assertEqual(out_none["dqf_count"], "Unavailable")
        self.assertEqual(out_none["rv_count"], "Unavailable")
        self.assertEqual(out_none["confidence_score"], "Unavailable")

        # Held record with None counts -> Unavailable (never "0")
        rec = ValidationStateRecord(
            check_statuses={"dqf": "UNAVAILABLE"},
            correction_status="NONE_REQUIRED",
            release_state="HELD_UNRESOLVED",
            dqf_count=None,
            rv_count=None,
        )
        out_rec = format_validation_state(rec)
        self.assertEqual(out_rec["dqf_count"], "Unavailable")
        self.assertEqual(out_rec["rv_count"], "Unavailable")
        self.assertEqual(out_rec["confidence_score"], "Unavailable")

    def test_new08_pure_formatter_maps_analytics_response(self) -> None:
        resp = AnalyticsResponse(
            request=AnalyticsRequest(user_query="Q", dataset_id="nova_retail"),
            overall_status="Held",
            stage_results={"P1": StageResult("P1", "Completed", validation_performed=True)},
            domain_context_loaded=True,
            domain_document_count=2,
            validation_state=None,
            limitations=["Offline mode"],
            errors=[ErrorRecord("Execution", "P4", "Blocked", recoverable=True)],
        )
        view = format_analytics_response(resp)
        self.assertEqual(view["overall_status"], "Held")
        self.assertEqual(view["validation"]["release_state"], "HELD_UNRESOLVED")
        self.assertEqual(view["stages"][0]["stage"], "P1")
        self.assertEqual(view["errors"][0]["recoverable"], "Yes")

    def test_new15_admin_auth_and_sanitization(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            auth = AdminSessionManager(password_hash=hash_admin_password("pw-123"))
            logger = UsageLogger(db_path=Path(tmp) / "u.sqlite", admin_auth=auth)
            # Missing/forged rejected
            with self.assertRaises(PermissionError):
                logger.get_usage_records(None)
            with self.assertRaises(PermissionError):
                logger.get_usage_records("forged")
            # is_admin=True rejected
            with self.assertRaises(TypeError):
                logger.get_usage_records(None, is_admin=True)  # type: ignore[call-arg]
            # Cloud sync disabled
            tok = auth.login("pw-123")
            self.assertEqual(logger.sync_pending_to_bigquery(tok)["status"], "skipped")
            # Logout invalidates token
            auth.logout(tok)
            with self.assertRaises(PermissionError):
                logger.get_usage_records(tok)

        cleaned = sanitize_usage_records(
            [{"job_id": "j1", "total_bytes_billed": 0, "sql": "SELECT *", "email": "a@b.com"}]
        )
        self.assertEqual(cleaned, [{"job_id": "j1", "total_bytes_billed": 0}])

    def test_app_py_compiles_cleanly(self) -> None:
        py_compile.compile(str(ROOT / "app.py"), doraise=True)


if __name__ == "__main__":
    unittest.main()
