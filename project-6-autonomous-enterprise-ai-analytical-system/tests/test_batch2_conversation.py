"""Focused Batch 2 offline tests for conversational flow, clarification, follow-ups, and UX separation."""

from __future__ import annotations

import py_compile
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from context.conversation_controller import (
    assess_user_message,
    business_status_label,
    friendly_error_message,
)
from projects.contracts import AnalyticsRequest, AnalyticsResponse, StageResult, ValidationStateRecord
from ui_formatter import format_analytics_response


class TestBatch2Conversation(unittest.TestCase):
    def test_01_clear_question_executes_without_clarification(self) -> None:
        d = assess_user_message("What was the sales revenue in the South region during the first half of 2025?")
        self.assertEqual(d.action, "execute")
        self.assertIsNone(d.new_pending)

    def test_02_clarification_sequence_resolves_original_question(self) -> None:
        d1 = assess_user_message("Which region performed best?")
        self.assertEqual(d1.action, "clarify")
        self.assertIsNotNone(d1.new_pending)

        d2 = assess_user_message("By sales revenue in H1 2025", pending=d1.new_pending)
        self.assertEqual(d2.action, "clarify_resolved")
        self.assertTrue(d2.clear_pending)
        self.assertIn("Which region performed best?", d2.resolved_question)
        self.assertIn("By sales revenue in H1 2025", d2.resolved_question)

    def test_03_cancel_clears_pending_clarification(self) -> None:
        d1 = assess_user_message("How is our inventory performing?")
        self.assertEqual(d1.action, "clarify")
        d_cancel = assess_user_message("cancel", pending=d1.new_pending)
        self.assertEqual(d_cancel.action, "cancel")
        self.assertTrue(d_cancel.clear_pending)

    def test_04_follow_up_and_correction_preserve_prior_context(self) -> None:
        orig = "What was the sales revenue across regions in H1 2025?"
        f1 = assess_user_message("What about only the South region?", last_question=orig)
        self.assertEqual(f1.action, "execute")
        self.assertEqual(f1.follow_up_type, "follow_up")
        self.assertIn(orig, f1.resolved_question)
        self.assertIn("South region", f1.resolved_question)

        f2 = assess_user_message("Use fulfilled orders only", last_question=orig)
        self.assertEqual(f2.action, "execute")
        self.assertIn("fulfilled orders only", f2.resolved_question)

    def test_05_multi_requirement_question_stays_intact_without_auto_split(self) -> None:
        d = assess_user_message("Which region performed best, and which products generated the highest revenue?")
        self.assertEqual(d.action, "execute")
        self.assertEqual(d.resolved_question, "Which region performed best, and which products generated the highest revenue?")
        self.assertEqual(d.sub_questions, [])

    def test_06_unanswerable_question_does_not_execute_sql(self) -> None:
        d = assess_user_message("Forecast next year's advertising profitability using campaign performance.")
        self.assertEqual(d.action, "unanswerable")

    def test_07_total_sales_without_period_discloses_assumption(self) -> None:
        d = assess_user_message("What were our total sales?")
        self.assertEqual(d.action, "execute")
        self.assertTrue(d.assumptions)

    def test_08_friendly_error_messages_hide_raw_json(self) -> None:
        msg = friendly_error_message("503 UNAVAILABLE {'error': {'code': 503}}")
        self.assertNotIn("{'error'", msg)
        self.assertIn("temporarily busy", msg.lower())

        cap_msg = friendly_error_message("exceeds max_bytes_billed (104857600)")
        self.assertIn("safety limit", cap_msg.lower())

    def test_09_business_status_labels_and_formatter(self) -> None:
        self.assertEqual(business_status_label("ANSWERED"), "Answered")
        self.assertEqual(business_status_label("ANSWERED_WITH_CAVEATS"), "Answered with notes")
        self.assertEqual(business_status_label("ANSWERED_WITH_CONCERNS"), "Answered with notes")
        self.assertEqual(business_status_label("ANSWERED_ZERO_ROWS"), "No matching data")
        self.assertEqual(business_status_label("BLOCKED_OR_FAILED"), "Unable to complete")

        resp = AnalyticsResponse(
            request=AnalyticsRequest("Revenue?", "nova_retail"),
            overall_status="Completed",
            stage_results={"P4": StageResult("P4", "Completed", output={"rows": []})},
            validation_state=ValidationStateRecord({"dqf_checks": "UNAVAILABLE", "rv_checks": "UNAVAILABLE"}, "NONE_REQUIRED", "HELD_UNRESOLVED"),
        )
        view = format_analytics_response(resp, formal_p5_applicable=False)
        self.assertEqual(view["business_status_label"], "No matching data")

    def test_10_app_py_compiles_and_separates_business_and_technical_views(self) -> None:
        py_compile.compile(str(ROOT / "app.py"), doraise=True)
        src = (ROOT / "app.py").read_text(encoding="utf-8")
        self.assertIn("Ask Analytics", src)
        self.assertIn("Technical & Governance", src)
        self.assertIn("Admin Usage", src)
        self.assertIn("st.chat_input", src)
        self.assertIn("st.chat_message", src)
        self.assertIn("st.spinner", src)
        self.assertIn("STARTER_QUESTIONS", src)
        self.assertIn("friendly_error_message", src)
        self.assertIn("assess_user_message", src)
        # Ensure NEW-15 admin protection and Live Mode default remain intact
        self.assertIn("value=False", src)
        self.assertIn("post_p4_validator=None", src)
        self.assertIn("run_ad_hoc_checks", src)
        self.assertIn("ADMIN_PASSWORD_HASH", src)


if __name__ == "__main__":
    unittest.main()
