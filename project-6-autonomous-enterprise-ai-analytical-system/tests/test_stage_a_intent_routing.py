"""Stage A independent offline tests for domain-agnostic Question Intent Classification."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from context.conversation_controller import assess_user_message, classify_question_intent


class TestStageAIntentRouting(unittest.TestCase):
    def test_analytical_questions(self) -> None:
        self.assertEqual(classify_question_intent("How many fulfilled orders were recorded in H1 2025?"), "analytical")
        self.assertEqual(classify_question_intent("What was the total sales revenue by region last quarter?"), "analytical")

    def test_knowledge_questions(self) -> None:
        self.assertEqual(classify_question_intent("What currency does the company use for reporting?"), "knowledge")
        self.assertEqual(classify_question_intent("Which timezone should be used for order timestamps?"), "knowledge")
        self.assertEqual(classify_question_intent("What benchmark information is available for validating enterprise KPIs?"), "knowledge")
        self.assertEqual(classify_question_intent("What does one record in the inventory table represent?"), "knowledge")
        self.assertEqual(classify_question_intent("How are orders and order items related?"), "knowledge")

    def test_combined_questions(self) -> None:
        d = assess_user_message("How is sales revenue defined, and what was its value last quarter?")
        self.assertEqual(d.action, "execute")
        self.assertEqual(d.intent, "combined")

    def test_follow_up_preserves_or_reclassifies_intent(self) -> None:
        d_same = assess_user_message(
            "What about the North region?",
            last_question="Total revenue by region",
            last_intent="analytical",
        )
        self.assertEqual(d_same.intent, "analytical")

        d_switch = assess_user_message(
            "What about which timezone should be used?",
            last_question="Total revenue by region",
            last_intent="analytical",
        )
        self.assertEqual(d_switch.intent, "knowledge")

    def test_preserves_clarify_and_cancel(self) -> None:
        d = assess_user_message("Which products performed the best?")
        self.assertEqual(d.action, "clarify")
        self.assertIsNotNone(d.new_pending)


if __name__ == "__main__":
    unittest.main()
