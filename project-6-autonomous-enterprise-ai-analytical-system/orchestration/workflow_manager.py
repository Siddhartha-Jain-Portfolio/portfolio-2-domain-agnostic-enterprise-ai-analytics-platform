"""MQ3 Day 3 WorkflowManager owning per-run WorkflowState, progression rules, and bounded loops."""

from __future__ import annotations

import copy
from typing import Any, Callable, Optional

from context.context_manager import ContextManager
from context.memory_models import utc_now_iso_z
from orchestration.tool_dispatcher import ToolDispatcher
from orchestration.workflow_models import (
    ALLOWED_STATUS_TRANSITIONS,
    ProgressionAction,
    TERMINAL_EXECUTION_STATUSES,
    ToolCallRequest,
    ToolCallResponse,
    VALID_PROGRESSION_ACTIONS,
    WorkflowPolicyConfig,
    WorkflowState,
)
from projects.adapters import STAGE_ORDER
from projects.contracts import ErrorRecord, ExecutionStatus, StageResult


class WorkflowManager:
    """Manage per-run WorkflowState, progression controls, bounded retries, and tool loops."""

    def __init__(
        self,
        *,
        policy: Optional[WorkflowPolicyConfig] = None,
        context_manager: Optional[ContextManager] = None,
    ) -> None:
        self.policy = policy or WorkflowPolicyConfig()
        self.context_manager = context_manager
        self._workflows: dict[str, WorkflowState] = {}

    def _require(self, workflow_id: str) -> WorkflowState:
        if workflow_id not in self._workflows:
            raise KeyError(f"Workflow not found: {workflow_id}")
        return self._workflows[workflow_id]

    def has_workflow(self, workflow_id: str) -> bool:
        return workflow_id in self._workflows

    def create_workflow(
        self,
        workflow_id: str,
        dataset_id: str,
        *,
        session_ref: Optional[str] = None,
    ) -> WorkflowState:
        if not workflow_id or not workflow_id.strip():
            raise ValueError("workflow_id must be a non-empty string.")
        if not dataset_id or not dataset_id.strip():
            raise ValueError("dataset_id must be a non-empty string.")
        if workflow_id in self._workflows:
            raise ValueError(f"Workflow already exists: {workflow_id}")
        state = WorkflowState(
            workflow_id=workflow_id,
            dataset_id=dataset_id,
            session_ref=session_ref,
        )
        self._workflows[workflow_id] = state
        return copy.deepcopy(state)

    def get_workflow(self, workflow_id: str) -> WorkflowState:
        return copy.deepcopy(self._require(workflow_id))

    def transition_stage(
        self,
        workflow_id: str,
        stage: str,
        new_status: ExecutionStatus,
        *,
        reason: Optional[str] = None,
    ) -> WorkflowState:
        if stage not in STAGE_ORDER:
            raise ValueError(f"Unsupported stage identifier: {stage}")
        state = self._require(workflow_id)
        current = state.stage_statuses.get(stage, "Not Started")
        if new_status not in ALLOWED_STATUS_TRANSITIONS.get(current, set()):
            raise ValueError(f"Invalid transition for {stage}: {current} -> {new_status}")
        now = utc_now_iso_z()
        state.current_stage = stage
        state.stage_statuses[stage] = new_status
        state.updated_at = now
        if reason:
            state.recovery_history.append(
                {
                    "timestamp_utc": now,
                    "stage": stage,
                    "action": "transition",
                    "from_status": current,
                    "to_status": new_status,
                    "reason": reason,
                }
            )
        return copy.deepcopy(state)

    def record_error(self, workflow_id: str, error: ErrorRecord) -> None:
        state = self._require(workflow_id)
        state.error_history.append(copy.deepcopy(error))
        state.updated_at = utc_now_iso_z()

    def record_decision(
        self,
        workflow_id: str,
        stage: str,
        action: ProgressionAction,
        reason: str,
        attempt: Optional[int] = None,
    ) -> dict[str, Any]:
        if action not in VALID_PROGRESSION_ACTIONS:
            raise ValueError(f"Unsupported progression action: {action}")
        state = self._require(workflow_id)
        now = utc_now_iso_z()
        entry: dict[str, Any] = {
            "timestamp_utc": now,
            "stage": stage,
            "action": action,
            "reason": reason,
        }
        if attempt is not None:
            entry["attempt"] = attempt
        state.recovery_history.append(entry)
        state.updated_at = now
        return copy.deepcopy(entry)

    def handle_error(
        self,
        workflow_id: str,
        error: ErrorRecord,
        *,
        requirement_changed: bool = False,
        affected_stage: Optional[str] = None,
    ) -> ProgressionAction:
        """Apply bounded recovery rules for the four approved ErrorClass values."""
        state = self._require(workflow_id)
        self.record_error(workflow_id, error)

        if requirement_changed and self.context_manager is not None and state.session_ref is not None:
            target = affected_stage or (error.stage if error.stage in STAGE_ORDER else None)
            invalidated = self.context_manager.invalidate_downstream(
                state.session_ref,
                target,
                reason=error.message,
            )
            self.record_decision(
                workflow_id,
                target or "P1",
                "repeat",
                f"Requirement changed; invalidated {', '.join(invalidated)} for stage re-execution.",
            )
            return "repeat"

        if error.error_class == "Temporary":
            key = f"{error.stage}:{error.error_class}"
            attempts = state.retry_counts.get(key, 0)
            if attempts < self.policy.max_temp_retries:
                next_attempt = attempts + 1
                state.retry_counts[key] = next_attempt
                self.record_decision(
                    workflow_id,
                    error.stage,
                    "repeat",
                    f"Temporary failure retry {next_attempt}/{self.policy.max_temp_retries}: {error.message}",
                    attempt=next_attempt,
                )
                return "repeat"
            self.record_decision(
                workflow_id,
                error.stage,
                "stop",
                f"Temporary retry limit exhausted ({self.policy.max_temp_retries}): {error.message}",
                attempt=attempts,
            )
            return "stop"

        if error.error_class == "Input/structure":
            self.record_decision(
                workflow_id,
                error.stage,
                "stop",
                f"Invalid input/structure rejected without blind retry: {error.message}",
            )
            return "stop"

        if error.error_class == "Analytical control":
            if error.stage in STAGE_ORDER:
                self.transition_stage(workflow_id, error.stage, "Held", reason=error.message)
            self.record_decision(
                workflow_id,
                error.stage,
                "hold",
                f"Analytical control hold: {error.message}",
            )
            return "hold"

        # Execution error: stop affected stage and block downstream progression.
        if error.stage in STAGE_ORDER:
            self.transition_stage(workflow_id, error.stage, "Failed", reason=error.message)
            self._block_downstream(workflow_id, error.stage, "Blocked by upstream Execution failure.")
        self.record_decision(
            workflow_id,
            error.stage,
            "stop",
            f"Execution failure stopped workflow: {error.message}",
        )
        return "stop"

    def check_reuse(
        self,
        workflow_id: str,
        stage: str,
        domain_name: Optional[str],
        expected_versions: dict[str, Optional[str]],
    ) -> Optional[StageResult]:
        """Delegate reuse eligibility strictly to ContextManager.get_reusable_stage_output()."""
        state = self._require(workflow_id)
        if self.context_manager is None or state.session_ref is None:
            return None
        reusable = self.context_manager.get_reusable_stage_output(
            session_id=state.session_ref,
            stage=stage,
            dataset_id=state.dataset_id,
            domain_name=domain_name,
            expected_versions=expected_versions,
        )
        if reusable is not None:
            self.record_decision(
                workflow_id,
                stage,
                "reuse",
                "Reused Completed StageResult from ContextManager.",
            )
        return reusable

    def finalize_workflow(
        self,
        workflow_id: str,
        final_status: ExecutionStatus,
        *,
        reason: Optional[str] = None,
    ) -> WorkflowState:
        if final_status not in TERMINAL_EXECUTION_STATUSES:
            raise ValueError(f"final_status must be terminal, got '{final_status}'.")
        state = self._require(workflow_id)
        now = utc_now_iso_z()
        state.final_status = final_status
        state.finished_at = now
        state.updated_at = now
        if reason:
            state.recovery_history.append(
                {
                    "timestamp_utc": now,
                    "stage": state.current_stage or "workflow",
                    "action": "finalize",
                    "final_status": final_status,
                    "reason": reason,
                }
            )
        return copy.deepcopy(state)

    def run_bounded_tool_loop(
        self,
        workflow_id: str,
        dispatcher: ToolDispatcher,
        next_call_fn: Callable[[list[ToolCallResponse]], Optional[ToolCallRequest]],
        *,
        python_sql_authorised: bool = False,
    ) -> list[ToolCallResponse]:
        """Execute a bounded Gemini/Python tool-calling loop with strict max_tool_iterations."""
        state = self._require(workflow_id)
        responses: list[ToolCallResponse] = []

        while state.tool_call_count < self.policy.max_tool_iterations:
            proposal = next_call_fn(responses)
            if proposal is None:
                self.record_decision(
                    workflow_id,
                    state.current_stage or "workflow",
                    "proceed",
                    "Tool loop completed with no further tool proposals.",
                )
                return responses

            state.tool_call_count += 1
            resp = dispatcher.dispatch(
                proposal,
                active_dataset_id=state.dataset_id,
                python_sql_authorised=python_sql_authorised,
            )
            responses.append(resp)

            if resp.error is not None:
                action = self.handle_error(workflow_id, resp.error)
                if action in ("stop", "hold"):
                    return responses
            else:
                self.record_decision(
                    workflow_id,
                    proposal.stage,
                    "proceed",
                    f"Tool '{proposal.tool_name}' dispatched and passed.",
                    attempt=state.tool_call_count,
                )

        # Max iterations reached without natural completion.
        self.record_decision(
            workflow_id,
            state.current_stage or "workflow",
            "stop",
            f"Tool loop stopped at max_tool_iterations={self.policy.max_tool_iterations}.",
            attempt=state.tool_call_count,
        )
        return responses

    def _block_downstream(self, workflow_id: str, from_stage: str, reason: str) -> None:
        if from_stage not in STAGE_ORDER:
            return
        state = self._require(workflow_id)
        idx = STAGE_ORDER.index(from_stage)
        for downstream in STAGE_ORDER[idx + 1 :]:
            if state.stage_statuses.get(downstream) == "Not Started":
                self.transition_stage(workflow_id, downstream, "Blocked", reason=reason)
