"""MQ2 Day 4 offline continuity, reuse, domain-change, and integration validation suite."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

P6_ROOT = Path(__file__).resolve().parents[1]
WORKSPACE_ROOT = P6_ROOT.parent
if str(P6_ROOT) not in sys.path:
    sys.path.insert(0, str(P6_ROOT))

from context import ContextManager
from orchestration import run_enterprise_analytics
from projects.adapters import STAGE_ORDER
from projects.contracts import (
    AnalyticsRequest,
    AnalyticsResponse,
    StageResult,
    StepRecord,
    ValidationStateRecord,
)
from projects.domain_context import load_domain_context


def _stage(stage: str, status: str = "Completed", spec="1.0", si="1.0", schema="1.0") -> StageResult:
    return StageResult(
        stage=stage,
        execution_status=status,  # type: ignore[arg-type]
        spec_version=spec,
        si_version=si,
        schema_version=schema,
        sources_loaded=True,
        validation_performed=(status == "Completed"),
        output={"stage": stage, "status": status},
    )


def _resp(dataset_id: str, stage_results: dict[str, StageResult], overall: str = "Completed") -> AnalyticsResponse:
    return AnalyticsResponse(
        request=AnalyticsRequest(user_query="q", dataset_id=dataset_id),
        overall_status=overall,  # type: ignore[arg-type]
        stage_results=stage_results,
        validation_state=ValidationStateRecord(
            check_statuses={"validation": "NOT_RUN"},
            correction_status="NONE_REQUIRED",
            release_state="HELD_UNRESOLVED",
            dqf_count=None,
            rv_count=None,
        ),
    )


class TestMQ2Day4Validation(unittest.TestCase):
    """Comprehensive MQ2 Day 4 offline validation covering Sections 20-22 and integration."""

    def setUp(self) -> None:
        self.cm = ContextManager()
        self.nova_dir = WORKSPACE_ROOT / "02 Enterprise Documents (Nova Retail)"

    def test_sec20_storage_retrieval_isolation_and_non_completed_rejection(self) -> None:
        self.cm.create_session("alpha", "nova_retail", domain_name="Nova Retail")
        self.cm.create_session("beta", "other_ds", domain_name="Other Domain")

        stages = {
            "P1": _stage("P1", "Completed"),
            "P2": _stage("P2", "Failed"),
            "P3": _stage("P3", "Blocked"),
            "P4": _stage("P4", "Skipped", spec="1.0.7", si="1.2", schema=None),
            "P5": _stage("P5", "Completed", spec="1.3", si="1.3", schema=None),
        }
        self.cm.record_turn("alpha", AnalyticsRequest("q1", "nova_retail"), _resp("nova_retail", stages))

        # Session isolation
        self.assertEqual(len(self.cm.get_session("alpha").turn_history), 1)
        self.assertEqual(len(self.cm.get_session("beta").turn_history), 0)

        # Mutating snapshot does not mutate stored history
        snap = self.cm.get_session("alpha")
        snap.turn_history.clear()
        snap.latest_stage_outputs.clear()
        self.assertEqual(len(self.cm.get_session("alpha").turn_history), 1)

        # Completed accepted; Failed, Blocked, Skipped rejected
        v_std = {"spec_version": "1.0", "si_version": "1.0", "schema_version": "1.0"}
        v_p4 = {"spec_version": "1.0.7", "si_version": "1.2", "schema_version": None}
        v_p5 = {"spec_version": "1.3", "si_version": "1.3", "schema_version": None}
        self.assertIsNotNone(self.cm.get_reusable_stage_output("alpha", "P1", "nova_retail", "Nova Retail", v_std))
        self.assertIsNone(self.cm.get_reusable_stage_output("alpha", "P2", "nova_retail", "Nova Retail", v_std))
        self.assertIsNone(self.cm.get_reusable_stage_output("alpha", "P3", "nova_retail", "Nova Retail", v_std))
        self.assertIsNone(self.cm.get_reusable_stage_output("alpha", "P4", "nova_retail", "Nova Retail", v_p4))
        self.assertIsNotNone(self.cm.get_reusable_stage_output("alpha", "P5", "nova_retail", "Nova Retail", v_p5))
        # Mismatched version rejected even when schema_version is None
        self.assertIsNone(
            self.cm.get_reusable_stage_output(
                "alpha", "P5", "nova_retail", "Nova Retail", {"spec_version": "1.2", "si_version": "1.3", "schema_version": None}
            )
        )

    def test_sec21_follow_up_reuse_and_invalidation_matrix(self) -> None:
        bundle = load_domain_context(self.nova_dir, domain_name="Nova Retail")
        self.cm.create_session("s1", "nova_retail", domain_name="Nova Retail", domain_bundle=bundle)
        all_done = {s: _stage(s, "Completed") for s in STAGE_ORDER}
        self.cm.record_turn("s1", AnalyticsRequest("q1", "nova_retail"), _resp("nova_retail", all_done))

        # Clarification keeps all outputs
        self.assertEqual(self.cm.apply_follow_up("s1", "clarification"), [])
        self.assertEqual(set(self.cm.get_session("s1").latest_stage_outputs.keys()), set(STAGE_ORDER))

        # Changed requirement at P2 invalidates P2..P5 while preserving P1
        inv = self.cm.apply_follow_up("s1", "changed_requirement", affected_stage="P2", reason="Column change")
        self.assertEqual(inv, ["P2", "P3", "P4", "P5"])
        self.assertEqual(list(self.cm.get_session("s1").latest_stage_outputs.keys()), ["P1"])
        self.assertEqual(self.cm.get_session("s1").latest_validation_state.release_state, "HELD_UNRESOLVED")
        self.assertIsNone(self.cm.get_session("s1").latest_validation_state.confidence_score)

        # Changed requirement with invalid affected_stage fails safe to full P1..P5 invalidation
        inv_fail = self.cm.apply_follow_up("s1", "changed_requirement", affected_stage="UNKNOWN", reason="Uncertain")
        self.assertEqual(inv_fail, list(STAGE_ORDER))
        self.assertEqual(self.cm.get_session("s1").latest_stage_outputs, {})

        # New business question clears P1..P5 but retains governed domain_bundle
        self.cm.record_turn("s1", AnalyticsRequest("q2", "nova_retail"), _resp("nova_retail", all_done))
        self.assertEqual(self.cm.apply_follow_up("s1", "new_question"), list(STAGE_ORDER))
        sess = self.cm.get_session("s1")
        self.assertEqual(sess.latest_stage_outputs, {})
        self.assertIsNotNone(sess.domain_bundle)
        self.assertEqual(len(sess.domain_bundle.documents), 8)

    def test_sec22_domain_switch_refresh_leakage_prevention_and_failed_switch(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            bank_dir = Path(tmp) / "hdfc_sample"
            bank_dir.mkdir()
            (bank_dir / "Bank_Context.md").write_text("# Bank Context", encoding="utf-8")

            cm = ContextManager()
            r1 = run_enterprise_analytics(
                "Show net margin",
                "nova_retail",
                domain_folder=self.nova_dir,
                domain_name="Nova Retail",
                stage_payloads={"P4": StepRecord("wf", "r1", "s1", 1, "SUCCEEDED", query_component_ref="unavailable")},
                session_id="multi-domain",
                context_manager=cm,
            )
            self.assertEqual(r1.overall_status, "Held")
            before = cm.get_session("multi-domain")

            # Failed switch preserves prior valid state while logging blocked turn
            r_fail = run_enterprise_analytics(
                "Show loan defaults",
                "hdfc_sample",
                domain_folder=Path(tmp) / "does_not_exist",
                domain_name="HDFC Sample",
                session_id="multi-domain",
                context_manager=cm,
            )
            self.assertEqual(r_fail.overall_status, "Blocked")
            self.assertFalse(r_fail.domain_context_loaded)
            after_fail = cm.get_session("multi-domain")
            self.assertEqual(len(after_fail.turn_history), 2)
            self.assertEqual(after_fail.active_dataset_id, "nova_retail")
            self.assertEqual(after_fail.active_domain_name, "Nova Retail")
            self.assertIn("P4", after_fail.latest_stage_outputs)
            self.assertEqual(after_fail.latest_validation_state, before.latest_validation_state)

            # Successful switch clears prior analytical outputs (zero cross-domain leakage)
            r_ok = run_enterprise_analytics(
                "Show loan defaults",
                "hdfc_sample",
                domain_folder=bank_dir,
                domain_name="HDFC Sample",
                session_id="multi-domain",
                context_manager=cm,
            )
            self.assertEqual(r_ok.overall_status, "Skipped")
            self.assertEqual(r_ok.domain_document_count, 1)
            after_ok = cm.get_session("multi-domain")
            self.assertEqual(after_ok.active_dataset_id, "hdfc_sample")
            self.assertEqual(after_ok.active_domain_name, "HDFC Sample")
            self.assertNotIn("P4", after_ok.latest_stage_outputs)
            self.assertNotIn("Nova_Retail_Company_Profile.md", after_ok.domain_bundle.documents)
            self.assertIn("Bank_Context.md", after_ok.domain_bundle.documents)
            self.assertIsNone(after_ok.latest_validation_state.confidence_score)

            # Explicit reference refresh loads newly added domain document
            (bank_dir / "Bank_Rules.md").write_text("# Bank Rules", encoding="utf-8")
            refreshed = cm.refresh_domain_bundle("multi-domain")
            self.assertIn("Bank_Rules.md", refreshed.domain_bundle.documents)

    def test_integration_mq1_compatibility_and_stage_order(self) -> None:
        r_plain = run_enterprise_analytics("Check margin", "nova_retail", domain_folder=self.nova_dir)
        self.assertEqual(tuple(r_plain.stage_results.keys()), STAGE_ORDER)
        self.assertEqual(r_plain.overall_status, "Skipped")
        self.assertIsNotNone(r_plain.validation_state)
        self.assertEqual(r_plain.validation_state.release_state, "HELD_UNRESOLVED")
        self.assertIsNone(r_plain.validation_state.confidence_score)


if __name__ == "__main__":
    unittest.main(verbosity=2)
