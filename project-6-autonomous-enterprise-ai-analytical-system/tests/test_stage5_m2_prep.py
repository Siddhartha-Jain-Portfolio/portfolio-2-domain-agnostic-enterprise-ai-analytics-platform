"""Stage 5 M2 tests — hosted/local path resolution, st.secrets fallback, SA auth mode, and key separation."""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from connections.bigquery_client import BigQueryClient
from connections.gemini_client import GeminiClient
from context.enterprise_registry import discover_enterprise_folders, resolve_enterprise_profile
from projects._base import load_json_artifact, load_system_instruction
from ui_formatter import get_app_env, resolve_mapping_secret, resolve_secret


class TestStage5M2Prep(unittest.TestCase):
    def test_01_enterprise_registry_supports_local_and_hosted_layouts(self) -> None:
        # Local workspace layout resolves all 3 real enterprises
        for ds in ("nova_retail", "sidra_bank", "sidra_packaging"):
            prof = resolve_enterprise_profile(ds)
            self.assertIsNotNone(prof.domain_folder, f"Missing local folder for {ds}")
            self.assertTrue(prof.domain_folder.is_dir())

        # Simulated hosted Portfolio 2 repo layout
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            for slug in ("nova_retail", "sidra_bank", "sidra_packaging"):
                d = root / "project-0-enterprise-analytics-sandbox" / slug
                d.mkdir(parents=True)
                (d / f"{slug}_company_profile.md").write_text("# Profile", encoding="utf-8")
            found = discover_enterprise_folders(root)
            self.assertEqual(set(found.keys()), {"nova_retail", "sidra_bank", "sidra_packaging"})
            prof = resolve_enterprise_profile("sidra_bank", workspace_root=root)
            self.assertEqual(prof.domain_folder, root / "project-0-enterprise-analytics-sandbox" / "sidra_bank")

    def test_02_all_13_runtime_specs_load_in_local_and_hosted_layouts(self) -> None:
        json_specs = [
            "Project1_Business_Problem_Blueprint.json",
            "Project1_Business_Problem_Blueprint_Instance.schema.json",
            "Project2_Dataset_Blueprint_Specification.json",
            "Project2_Dataset_Blueprint_Instance.schema.json",
            "Project3_Analytical_Execution_Blueprint_Specification_JSON.json",
            "Project3_Analytical_Execution_Blueprint_Instance.schema.json",
            "Project_4_SQL_Workflow_Execution_Blueprint_Specification_v1.0.7.json",
            "Project_5_AI_Analytical_Validation_and_Explainability_Framework_Specification_v1.3.json",
        ]
        md_sis = [
            "Project1_System_Instructions_Universal_Business_Requirement_Validation_&_Blueprint_Standardization.md",
            "Project2_SYSTEM_INSTRUCTIONS.md",
            "Project3_System_Instructions.md",
            "Project_4_System_Instruction_v1.2.md",
            "Project_5_System_Instruction_v1.3.md",
        ]
        for fn in json_specs:
            self.assertIsInstance(load_json_artifact(fn), dict)
        for fn in md_sis:
            self.assertTrue(len(load_system_instruction(fn)) > 50)

        # Simulated hosted specs layout via SPECS_ROOT
        with tempfile.TemporaryDirectory() as td:
            sr = Path(td)
            p1_dir = sr / "project-1-ai-business-requirement-interpreter" / "specs"
            p1_dir.mkdir(parents=True)
            (p1_dir / "Project1_test.json").write_text('{"ok": true}', encoding="utf-8")
            with patch.dict(os.environ, {"SPECS_ROOT": str(sr)}):
                self.assertEqual(load_json_artifact("Project1_test.json"), {"ok": True})

    def test_03_gemini_key_separation_local_vs_hosted(self) -> None:
        with patch.dict(os.environ, {"GEMINI_API_KEY": "local-dummy-key"}, clear=True):
            # Hosted mode MUST NOT fall back to local GEMINI_API_KEY
            gc_hosted = GeminiClient(app_env="hosted", st_secrets={})
            self.assertIsNone(gc_hosted.api_key)
            self.assertEqual(gc_hosted.api_key_source, "HOSTED_GEMINI_API_KEY")

            # Hosted mode uses dedicated HOSTED_GEMINI_API_KEY from st_secrets
            gc_hosted_ok = GeminiClient(
                app_env="hosted",
                st_secrets={"HOSTED_GEMINI_API_KEY": "hosted-dummy-key"},
            )
            self.assertEqual(gc_hosted_ok.api_key, "hosted-dummy-key")
            self.assertEqual(gc_hosted_ok.app_env, "hosted")

            # Local mode keeps using GEMINI_API_KEY
            gc_local = GeminiClient(app_env="local", st_secrets={})
            self.assertEqual(gc_local.api_key, "local-dummy-key")
            self.assertEqual(gc_local.api_key_source, "GEMINI_API_KEY")

    def test_04_bigquery_service_account_mode_vs_adc(self) -> None:
        fake_sa = {"type": "service_account", "project_id": "portfolio-2-enterprise-ai", "client_email": "ro@example.iam.gserviceaccount.com"}
        self.assertEqual(resolve_mapping_secret("gcp_service_account", st_secrets={"gcp_service_account": fake_sa}), fake_sa)
        self.assertEqual(get_app_env(env={"APP_ENV": "hosted"}), "hosted")
        self.assertEqual(get_app_env(env={}), "local")

        with patch.dict(os.environ, {}, clear=True):
            bq_adc = BigQueryClient(st_secrets={})
            self.assertEqual(bq_adc.auth_mode, "adc")

            bq_sa = BigQueryClient(st_secrets={"gcp_service_account": fake_sa})
            self.assertEqual(bq_sa.auth_mode, "service_account")
            with patch("google.oauth2.service_account.Credentials.from_service_account_info") as mock_creds, patch(
                "connections.bigquery_client.bigquery.Client"
            ) as mock_bq_cls:
                mock_creds.return_value = MagicMock()
                bq_sa._get_client()
                mock_creds.assert_called_once()
                mock_bq_cls.assert_called_once()

    def test_05_resolve_secret_env_then_st_secrets(self) -> None:
        self.assertEqual(resolve_secret("ADMIN_PASSWORD_HASH", env={}, st_secrets={"ADMIN_PASSWORD_HASH": "scrypt$abc"}), "scrypt$abc")
        self.assertEqual(resolve_secret("ADMIN_PASSWORD_HASH", env={"ADMIN_PASSWORD_HASH": "scrypt$env"}, st_secrets={"ADMIN_PASSWORD_HASH": "scrypt$sec"}), "scrypt$env")

    def test_06_deployment_files_exist_and_no_private_docs_referenced(self) -> None:
        self.assertTrue((PROJECT_ROOT / ".streamlit" / "config.toml").is_file())
        gi_candidates = (
            PROJECT_ROOT / "deployment" / "root.gitignore",
            PROJECT_ROOT.parent / ".gitignore",
        )
        gi_path = next((p for p in gi_candidates if p.is_file()), gi_candidates[0])
        self.assertTrue(gi_path.is_file(), f"Expected root .gitignore at one of {gi_candidates}")
        reqs = (PROJECT_ROOT / "requirements.txt").read_text(encoding="utf-8")
        for pkg in ("altair==", "pandas==", "psycopg[binary]", "streamlit==", "google-genai==", "google-cloud-bigquery=="):
            self.assertIn(pkg, reqs)
        gi = gi_path.read_text(encoding="utf-8")
        for rule in (".env", "00 Project Blueprints/", "03 Project 6 Blueprints/", "06 Limitation/", "**/database files/", "runtime/"):
            self.assertIn(rule, gi)


if __name__ == "__main__":
    unittest.main()
