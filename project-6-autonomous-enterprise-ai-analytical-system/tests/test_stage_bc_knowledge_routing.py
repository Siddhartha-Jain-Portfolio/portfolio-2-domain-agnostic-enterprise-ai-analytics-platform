"""Stage B & C offline verification tests for Knowledge Responder and Intent Routing."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]

if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from context.conversation_controller import assess_user_message
from context.enterprise_registry import resolve_enterprise_profile
from context.knowledge_responder import answer_enterprise_knowledge_question

ENTERPRISE_DIR = resolve_enterprise_profile("nova_retail", workspace_root=PROJECT_ROOT.parent).domain_folder


class _FakeLLM:
    def __init__(self, payload: dict) -> None:
        self.payload = payload
        self.calls = 0

    def generate_json(self, system_prompt: str, user_prompt: str) -> dict:
        self.calls += 1
        return self.payload


class TestStageBCKnowledgeRouting(unittest.TestCase):
    def test_knowledge_question_offline_returns_sources_without_llm(self) -> None:
        res = answer_enterprise_knowledge_question(
            "What currency does Nova Retail use for financial reporting?",
            ENTERPRISE_DIR,
            domain_name="Nova Retail",
            llm_client=None,
        )
        self.assertFalse(res.used_llm)
        self.assertTrue(res.sources)
        self.assertIn("INR", res.answer_markdown)
        self.assertIn("no BigQuery query", res.answer_markdown)

    def test_knowledge_question_live_mock_uses_single_call(self) -> None:
        llm = _FakeLLM({"answer_markdown": "Nova Retail reports in INR (₹).", "limitations": []})
        res = answer_enterprise_knowledge_question(
            "What currency does Nova Retail use?",
            ENTERPRISE_DIR,
            domain_name="Nova Retail",
            llm_client=llm,
        )
        self.assertTrue(res.used_llm)
        self.assertEqual(llm.calls, 1)
        self.assertIn("INR", res.answer_markdown)
        self.assertIn("Sources:", res.answer_markdown)

    def test_missing_documentation_disclosed_without_invention(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            res = answer_enterprise_knowledge_question("What currency?", Path(tmp), domain_name="EmptyCo")
            self.assertFalse(res.used_llm)
            self.assertIn("could not find", res.answer_markdown.lower())
            self.assertEqual(res.sources, [])

    def test_domain_agnostic_second_enterprise(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            doc = Path(tmp) / "HealthCo_Rules.md"
            doc.write_text("# Policy\n## POL-HEALTH-01 — Reporting Currency\nHealthCo reports all amounts in EUR.\n", encoding="utf-8")
            res = answer_enterprise_knowledge_question("What currency is used?", Path(tmp), domain_name="HealthCo")
            self.assertIn("EUR", res.answer_markdown)
            self.assertNotIn("INR", res.answer_markdown)

    def test_app_py_wires_knowledge_and_combined_intents_without_bq(self) -> None:
        src = (PROJECT_ROOT / "app.py").read_text(encoding="utf-8")
        self.assertIn('if decision.intent == "knowledge":', src)
        self.assertIn("answer_enterprise_knowledge_question", src)
        self.assertIn('if decision.intent == "combined"', src)
        self.assertIn("content = combined_knowledge_note + (content or \"\")", src)
        self.assertIn("last_intent=st.session_state.get(\"last_intent\")", src)

    def test_combined_intent_routing(self) -> None:
        d = assess_user_message("How is sales revenue defined, and what was its value last quarter?")
        self.assertEqual(d.action, "execute")
        self.assertEqual(d.intent, "combined")


if __name__ == "__main__":
    unittest.main()
