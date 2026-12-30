"""In-memory session context manager for Project 6 MQ2 Day 3."""

from __future__ import annotations

import copy
from pathlib import Path
from typing import Optional

from context.memory_models import (
    ContextTurn,
    FollowUpType,
    SessionContext,
    default_unresolved_validation_state,
    utc_now_iso_z,
)
from projects.adapters import STAGE_ORDER
from projects.contracts import (
    AnalyticsRequest,
    AnalyticsResponse,
    StageResult,
    is_iso8601_utc_z,
)
from projects.domain_context import DomainContextBundle, load_domain_context


class ContextManager:
    """Manage in-memory session context, reuse eligibility, invalidation, and domain switches."""

    def __init__(self) -> None:
        self._sessions: dict[str, SessionContext] = {}

    def _require_session(self, session_id: str) -> SessionContext:
        if session_id not in self._sessions:
            raise KeyError(f"Session not found: {session_id}")
        return self._sessions[session_id]

    def has_session(self, session_id: str) -> bool:
        """Return True if a session with session_id exists."""
        return session_id in self._sessions

    def create_session(
        self,
        session_id: str,
        dataset_id: str,
        domain_name: Optional[str] = None,
        domain_bundle: Optional[DomainContextBundle] = None,
    ) -> SessionContext:
        """Create a new isolated SessionContext and return a safe copy."""
        if not session_id or not session_id.strip():
            raise ValueError("session_id must be a non-empty string.")
        if not dataset_id or not dataset_id.strip():
            raise ValueError("dataset_id must be a non-empty string.")
        if session_id in self._sessions:
            raise ValueError(f"Session already exists: {session_id}")
        now = utc_now_iso_z()
        session = SessionContext(
            session_id=session_id,
            active_dataset_id=dataset_id,
            active_domain_name=domain_name if domain_name is not None else (domain_bundle.domain_name if domain_bundle else None),
            domain_bundle=copy.deepcopy(domain_bundle),
            turn_history=[],
            latest_stage_outputs={},
            latest_validation_state=default_unresolved_validation_state(),
            limitations=[],
            updated_at=now,
        )
        self._sessions[session_id] = session
        return copy.deepcopy(session)

    def get_session(self, session_id: str) -> SessionContext:
        """Return a safe deep copy of the stored SessionContext."""
        return copy.deepcopy(self._require_session(session_id))

    def get_stage_output(self, session_id: str, stage: str) -> Optional[StageResult]:
        """Return a safe copy of the stored latest StageResult for stage, if present."""
        session = self._require_session(session_id)
        result = session.latest_stage_outputs.get(stage)
        return copy.deepcopy(result) if result is not None else None

    def get_reusable_stage_output(
        self,
        session_id: str,
        stage: str,
        dataset_id: str,
        domain_name: Optional[str],
        expected_versions: dict[str, Optional[str]],
    ) -> Optional[StageResult]:
        """Return a safe copy of a stage output ONLY if it satisfies all reuse rules."""
        session = self._require_session(session_id)
        if dataset_id != session.active_dataset_id:
            return None
        if domain_name != session.active_domain_name:
            return None
        result = session.latest_stage_outputs.get(stage)
        if result is None or result.execution_status != "Completed":
            return None
        required_keys = ("spec_version", "si_version", "schema_version")
        if any(k not in expected_versions for k in required_keys):
            return None
        if (
            result.spec_version != expected_versions["spec_version"]
            or result.si_version != expected_versions["si_version"]
            or result.schema_version != expected_versions["schema_version"]
        ):
            return None
        return copy.deepcopy(result)

    def record_turn(
        self,
        session_id: str,
        request: AnalyticsRequest,
        response: AnalyticsResponse,
        follow_up_type: FollowUpType = "new_question",
    ) -> ContextTurn:
        """Prepare and atomically append a new turn and update active session pointers."""
        session = self._require_session(session_id)
        timestamp = utc_now_iso_z()
        if not is_iso8601_utc_z(timestamp):
            raise ValueError("Generated timestamp is not valid ISO-8601 UTC 'Z'.")

        turn_id = f"{session_id}-T{len(session.turn_history) + 1:03d}"
        prepared_turn = ContextTurn(
            turn_id=turn_id,
            timestamp_utc=timestamp,
            request=copy.deepcopy(request),
            response=copy.deepcopy(response),
            follow_up_type=follow_up_type,
        )
        failed_switch = follow_up_type == "dataset_change" and response.overall_status == "Blocked"
        new_outputs = copy.deepcopy(session.latest_stage_outputs)
        if not failed_switch:
            for stage, stage_res in response.stage_results.items():
                if stage_res.execution_status == "Completed":
                    new_outputs[stage] = copy.deepcopy(stage_res)
                elif stage_res.execution_status in ("Failed", "Blocked"):
                    new_outputs.pop(stage, None)

        new_validation = (
            copy.deepcopy(response.validation_state)
            if not failed_switch and response.validation_state is not None
            else copy.deepcopy(session.latest_validation_state)
        )
        new_limitations = list(session.limitations)
        for note in response.limitations:
            if note not in new_limitations:
                new_limitations.append(note)

        # Commit prepared state together (turn_history remains append-only).
        session.turn_history.append(prepared_turn)
        session.latest_stage_outputs = new_outputs
        session.latest_validation_state = new_validation
        session.limitations = new_limitations
        session.updated_at = timestamp
        return copy.deepcopy(prepared_turn)

    def invalidate_downstream(
        self,
        session_id: str,
        from_stage: Optional[str],
        reason: str,
    ) -> list[str]:
        """Invalidate from_stage through P5 using STAGE_ORDER; fail safe to P1 if unknown."""
        session = self._require_session(session_id)
        if from_stage in STAGE_ORDER:
            start_idx = STAGE_ORDER.index(from_stage)
            note = f"Selective invalidation from {from_stage} through P5: {reason}"
        else:
            start_idx = 0
            note = f"Full analytical invalidation (affected_stage missing/invalid: {from_stage!r}): {reason}"

        invalidated = list(STAGE_ORDER[start_idx:])
        for stage in invalidated:
            session.latest_stage_outputs.pop(stage, None)
        session.latest_validation_state = default_unresolved_validation_state(
            reason=f"Validation state reset after invalidation ({', '.join(invalidated)}): {reason}"
        )
        session.limitations.append(note)
        session.updated_at = utc_now_iso_z()
        return invalidated

    def apply_follow_up(
        self,
        session_id: str,
        follow_up_type: FollowUpType,
        affected_stage: Optional[str] = None,
        reason: Optional[str] = None,
    ) -> list[str]:
        """Apply the approved Day 2 four-type follow-up and invalidation matrix."""
        self._require_session(session_id)
        msg = reason or f"Follow-up type '{follow_up_type}' applied."
        if follow_up_type == "clarification":
            return []
        if follow_up_type == "changed_requirement":
            return self.invalidate_downstream(session_id, affected_stage, msg)
        if follow_up_type in ("new_question", "dataset_change"):
            return self.invalidate_downstream(session_id, "P1", msg)
        raise ValueError(f"Unsupported follow_up_type: {follow_up_type}")

    def switch_dataset_or_domain(
        self,
        session_id: str,
        dataset_id: str,
        domain_folder: str | Path,
        domain_name: Optional[str] = None,
    ) -> SessionContext:
        """Prepare-before-mutate dataset/domain switch; never mutates session if load fails."""
        session = self._require_session(session_id)
        if not dataset_id or not dataset_id.strip():
            raise ValueError("dataset_id must be a non-empty string.")
        # Step 1: Load and validate new bundle locally BEFORE mutating session state.
        new_bundle = load_domain_context(Path(domain_folder), domain_name=domain_name)
        now = utc_now_iso_z()
        # Step 2: Commit updated pointers and reset analytical outputs atomically.
        session.active_dataset_id = dataset_id
        session.active_domain_name = domain_name or new_bundle.domain_name
        session.domain_bundle = new_bundle
        session.latest_stage_outputs = {}
        session.latest_validation_state = default_unresolved_validation_state(
            reason=f"Validation state reset after dataset/domain switch to '{dataset_id}' ({session.active_domain_name})."
        )
        session.limitations.append(
            f"Dataset/domain switched to dataset_id='{dataset_id}', domain_name='{session.active_domain_name}'; prior analytical outputs invalidated."
        )
        session.updated_at = now
        return copy.deepcopy(session)

    def refresh_domain_bundle(
        self,
        session_id: str,
        domain_folder: Optional[str | Path] = None,
        domain_name: Optional[str] = None,
    ) -> SessionContext:
        """Explicitly reload governed DomainContextBundle without mutating on failure."""
        session = self._require_session(session_id)
        target_folder = (
            Path(domain_folder)
            if domain_folder is not None
            else (session.domain_bundle.folder_path if session.domain_bundle is not None else None)
        )
        if target_folder is None:
            raise ValueError("No domain_folder supplied and session has no existing domain_bundle.")
        new_name = domain_name if domain_name is not None else session.active_domain_name
        new_bundle = load_domain_context(target_folder, domain_name=new_name)
        now = utc_now_iso_z()
        session.domain_bundle = new_bundle
        session.active_domain_name = new_bundle.domain_name
        session.limitations.append(
            f"DomainContextBundle explicitly refreshed from '{target_folder}'."
        )
        session.updated_at = now
        return copy.deepcopy(session)
