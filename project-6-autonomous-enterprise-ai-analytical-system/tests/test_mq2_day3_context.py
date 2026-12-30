"""Offline unit & integration test suite for MQ2 Day 3 context and memory management."""

from __future__ import annotations

import dataclasses
import sys
import tempfile
import unittest
from pathlib import Path

P6_ROOT = Path(__file__).resolve().parents[1]
WORKSPACE_ROOT = P6_ROOT.parent
if str(P6_ROOT) not in sys.path:
    sys.path.insert(0, str(P6_ROOT))

from context import ContextManager, SessionContext
from orchestration import run_enterprise_analytics
from projects.adapters import STAGE_ORDER
from projects.contracts import (
    AnalyticsRequest,
    AnalyticsResponse,
    StageResult,
    StepRecord,
    ValidationStateRecord,
    is_iso8601_utc_z,
)
from projects.domain_context import load_domain_context


def _make_completed_response(dataset_id: str, stages: dict[str, StageResult]) -> AnalyticsResponse:
    return AnalyticsResponse(
        request=AnalyticsRequest(user_query="q", dataset_id=dataset_id),
        overall_status="Completed",
        stage_results=stages,
        validation_state=ValidationStateRecord(
            check_statuses={"check": "PASSED"},
            correction_status="NONE_REQUIRED",
            release_state="HELD_UNRESOLVED",
            dqf_count=None,
            rv_count=None,
        ),
    )


def _stage_res(stage: str, status: str = "Completed", spec="1.0", si="1.0", schema="1.0") -> StageResult:
    return StageResult(
        stage=stage,
        execution_status=status,  # type: ignore[arg-type]
        spec_version=spec,
        si_version=si,
        schema_version=schema,
        sources_loaded=True,
        validation_performed=(status == "Completed"),
        output={"stage": stage},
    )


class TestMQ2Day3Context(unittest.TestCase):
    """Covers all 15 required MQ2 Day 3 context/memory tests offline."""

    def setUp(self) -> None:
        self.cm = ContextManager()
        self.nova_dir = WORKSPACE_ROOT / "02 Enterprise Documents (Nova Retail)"

    def test_01_session_creation_and_isolation(self) -> None:
        s1 = self.cm.create_session("s1", "nova_retail", domain_name="Nova Retail")
        s2 = self.cm.create_session("s2", "other_ds", domain_name="Other")
        self.assertEqual(s1.active_dataset_id, "nova_retail")
        self.assertEqual(s2.active_dataset_id, "other_ds")
        self.assertTrue(is_iso8601_utc_z(s1.updated_at))
        with self.assertRaises(ValueError):
            self.cm.create_session("s1", "nova_retail")

    def test_02_nine_field_session_context_structure(self) -> None:
        names = [f.name for f in dataclasses.fields(SessionContext)]
        self.assertEqual(
            names,
            [
                "session_id",
                "active_dataset_id",
                "active_domain_name",
                "domain_bundle",
                "turn_history",
                "latest_stage_outputs",
                "latest_validation_state",
                "limitations",
                "updated_at",
            ],
        )

    def test_03_append_only_turn_history(self) -> None:
        self.cm.create_session("s1", "nova_retail", domain_name="Nova Retail")
        req1 = AnalyticsRequest(user_query="q1", dataset_id="nova_retail")
        req2 = AnalyticsRequest(user_query="q2", dataset_id="nova_retail")
        self.cm.record_turn("s1", req1, _make_completed_response("nova_retail", {"P1": _stage_res("P1")}))
        self.cm.record_turn("s1", req2, _make_completed_response("nova_retail", {"P2": _stage_res("P2")}))
        sess = self.cm.get_session("s1")
        self.assertEqual(len(sess.turn_history), 2)
        self.assertEqual(sess.turn_history[0].request.user_query, "q1")
        self.assertEqual(sess.turn_history[1].request.user_query, "q2")

    def test_04_safe_retrieval_and_immutability(self) -> None:
        self.cm.create_session("s1", "nova_retail", domain_name="Nova Retail")
        self.cm.record_turn(
            "s1",
            AnalyticsRequest(user_query="q1", dataset_id="nova_retail"),
            _make_completed_response("nova_retail", {"P1": _stage_res("P1")}),
        )
        snap = self.cm.get_session("s1")
        snap.turn_history.clear()
        snap.latest_stage_outputs.clear()
        fresh = self.cm.get_session("s1")
        self.assertEqual(len(fresh.turn_history), 1)
        self.assertIn("P1", fresh.latest_stage_outputs)

    def test_05_completed_only_output_reuse(self) -> None:
        self.cm.create_session("s1", "nova_retail", domain_name="Nova Retail")
        stages = {
            "P1": _stage_res("P1", status="Completed"),
            "P2": _stage_res("P2", status="Skipped"),
        }
        self.cm.record_turn("s1", AnalyticsRequest(user_query="q1", dataset_id="nova_retail"), _make_completed_response("nova_retail", stages))
        ver = {"spec_version": "1.0", "si_version": "1.0", "schema_version": "1.0"}
        self.assertIsNotNone(self.cm.get_reusable_stage_output("s1", "P1", "nova_retail", "Nova Retail", ver))
        self.assertIsNone(self.cm.get_reusable_stage_output("s1", "P2", "nova_retail", "Nova Retail", ver))

    def test_06_dataset_and_domain_matching_for_reuse(self) -> None:
        self.cm.create_session("s1", "nova_retail", domain_name="Nova Retail")
        self.cm.record_turn(
            "s1",
            AnalyticsRequest(user_query="q1", dataset_id="nova_retail"),
            _make_completed_response("nova_retail", {"P1": _stage_res("P1")}),
        )
        ver = {"spec_version": "1.0", "si_version": "1.0", "schema_version": "1.0"}
        self.assertIsNone(self.cm.get_reusable_stage_output("s1", "P1", "other_ds", "Nova Retail", ver))
        self.assertIsNone(self.cm.get_reusable_stage_output("s1", "P1", "nova_retail", "Other", ver))

    def test_07_version_matching_including_none_schema_for_p4_p5(self) -> None:
        self.cm.create_session("s1", "nova_retail", domain_name="Nova Retail")
        stages = {
            "P4": _stage_res("P4", spec="1.0.7", si="1.2", schema=None),
            "P5": _stage_res("P5", spec="1.3", si="1.3", schema=None),
        }
        self.cm.record_turn("s1", AnalyticsRequest(user_query="q1", dataset_id="nova_retail"), _make_completed_response("nova_retail", stages))
        self.assertIsNotNone(
            self.cm.get_reusable_stage_output("s1", "P4", "nova_retail", "Nova Retail", {"spec_version": "1.0.7", "si_version": "1.2", "schema_version": None})
        )
        self.assertIsNone(
            self.cm.get_reusable_stage_output("s1", "P4", "nova_retail", "Nova Retail", {"spec_version": "1.0.6", "si_version": "1.2", "schema_version": None})
        )
        self.assertIsNone(
            self.cm.get_reusable_stage_output("s1", "P5", "nova_retail", "Nova Retail", {"spec_version": "1.3", "si_version": "1.3"})
        )

    def test_08_09_10_follow_up_types_and_invalidation(self) -> None:
        bundle = load_domain_context(self.nova_dir, domain_name="Nova Retail")
        self.cm.create_session("s1", "nova_retail", domain_name="Nova Retail", domain_bundle=bundle)
        all_done = {st: _stage_res(st) for st in STAGE_ORDER}
        self.cm.record_turn("s1", AnalyticsRequest(user_query="q1", dataset_id="nova_retail"), _make_completed_response("nova_retail", all_done))

        # Clarification -> none invalidated
        self.assertEqual(self.cm.apply_follow_up("s1", "clarification"), [])
        self.assertEqual(len(self.cm.get_session("s1").latest_stage_outputs), 5)

        # Selective downstream invalidation (P3 -> P3..P5, P1..P2 preserved)
        inv = self.cm.apply_follow_up("s1", "changed_requirement", affected_stage="P3", reason="Filter changed")
        self.assertEqual(inv, ["P3", "P4", "P5"])
        rem = self.cm.get_session("s1").latest_stage_outputs
        self.assertIn("P1", rem)
        self.assertIn("P2", rem)
        self.assertNotIn("P3", rem)
        self.assertEqual(self.cm.get_session("s1").latest_validation_state.release_state, "HELD_UNRESOLVED")
        self.assertIsNone(self.cm.get_session("s1").latest_validation_state.confidence_score)

        # Unknown affected_stage -> fail-safe full invalidation
        inv_all = self.cm.apply_follow_up("s1", "changed_requirement", affected_stage=None, reason="Unknown stage")
        self.assertEqual(inv_all, list(STAGE_ORDER))
        self.assertEqual(self.cm.get_session("s1").latest_stage_outputs, {})

        # New question -> full analytical invalidation, domain_bundle retained
        self.cm.record_turn("s1", AnalyticsRequest(user_query="q2", dataset_id="nova_retail"), _make_completed_response("nova_retail", all_done))
        self.assertEqual(self.cm.apply_follow_up("s1", "new_question"), list(STAGE_ORDER))
        self.assertEqual(self.cm.get_session("s1").latest_stage_outputs, {})
        self.assertIsNotNone(self.cm.get_session("s1").domain_bundle)

    def test_11_12_13_dataset_domain_switch_and_refresh(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            second_dir = Path(tmp) / "banking_domain"
            second_dir.mkdir()
            (second_dir / "Banking_Profile.md").write_text("# Banking", encoding="utf-8")

            nova_bundle = load_domain_context(self.nova_dir, domain_name="Nova Retail")
            self.cm.create_session("s1", "nova_retail", domain_name="Nova Retail", domain_bundle=nova_bundle)
            self.cm.record_turn(
                "s1",
                AnalyticsRequest(user_query="q1", dataset_id="nova_retail"),
                _make_completed_response("nova_retail", {"P1": _stage_res("P1")}),
            )

            # Failed switch -> session remains unmodified on nova_retail
            with self.assertRaises(FileNotFoundError):
                self.cm.switch_dataset_or_domain("s1", "bad_ds", Path(tmp) / "missing_dir", domain_name="Missing")
            after_fail = self.cm.get_session("s1")
            self.assertEqual(after_fail.active_dataset_id, "nova_retail")
            self.assertEqual(after_fail.active_domain_name, "Nova Retail")

            # Successful switch -> updates all pointers together & clears outputs
            switched = self.cm.switch_dataset_or_domain("s1", "bank_ds", second_dir, domain_name="Banking")
            self.assertEqual(switched.active_dataset_id, "bank_ds")
            self.assertEqual(switched.active_domain_name, "Banking")
            self.assertEqual(switched.latest_stage_outputs, {})
            self.assertEqual(switched.latest_validation_state.release_state, "HELD_UNRESOLVED")
            self.assertIn("Banking_Profile.md", switched.domain_bundle.documents)

            # Explicit refresh
            (second_dir / "Banking_Rules.md").write_text("# Rules", encoding="utf-8")
            refreshed = self.cm.refresh_domain_bundle("s1")
            self.assertIn("Banking_Rules.md", refreshed.domain_bundle.documents)

    def test_14_15_orchestrator_backward_compat_and_p5_confidence(self) -> None:
        # Without context_manager (exact MQ1 behaviour)
        r0 = run_enterprise_analytics("Show margin", "nova_retail", domain_folder=self.nova_dir)
        self.assertEqual(r0.overall_status, "Skipped")
        self.assertIsNone(r0.validation_state.confidence_score)

        # With context_manager & session_id
        cm = ContextManager()
        r1 = run_enterprise_analytics(
            "Show margin",
            "nova_retail",
            domain_folder=self.nova_dir,
            domain_name="Nova Retail",
            stage_payloads={"P4": StepRecord("wf", "r1", "s1", 1, "SUCCEEDED", query_component_ref="unavailable")},
            session_id="sess-1",
            context_manager=cm,
        )
        self.assertEqual(r1.overall_status, "Held")
        self.assertIsNone(r1.validation_state.confidence_score)
        sess = cm.get_session("sess-1")
        self.assertEqual(len(sess.turn_history), 1)
        self.assertIsNotNone(sess.domain_bundle)
        self.assertIn("P4", sess.latest_stage_outputs)

        # Orchestrator failed switch blocks without reusing old bundle
        r_bad = run_enterprise_analytics(
            "Show loans",
            "bank_ds",
            domain_folder=WORKSPACE_ROOT / "nonexistent_bank_dir",
            domain_name="Banking",
            session_id="sess-1",
            context_manager=cm,
        )
        self.assertEqual(r_bad.overall_status, "Blocked")
        self.assertFalse(r_bad.domain_context_loaded)
        self.assertEqual(cm.get_session("sess-1").active_dataset_id, "nova_retail")

    def test_16_failed_switch_preserves_prior_session_state(self) -> None:
        cm = ContextManager()
        r1 = run_enterprise_analytics(
            "Show margin",
            "nova_retail",
            domain_folder=self.nova_dir,
            domain_name="Nova Retail",
            stage_payloads={"P4": StepRecord("wf", "r1", "s1", 1, "SUCCEEDED", query_component_ref="unavailable")},
            session_id="sess-fail-switch",
            context_manager=cm,
        )
        self.assertEqual(r1.overall_status, "Held")
        before = cm.get_session("sess-fail-switch")
        self.assertIn("P4", before.latest_stage_outputs)

        r_bad = run_enterprise_analytics(
            "Show loans",
            "bank_ds",
            domain_folder=WORKSPACE_ROOT / "nonexistent_bank_dir",
            domain_name="Banking",
            session_id="sess-fail-switch",
            context_manager=cm,
        )
        self.assertEqual(r_bad.overall_status, "Blocked")
        self.assertFalse(r_bad.domain_context_loaded)
        self.assertTrue(all(res.execution_status == "Blocked" for res in r_bad.stage_results.values()))

        after = cm.get_session("sess-fail-switch")
        self.assertEqual(len(after.turn_history), 2)
        self.assertEqual(after.turn_history[1].request.dataset_id, "bank_ds")
        self.assertEqual(after.active_dataset_id, "nova_retail")
        self.assertEqual(after.active_domain_name, "Nova Retail")
        self.assertIsNotNone(after.domain_bundle)
        self.assertEqual(after.domain_bundle.documents, before.domain_bundle.documents)
        self.assertIn("P4", after.latest_stage_outputs)
        self.assertEqual(after.latest_validation_state, before.latest_validation_state)
        self.assertIsNone(after.latest_validation_state.confidence_score)


if __name__ == "__main__":
    unittest.main(verbosity=2)
