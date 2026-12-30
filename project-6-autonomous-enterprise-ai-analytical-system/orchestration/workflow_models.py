"""MQ3 Day 3 workflow state, policy, and tool-call contracts reusing MQ1/MQ2 types."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Any, Literal, Optional

from context.memory_models import utc_now_iso_z
from projects.adapters import STAGE_ORDER
from projects.contracts import ErrorRecord, ExecutionStatus

ProgressionAction = Literal[
    "proceed",
    "pause",
    "repeat",
    "reuse",
    "hold",
    "stop",
]

VALID_PROGRESSION_ACTIONS: tuple[str, ...] = (
    "proceed",
    "pause",
    "repeat",
    "reuse",
    "hold",
    "stop",
)

TERMINAL_EXECUTION_STATUSES: tuple[str, ...] = (
    "Completed",
    "Failed",
    "Blocked",
    "Held",
    "Skipped",
)

ALLOWED_STATUS_TRANSITIONS: dict[str, set[str]] = {
    "Not Started": {"In Progress", "Skipped", "Blocked", "Held", "Failed", "Completed"},
    "In Progress": {"Completed", "Failed", "Blocked", "Held", "In Progress"},
    "Skipped": {"In Progress", "Skipped", "Blocked", "Held", "Failed", "Completed"},
    "Held": {"In Progress", "Held", "Completed", "Failed", "Blocked"},
    "Completed": {"In Progress", "Completed", "Held", "Failed"},
    "Failed": {"In Progress", "Failed", "Blocked", "Held"},
    "Blocked": {"In Progress", "Blocked", "Failed", "Held"},
}


DEFAULT_APPROVED_PROJECT_IDS: tuple[str, ...] = ("portfolio-2-enterprise-ai",)
DEFAULT_APPROVED_DATASET_IDS: tuple[str, ...] = ("nova_retail",)


def _parse_allowlist_env(var_name: str, default: tuple[str, ...]) -> tuple[str, ...]:
    """Parse a comma-separated allowlist env var; empty/invalid falls back to safe defaults."""
    raw = os.environ.get(var_name, "")
    if not isinstance(raw, str) or not raw.strip():
        return default
    items = tuple(p.strip() for p in raw.split(",") if p.strip())
    return items if items else default


@dataclass
class WorkflowPolicyConfig:
    """Configurable bounded execution defaults approved for MQ3 Day 3 / MQ5 Day 1."""

    max_temp_retries: int = 2
    max_tool_iterations: int = 5
    max_rows: int = 100
    allow_live_sql: bool = False
    approved_project_ids: tuple[str, ...] = field(
        default_factory=lambda: _parse_allowlist_env("APPROVED_PROJECT_IDS", DEFAULT_APPROVED_PROJECT_IDS)
    )
    approved_dataset_ids: tuple[str, ...] = field(
        default_factory=lambda: _parse_allowlist_env("APPROVED_DATASET_IDS", DEFAULT_APPROVED_DATASET_IDS)
    )

    def __post_init__(self) -> None:
        if self.max_temp_retries < 0:
            raise ValueError("max_temp_retries must be >= 0.")
        if self.max_tool_iterations < 1:
            raise ValueError("max_tool_iterations must be >= 1.")
        if not (1 <= self.max_rows <= 100):
            raise ValueError("max_rows must be between 1 and 100.")
        if not self.approved_project_ids:
            raise ValueError("approved_project_ids must not be empty.")
        if not self.approved_dataset_ids:
            raise ValueError("approved_dataset_ids must not be empty.")


@dataclass
class WorkflowState:
    """Per-run workflow state referencing ContextManager via session_ref without duplicating it."""

    workflow_id: str
    dataset_id: str
    session_ref: Optional[str] = None
    current_stage: Optional[str] = None
    stage_statuses: dict[str, ExecutionStatus] = field(
        default_factory=lambda: {stage: "Not Started" for stage in STAGE_ORDER}
    )
    started_at: str = field(default_factory=utc_now_iso_z)
    updated_at: str = field(default_factory=utc_now_iso_z)
    finished_at: Optional[str] = None
    error_history: list[ErrorRecord] = field(default_factory=list)
    recovery_history: list[dict[str, Any]] = field(default_factory=list)
    tool_call_count: int = 0
    retry_counts: dict[str, int] = field(default_factory=dict)
    final_status: Optional[ExecutionStatus] = None


@dataclass
class ToolCallRequest:
    """Structured tool-call proposal received from Gemini or an internal Python caller."""

    tool_name: str
    args: dict[str, Any] = field(default_factory=dict)
    source: Literal["gemini", "python"] = "gemini"
    stage: str = "workflow"


@dataclass
class ToolCallResponse:
    """Structured result returned by the Python-controlled ToolDispatcher."""

    tool_name: str
    status: Literal["Passed", "Failed", "Blocked"]
    result: Any = None
    error: Optional[ErrorRecord] = None
    provenance: dict[str, Any] = field(default_factory=dict)
    timestamp_utc: str = field(default_factory=utc_now_iso_z)
