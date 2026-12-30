"""Focused offline tests for Batch 3 surgical corrections."""

from __future__ import annotations

import inspect
import py_compile
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from connections.gemini_client import GeminiClient
from engines.p4_engine import P4Engine
from projects.contracts import StageResult
from validation.ad_hoc_validator import run_ad_hoc_checks


class TestBatch3Fixes(unittest.TestCase):
    def test_01_generate_json_happy_path_single_call(self) -> None:
        client = GeminiClient()
        fake = MagicMock()
        fake.models.generate_content.return_value = SimpleNamespace(text='{"ok": true}')
        client._client = fake

        res = client.generate_json("sys", "usr")
        self.assertEqual(res, {"ok": True})
        self.assertEqual(fake.models.generate_content.call_count, 1)

    def test_02_generate_json_single_retry_on_decode_error_then_succeeds_or_raises(self) -> None:
        client = GeminiClient()
        fake_recover = MagicMock()
        fake_recover.models.generate_content.side_effect = [
            SimpleNamespace(text="{bad_key: 1}"),
            SimpleNamespace(text='{"good_key": 1}'),
        ]
        client._client = fake_recover
        self.assertEqual(client.generate_json("sys", "usr"), {"good_key": 1})
        self.assertEqual(fake_recover.models.generate_content.call_count, 2)

        fake_still_bad = MagicMock()
        fake_still_bad.models.generate_content.side_effect = [
            SimpleNamespace(text="{bad: 1}"),
            SimpleNamespace(text="{still_bad: 2}"),
        ]
        client._client = fake_still_bad
        with self.assertRaises(ValueError):
            client.generate_json("sys", "usr")
        self.assertEqual(fake_still_bad.models.generate_content.call_count, 2)

    def test_03_p4_enum_literal_grounding_prompt_without_hardcoding(self) -> None:
        src = inspect.getsource(P4Engine.run)
        self.assertIn("categorical/enum string literals", src)
        self.assertIn("do NOT invent status or category literals", src)
        self.assertNotIn("APPROVED", src)
        self.assertNotIn("REFUNDED", src)

    def test_04_all_null_aggregate_distinguished_from_zero_and_empty(self) -> None:
        p4_null = StageResult("P4", "Completed", output={"rows": [{"total_sales": None}], "bytes_billed": 1024})
        rep_null = run_ad_hoc_checks("Total sales?", p4_null)
        null_chk = next(c for c in rep_null.checks if c.check_id == "ADHOC-NULLS")
        self.assertEqual(null_chk.status, "WARN")
        self.assertTrue(null_chk.details.get("all_null_aggregate"))
        self.assertIn("do not treat NULL as 0", null_chk.summary)

        # Genuine numeric 0 is PASS, NOT all-NULL aggregate
        p4_zero = StageResult("P4", "Completed", output={"rows": [{"total_sales": 0.0}], "bytes_billed": 1024})
        rep_zero = run_ad_hoc_checks("Total sales?", p4_zero)
        self.assertEqual(next(c for c in rep_zero.checks if c.check_id == "ADHOC-NULLS").status, "PASS")

    def test_05_app_py_immediate_chat_echo_and_duplicate_guard(self) -> None:
        py_compile.compile(str(ROOT / "app.py"), doraise=True)
        src = (ROOT / "app.py").read_text(encoding="utf-8")
        self.assertIn("last_turn_in_flight", src)
        self.assertIn('with st.chat_message("user"):', src)
        echo_idx = src.index('with st.chat_message("user"):')
        spin_idx = src.index('with st.spinner("Analysing your question..."):', echo_idx)
        self.assertLess(echo_idx, spin_idx)


if __name__ == "__main__":
    unittest.main()
