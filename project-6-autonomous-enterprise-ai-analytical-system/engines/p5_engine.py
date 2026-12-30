"""P5 — Validation and Confidence Engine (B-01 Stage B1-3, P5-SPEC-v1.3)."""

from __future__ import annotations

from typing import Optional

from projects.contracts import (
    CheckStatus,
    CorrectionStatus,
    ErrorRecord,
    ReleaseState,
    StageResult,
    ValidationStateRecord,
)
from projects.p5_interface import P5Interface
from validation.evidence_framework import FindingRecord, validate_counted_findings


class P5Engine:
    """Run deterministic DQF/RV checks on P4 results without inventing missing counts or scores."""

    def __init__(self, *, interface: Optional[P5Interface] = None) -> None:
        self.interface = interface or P5Interface()

    def run(
        self,
        p4_result: StageResult,
        *,
        dqf_count: Optional[int] = None,
        rv_count: Optional[int] = None,
        counted_findings: Optional[list[FindingRecord]] = None,
        check_statuses: Optional[dict[str, CheckStatus]] = None,
        correction_status: CorrectionStatus = "NONE_REQUIRED",
        revalidation_completed: bool = False,
    ) -> StageResult:
        """Build and validate a P5-SPEC-v1.3 ValidationStateRecord with finding-level traceability."""
        status = self.interface.get_status()
        if not isinstance(p4_result, StageResult) or p4_result.execution_status not in ("Completed", "Held"):
            return StageResult(
                stage="P5",
                execution_status="Blocked",
                spec_version=status.spec_version,
                si_version=status.si_version,
                schema_version=status.schema_version,
                sources_loaded=False,
                validation_performed=False,
                error=ErrorRecord(
                    error_class="Input/structure",
                    stage="P5",
                    message="P5 requires a Completed or Held P4 StageResult.",
                    recoverable=True,
                ),
            )

        self.interface.load_sources()
        limitations: list[str] = []

        # Missing evidence -> HELD_UNRESOLVED (never treated as zero findings)
        if p4_result.execution_status == "Held" or (
            counted_findings is None and (dqf_count is None or rv_count is None)
        ):
            checks = dict(check_statuses or {"dqf_checks": "UNAVAILABLE", "rv_checks": "UNAVAILABLE"})
            limitations.append("DQF/RV counts unavailable; confidence_score evaluates to None (never invented).")
            record = ValidationStateRecord(
                check_statuses=checks,
                correction_status=correction_status,
                release_state="HELD_UNRESOLVED",
                dqf_count=None,
                rv_count=None,
                revalidation_completed=revalidation_completed,
                limitations=limitations,
            )
            exec_status = "Held"
        elif counted_findings is None:
            # Restore original P5/MQ3 rule: bare integer counts without counted_findings are unsupported
            return StageResult(
                stage="P5",
                execution_status="Failed",
                spec_version=status.spec_version,
                si_version=status.si_version,
                schema_version=status.schema_version,
                sources_loaded=True,
                validation_performed=True,
                validation_errors=[
                    "Unsupported bare integer dqf_count/rv_count without counted_findings evidence records."
                ],
                error=ErrorRecord(
                    error_class="Input/structure",
                    stage="P5",
                    message="CALCULATION_BLOCKED: counted_findings records are required to substantiate DQF/RV counts.",
                    recoverable=True,
                ),
            )
        else:
            finding_errors = validate_counted_findings(
                counted_findings,
                dqf_count=dqf_count,
                rv_count=rv_count,
            )
            if finding_errors:
                return StageResult(
                    stage="P5",
                    execution_status="Failed",
                    spec_version=status.spec_version,
                    si_version=status.si_version,
                    schema_version=status.schema_version,
                    sources_loaded=True,
                    validation_performed=True,
                    validation_errors=finding_errors,
                    error=ErrorRecord(
                        error_class="Input/structure",
                        stage="P5",
                        message=f"CALCULATION_BLOCKED: counted_findings failed with {len(finding_errors)} error(s).",
                        recoverable=True,
                    ),
                )
            resolved_dqf = sum(1 for f in counted_findings if f.category == "DQF")
            resolved_rv = sum(1 for f in counted_findings if f.category == "RV")
            checks = dict(check_statuses or {"dqf_checks": "PASSED", "rv_checks": "PASSED"})
            has_blocking_check = any(v in ("FAILED", "BLOCKED", "NOT_RUN", "UNRESOLVED") for v in checks.values())
            release: ReleaseState
            if resolved_rv > 0 or has_blocking_check:
                release = "HELD_BLOCKED"
                limitations.append("Release blocked due to failing/unresolved checks or rv_count > 0.")
            elif resolved_dqf > 0 or any(v == "CONDITIONAL" for v in checks.values()):
                release = "RELEASE_CONDITIONAL"
            else:
                release = "RELEASE_VERIFIED"

            record = ValidationStateRecord(
                check_statuses=checks,
                correction_status=correction_status,
                release_state=release,
                dqf_count=resolved_dqf,
                rv_count=resolved_rv,
                revalidation_completed=revalidation_completed,
                limitations=limitations,
            )
            exec_status = "Completed" if release in ("RELEASE_VERIFIED", "RELEASE_CONDITIONAL") else "Held"

        errors = self.interface.validate_state_record(record)
        if errors:
            return StageResult(
                stage="P5",
                execution_status="Failed",
                spec_version=status.spec_version,
                si_version=status.si_version,
                schema_version=status.schema_version,
                sources_loaded=True,
                validation_performed=True,
                validation_errors=errors,
                error=ErrorRecord(
                    error_class="Input/structure",
                    stage="P5",
                    message=f"P5 ValidationStateRecord failed with {len(errors)} error(s).",
                    recoverable=True,
                ),
            )

        return StageResult(
            stage="P5",
            execution_status=exec_status,
            spec_version=status.spec_version,
            si_version=status.si_version,
            schema_version=status.schema_version,
            sources_loaded=True,
            validation_performed=True,
            limitations=list(record.limitations),
            output=record,
        )
