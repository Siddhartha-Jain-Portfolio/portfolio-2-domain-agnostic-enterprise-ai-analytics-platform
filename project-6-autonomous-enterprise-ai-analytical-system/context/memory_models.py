"""MQ2 Day 3 memory models reusing approved MQ1 contracts."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Literal, Optional

from projects.contracts import (
    AnalyticsRequest,
    AnalyticsResponse,
    StageResult,
    ValidationStateRecord,
)
from projects.domain_context import DomainContextBundle

FollowUpType = Literal[
    "clarification",
    "changed_requirement",
    "new_question",
    "dataset_change",
]


def utc_now_iso_z() -> str:
    """Return current UTC timestamp in ISO-8601 format ending with 'Z'."""
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def default_unresolved_validation_state(reason: Optional[str] = None) -> ValidationStateRecord:
    """Return unresolved default ValidationStateRecord (confidence_score derives to None)."""
    msg = reason or "Nova Retail DQF/RV counts unavailable; confidence score not established (None)."
    return ValidationStateRecord(
        check_statuses={"integration_foundation": "NOT_RUN"},
        correction_status="NONE_REQUIRED",
        release_state="HELD_UNRESOLVED",
        dqf_count=None,
        rv_count=None,
        limitations=[msg],
    )


@dataclass
class ContextTurn:
    """Append-only interaction turn composing MQ1 request and response contracts."""

    turn_id: str
    timestamp_utc: str
    request: AnalyticsRequest
    response: AnalyticsResponse
    follow_up_type: FollowUpType


@dataclass
class SessionContext:
    """Approved nine-field session-level context structure for MQ2."""

    session_id: str
    active_dataset_id: str
    active_domain_name: Optional[str] = None
    domain_bundle: Optional[DomainContextBundle] = None
    turn_history: list[ContextTurn] = field(default_factory=list)
    latest_stage_outputs: dict[str, StageResult] = field(default_factory=dict)
    latest_validation_state: Optional[ValidationStateRecord] = None
    limitations: list[str] = field(default_factory=list)
    updated_at: str = field(default_factory=utc_now_iso_z)
