"""Offline 3-enterprise integration tests: Nova Retail + Sidra Bank + Sidra Packaging."""

from __future__ import annotations

import hashlib
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
WORKSPACE_ROOT = ROOT.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import app as st_app
from context.business_rule_retriever import load_structured_rules_from_json, retrieve_business_rules
from context.enterprise_overview import build_enterprise_overview
from context.enterprise_registry import (
    get_approved_dataset_ids,
    list_approved_enterprises,
    resolve_enterprise_profile,
)
from context.knowledge_responder import answer_enterprise_knowledge_question
from context.structured_knowledge import load_schema_semantics, load_structured_conventions
from projects.domain_context import load_domain_context


class TestSidraPackagingIntegration(unittest.TestCase):
    def test_01_all_three_enterprises_discovered(self) -> None:
        ids = get_approved_dataset_ids("nova_retail,sidra_bank,sidra_packaging")
        self.assertEqual(ids, ["nova_retail", "sidra_bank", "sidra_packaging"])
        profiles = list_approved_enterprises(
            workspace_root=WORKSPACE_ROOT,
            raw_env="nova_retail,sidra_bank,sidra_packaging",
        )
        self.assertEqual(len(profiles), 3)
        folders = {p.domain_folder for p in profiles}
        self.assertEqual(len(folders), 3)
        for p in profiles:
            self.assertIsNotNone(p.domain_folder)
            self.assertTrue(p.domain_folder.is_dir())

    def test_02_default_approved_ids_include_all_three(self) -> None:
        self.assertEqual(get_approved_dataset_ids(""), ["nova_retail", "sidra_bank", "sidra_packaging"])

    def test_03_structured_json_copies_match_originals_and_load(self) -> None:
        sp = resolve_enterprise_profile("sidra_packaging", workspace_root=WORKSPACE_ROOT)
        pairs = [
            ("Sidra_Packaging_Industries_Enterprise_Conventions.json", "sidra_packaging_enterprise_conventions.json"),
            ("Sidra_Packaging_Industries_Schema_Semantics.json", "sidra_packaging_schema_semantics.json"),
            ("Sidra_Packaging_Industries_Business_Rules_Structured.json", "sidra_packaging_business_rules_structured.json"),
        ]
        for root_name, sub_name in pairs:
            orig = sp.domain_folder / root_name
            copy = sp.domain_folder / "structured" / sub_name
            self.assertTrue(copy.is_file())
            # Local-only parity check: duplicate root-level JSONs are excluded from the public GitHub layout.
            if orig.is_file():
                self.assertEqual(
                    hashlib.sha256(orig.read_bytes()).hexdigest(),
                    hashlib.sha256(copy.read_bytes()).hexdigest(),
                )

        conv = load_structured_conventions(sp.domain_folder)
        sem = load_schema_semantics(sp.domain_folder)
        rules = load_structured_rules_from_json(
            sp.domain_folder / "structured" / "sidra_packaging_business_rules_structured.json"
        )
        self.assertIsNotNone(conv)
        self.assertIsNotNone(sem)
        self.assertEqual(len(sem["tables"]), 19)
        self.assertEqual(len(sem["joins"]), 23)
        self.assertGreater(len(rules), 0)

    def test_04_all_three_enterprises_load_knowledge_and_overview(self) -> None:
        for ds_id, min_tables in [("nova_retail", 10), ("sidra_bank", 12), ("sidra_packaging", 14)]:
            p = resolve_enterprise_profile(ds_id, workspace_root=WORKSPACE_ROOT)
            self.assertIsNotNone(load_structured_conventions(p.domain_folder))
            self.assertIsNotNone(load_schema_semantics(p.domain_folder))
            ov = build_enterprise_overview(p.domain_folder, p.display_name)
            self.assertGreaterEqual(len(ov.table_summaries), min_tables)
            self.assertGreater(len(ov.analysis_areas), 0)

    def test_05_rule_retrieval_and_knowledge_isolation(self) -> None:
        sp = resolve_enterprise_profile("sidra_packaging", workspace_root=WORKSPACE_ROOT)
        dom = load_domain_context(sp.domain_folder, domain_name=sp.display_name)
        pkg = retrieve_business_rules(
            "What is the electricity consumption in kWh and scrap recovery credit?",
            dom,
            max_chars=4000,
        )
        self.assertGreater(len(pkg.selected_chunks), 0)
        joined = " ".join(c.text for c in pkg.selected_chunks).lower()
        self.assertNotIn("nova retail", joined)
        self.assertNotIn("sidra bank", joined)

        k_resp = answer_enterprise_knowledge_question(
            "What are Sidra Packaging's revenue recognition and cash-flow rules?",
            sp.domain_folder,
            domain_name=sp.display_name,
            llm_client=None,
        )
        self.assertTrue(k_resp.answer_markdown)
        self.assertGreater(len(k_resp.sources), 0)
        self.assertNotIn("Nova Retail", k_resp.answer_markdown)
        self.assertNotIn("Sidra Bank", k_resp.answer_markdown)

    def test_06_starter_questions_and_industry_labels(self) -> None:
        self.assertEqual(st_app.ENTERPRISE_INDUSTRY_LABELS["nova_retail"], "Retail")
        self.assertEqual(st_app.ENTERPRISE_INDUSTRY_LABELS["sidra_bank"], "Banking")
        self.assertEqual(st_app.ENTERPRISE_INDUSTRY_LABELS["sidra_packaging"], "Manufacturing")
        for ds in ("nova_retail", "sidra_bank", "sidra_packaging"):
            self.assertEqual(len(st_app.ENTERPRISE_STARTER_QUESTIONS[ds]), 4)
        sp_qs = " ".join(st_app.ENTERPRISE_STARTER_QUESTIONS["sidra_packaging"]).lower()
        self.assertIn("capacity", sp_qs)
        self.assertIn("dispatch", sp_qs)
        self.assertIn("raw-material", sp_qs)
        self.assertIn("cash flow", sp_qs)

    def test_07_context_reset_on_enterprise_switch(self) -> None:
        from types import SimpleNamespace

        fake_state = SimpleNamespace(
            chat_messages=[{"role": "user", "content": "Nova Retail store sales"}],
            pending_clarification="clarify me",
            last_analytical_question="What were store sales?",
            last_intent="analytical",
            last_technical_view={"sql": "SELECT * FROM nova_retail.orders"},
            pending_starter="starter",
            context_manager=object(),
            workflow_manager=object(),
        )
        with patch.object(st_app.st, "session_state", fake_state):
            st_app._reset_conversation_context()
        self.assertEqual(fake_state.chat_messages, [])
        self.assertIsNone(fake_state.pending_clarification)
        self.assertIsNone(fake_state.last_analytical_question)
        self.assertIsNone(fake_state.last_intent)
        self.assertIsNone(fake_state.last_technical_view)
        self.assertIsNone(fake_state.pending_starter)

    def test_08_env_contains_all_three_approved_datasets(self) -> None:
        env_path = ROOT / ".env"
        if not env_path.is_file():
            self.skipTest(".env not present")
        lines = env_path.read_text(encoding="utf-8").splitlines()
        matching = [ln for ln in lines if ln.startswith("APPROVED_DATASET_IDS=")]
        self.assertEqual(matching, ["APPROVED_DATASET_IDS=nova_retail,sidra_bank,sidra_packaging"])


if __name__ == "__main__":
    unittest.main()
