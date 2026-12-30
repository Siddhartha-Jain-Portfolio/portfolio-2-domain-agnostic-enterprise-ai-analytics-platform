"""Uniform P1-P5 adapter layer wrapping Day 2 interfaces without modifying them."""

from __future__ import annotations

from typing import Any, Optional

from projects.contracts import ErrorRecord, StageResult, StepRecord, ValidationStateRecord
from projects.p1_interface import P1Interface
from projects.p2_interface import P2Interface
from projects.p3_interface import P3Interface
from projects.p4_interface import P4Interface
from projects.p5_interface import P5Interface

STAGE_ORDER: tuple[str, ...] = ("P1", "P2", "P3", "P4", "P5")


def _build_interface(stage: str) -> Any:
    mapping = {
        "P1": P1Interface,
        "P2": P2Interface,
        "P3": P3Interface,
        "P4": P4Interface,
        "P5": P5Interface,
    }
    if stage not in mapping:
        raise ValueError(f"Unsupported stage identifier: {stage}")
    return mapping[stage]()


def run_stage_adapter(stage: str, payload: Optional[Any] = None) -> StageResult:
    """Load sources and run available structural/contract validation for a P1-P5 stage."""
    try:
        iface = _build_interface(stage)
        status = iface.get_status()
    except Exception as exc:  # noqa: BLE001
        return StageResult(
            stage=stage,
            execution_status="Failed",
            sources_loaded=False,
            validation_performed=False,
            error=ErrorRecord(
                error_class="Execution",
                stage=stage,
                message=f"Failed to initialize stage interface: {exc}",
                recoverable=False,
            ),
        )

    try:
        iface.load_sources()
    except Exception as exc:  # noqa: BLE001
        err = ErrorRecord(
            error_class="Execution",
            stage=stage,
            message=f"Failed to load upstream sources: {exc}",
            recoverable=False,
        )
        return StageResult(
            stage=stage,
            execution_status="Failed",
            spec_version=status.spec_version,
            si_version=status.si_version,
            schema_version=status.schema_version,
            sources_loaded=False,
            validation_performed=False,
            limitations=list(status.limitations),
            error=err,
        )

    if payload is None:
        return StageResult(
            stage=stage,
            execution_status="Skipped",
            spec_version=status.spec_version,
            si_version=status.si_version,
            schema_version=status.schema_version,
            sources_loaded=True,
            validation_performed=False,
            limitations=list(status.limitations)
            + ["No stage payload supplied; autonomous upstream execution is deferred to MQ2-MQ3."],
        )

    validation_errors: list[str] = []
    try:
        if stage in ("P1", "P2", "P3"):
            if not isinstance(payload, dict):
                err = ErrorRecord(
                    error_class="Input/structure",
                    stage=stage,
                    message=f"{stage} payload must be a dict instance for JSON Schema validation.",
                    recoverable=True,
                )
                return StageResult(
                    stage=stage,
                    execution_status="Failed",
                    spec_version=status.spec_version,
                    si_version=status.si_version,
                    schema_version=status.schema_version,
                    sources_loaded=True,
                    validation_performed=False,
                    limitations=list(status.limitations),
                    error=err,
                )
            validation_errors = iface.validate_instance(payload)
        elif stage == "P4":
            if isinstance(payload, StepRecord):
                validation_errors = iface.validate_step_record(payload)
            elif isinstance(payload, str):
                ok, reason = iface.validate_sql_policy(payload)
                if not ok:
                    validation_errors = [reason or "SQL policy check failed."]
            else:
                err = ErrorRecord(
                    error_class="Input/structure",
                    stage="P4",
                    message="P4 payload must be a StepRecord or SQL string.",
                    recoverable=True,
                )
                return StageResult(
                    stage="P4",
                    execution_status="Failed",
                    spec_version=status.spec_version,
                    si_version=status.si_version,
                    schema_version=status.schema_version,
                    sources_loaded=True,
                    validation_performed=False,
                    limitations=list(status.limitations),
                    error=err,
                )
        elif stage == "P5":
            if not isinstance(payload, ValidationStateRecord):
                err = ErrorRecord(
                    error_class="Input/structure",
                    stage="P5",
                    message="P5 payload must be a ValidationStateRecord.",
                    recoverable=True,
                )
                return StageResult(
                    stage="P5",
                    execution_status="Failed",
                    spec_version=status.spec_version,
                    si_version=status.si_version,
                    schema_version=status.schema_version,
                    sources_loaded=True,
                    validation_performed=False,
                    limitations=list(status.limitations),
                    error=err,
                )
            validation_errors = iface.validate_state_record(payload)
    except Exception as exc:  # noqa: BLE001
        return StageResult(
            stage=stage,
            execution_status="Failed",
            spec_version=status.spec_version,
            si_version=status.si_version,
            schema_version=status.schema_version,
            sources_loaded=True,
            validation_performed=False,
            limitations=list(status.limitations),
            error=ErrorRecord(
                error_class="Execution",
                stage=stage,
                message=f"Unexpected validation error: {exc}",
                recoverable=False,
            ),
        )

    if validation_errors:
        err = ErrorRecord(
            error_class="Input/structure",
            stage=stage,
            message=f"{stage} validation failed with {len(validation_errors)} error(s).",
            recoverable=True,
        )
        return StageResult(
            stage=stage,
            execution_status="Failed",
            spec_version=status.spec_version,
            si_version=status.si_version,
            schema_version=status.schema_version,
            sources_loaded=True,
            validation_performed=True,
            validation_errors=validation_errors,
            limitations=list(status.limitations),
            error=err,
        )

    return StageResult(
        stage=stage,
        execution_status="Completed",
        spec_version=status.spec_version,
        si_version=status.si_version,
        schema_version=status.schema_version,
        sources_loaded=True,
        validation_performed=True,
        limitations=list(status.limitations)
        + ["Structural/contract validation passed; autonomous analytical execution remains deferred to MQ2-MQ3."],
        output=payload,
    )
