"""Application-level contracts verified against active P1-P5 Specifications."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Literal, Optional

# P5-SPEC-v1.3 Section 10.1 — Three-layer state model (Formally Approved)
CheckStatus = Literal[
    "PASSED",
    "FAILED",
    "CONDITIONAL",
    "BLOCKED",
    "NOT_RUN",
    "UNAVAILABLE",
    "NOT_APPLICABLE",
    "UNRESOLVED",
]

CorrectionStatus = Literal[
    "NONE_REQUIRED",
    "EXPLANATION_CORRECTION_IN_PROGRESS",
    "ROUTED_UPSTREAM_FOR_CORRECTION",
    "REVALIDATING",
    "CORRECTION_SUCCEEDED",
    "CORRECTION_FAILED",
]

ReleaseState = Literal[
    "RELEASE_VERIFIED",
    "RELEASE_CONDITIONAL",
    "HELD_BLOCKED",
    "HELD_UNRESOLVED",
]


def is_iso8601_utc_z(value: Optional[str]) -> bool:
    """Return True if value is a valid ISO-8601 UTC timestamp ending with 'Z'."""
    if not value or not isinstance(value, str) or not value.endswith("Z"):
        return False
    try:
        datetime.fromisoformat(value.replace("Z", "+00:00"))
        return True
    except ValueError:
        return False


def compute_confidence_score(dqf: Optional[int], rv: Optional[int]) -> Optional[float]:
    """Compute P5-SPEC-v1.3 Confidence Score = 100 - (DQF * 15) - (RV * 25).

    Returns None when DQF or RV is unavailable; never invents a score.
    """
    if dqf is None or rv is None:
        return None
    if dqf < 0 or rv < 0:
        raise ValueError("DQF and RV counts must be non-negative.")
    return float(100 - (dqf * 15) - (rv * 25))


@dataclass
class ConnectionCheckResult:
    """Result of an external service connection or capability check."""

    service: str
    operation: str
    status: Literal["Passed", "Failed", "Blocked", "Not Run"]
    details: dict[str, Any] = field(default_factory=dict)
    error: Optional[str] = None
    cost_boundary_note: str = "Verified within ₹0/$0 no-cost boundary."


@dataclass
class InterfaceStatus:
    """Honest capability status for a P1-P5 application-facing interface."""

    project: str
    spec_version: str
    si_version: str
    schema_version: Optional[str]
    upstream_executable_code_available: bool
    available_capabilities: list[str]
    unavailable_capabilities: list[str]
    limitations: list[str] = field(default_factory=list)


@dataclass
class StepRecord:
    """P4 Specification v1.0.7 Section 13.1/13.5 StepRecord runtime contract."""

    workflow_id: str
    run_id: str
    step_id: str
    sequence: int
    status: str
    started_at: Optional[str] = None
    finished_at: Optional[str] = None
    tool_name: Optional[str] = None
    data: Any = None
    output_id: Optional[str] = None
    query_component_ref: Optional[str] = "unavailable"
    error: Optional[dict[str, Any]] = None
    evidence_type: str = "local_controller"
    notes: Optional[str] = None

    def validate(self) -> list[str]:
        """Validate StepRecord timestamps (ISO-8601 UTC Z) and required fields."""
        errors: list[str] = []
        if not self.workflow_id or not self.run_id or not self.step_id:
            errors.append("workflow_id, run_id, and step_id are required.")
        if self.started_at is not None and not is_iso8601_utc_z(self.started_at):
            errors.append("started_at must be ISO-8601 UTC with 'Z' suffix.")
        if self.finished_at is not None and not is_iso8601_utc_z(self.finished_at):
            errors.append("finished_at must be ISO-8601 UTC with 'Z' suffix.")
        if not self.query_component_ref:
            errors.append("query_component_ref must be set or explicitly 'unavailable'.")
        return errors


@dataclass
class ValidationStateRecord:
    """P5-SPEC-v1.3 three-layer validation and release-state record."""

    check_statuses: dict[str, CheckStatus]
    correction_status: CorrectionStatus
    release_state: ReleaseState
    dqf_count: Optional[int] = None
    rv_count: Optional[int] = None
    revalidation_completed: bool = False
    limitations: list[str] = field(default_factory=list)

    @property
    def confidence_score(self) -> Optional[float]:
        """Return calculated confidence score or None if DQF/RV unavailable."""
        return compute_confidence_score(self.dqf_count, self.rv_count)

    def validate(self) -> list[str]:
        """Enforce P5-SPEC-v1.3 governance rules (CORRECTION_SUCCEEDED requires revalidation)."""
        errors: list[str] = []
        if self.correction_status == "CORRECTION_SUCCEEDED" and not self.revalidation_completed:
            errors.append("CORRECTION_SUCCEEDED requires revalidation_completed=True before release.")
        if self.release_state == "RELEASE_VERIFIED":
            if self.rv_count is not None and self.rv_count > 0:
                errors.append("RELEASE_VERIFIED is invalid when rv_count > 0.")
            if any(v in ("FAILED", "BLOCKED", "NOT_RUN") for v in self.check_statuses.values()):
                errors.append("RELEASE_VERIFIED cannot be assigned with FAILED/BLOCKED/NOT_RUN checks.")
        return errors


# --- MQ1 Day 3 Application-Level Orchestration & Status Contracts ---

ExecutionStatus = Literal[
    "Not Started",
    "In Progress",
    "Completed",
    "Failed",
    "Blocked",
    "Held",
    "Skipped",
]

ErrorClass = Literal[
    "Temporary",
    "Input/structure",
    "Execution",
    "Analytical control",
]


@dataclass
class ErrorRecord:
    """Structured Day 3 execution or validation error record (Master Blueprint Sec. 8.5)."""

    error_class: ErrorClass
    stage: str
    message: str
    recoverable: bool = False


@dataclass
class StageResult:
    """Uniform per-stage result returned by P1-P5 adapters to the central orchestrator."""

    stage: str
    execution_status: ExecutionStatus
    spec_version: Optional[str] = None
    si_version: Optional[str] = None
    schema_version: Optional[str] = None
    sources_loaded: bool = False
    validation_performed: bool = False
    validation_errors: list[str] = field(default_factory=list)
    limitations: list[str] = field(default_factory=list)
    error: Optional[ErrorRecord] = None
    output: Any = None


@dataclass
class AnalyticsRequest:
    """Structured input contract for run_enterprise_analytics(user_query, dataset_id, ...)."""

    user_query: str
    dataset_id: str
    domain_folder: Optional[str] = None
    domain_name: Optional[str] = None
    stage_payloads: dict[str, Any] = field(default_factory=dict)


@dataclass
class AnalyticsResponse:
    """Structured orchestrator output keeping execution status distinct from P5 validation_state."""

    request: AnalyticsRequest
    overall_status: ExecutionStatus
    stage_results: dict[str, StageResult] = field(default_factory=dict)
    domain_context_loaded: bool = False
    domain_document_count: int = 0
    validation_state: Optional[ValidationStateRecord] = None
    limitations: list[str] = field(default_factory=list)
    errors: list[ErrorRecord] = field(default_factory=list)
