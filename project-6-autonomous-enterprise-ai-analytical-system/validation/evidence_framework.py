"""Domain-independent evidence generation, classification, readiness, and finding-validation core.

Derived from Project 5 MQ3_Confidence_Scoring_Engine_v1_4.py without hardcoding any enterprise,
dataset, table name, business rule, KPI, or finding count.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal, Optional

ObservationStatus = Literal["OBSERVED", "NO_ISSUE", "ERROR", "BLOCKED", "NOT_RUN", "UNAVAILABLE"]
FindingCategory = Literal["DQF", "RV"]
ClassificationStatus = Literal[
    "POTENTIAL",
    "CONFIRMED_DQF",
    "CONFIRMED_RV",
    "UNRESOLVED",
    "REJECTED",
]
ReadinessStatus = Literal["READY", "HELD_UNRESOLVED", "BLOCKED"]


@dataclass
class ValidationObservation:
    """Raw observation from a validation check. Never automatically a confirmed DQF or RV."""

    observation_id: str
    check_id: str
    enterprise_id: str
    dataset_id: str
    status: ObservationStatus
    summary: str
    execution_ref: Optional[str] = None
    observed_value: Any = None
    expected_condition: Optional[str] = None
    evidence_refs: list[str] = field(default_factory=list)
    notes: Optional[str] = None


@dataclass
class FindingRecord:
    """Finding-level record aligned to Project 5 MQ3_Confidence_Scoring_Engine_v1_4.py."""

    issue_ref: str
    category: FindingCategory
    source_file: str
    source_version: str
    affected_output: str
    evidence_refs: list[str]
    duplicate_review_ref: str
    classification_status: ClassificationStatus
    criterion_ref: Optional[str] = None
    business_rule_ref: Optional[str] = None
    mq2_check_ref: Optional[str] = None
    execution_ref: Optional[str] = None
    notes: Optional[str] = None

    def validate(self) -> list[str]:
        """Validate structural completeness and traceability for this finding record."""
        errors: list[str] = []
        for fname in (
            "issue_ref",
            "source_file",
            "source_version",
            "affected_output",
            "duplicate_review_ref",
        ):
            val = getattr(self, fname)
            if not isinstance(val, str) or not val.strip():
                errors.append(f"FindingRecord.{fname} must be a non-empty string.")
        if not self.evidence_refs or any(not isinstance(r, str) or not r.strip() for r in self.evidence_refs):
            errors.append(f"FindingRecord({self.issue_ref!r}) requires non-empty evidence_refs.")
        if self.category == "DQF":
            if not self.criterion_ref or not self.criterion_ref.strip():
                errors.append(f"DQF({self.issue_ref!r}) requires criterion_ref (MQ1 criterion).")
        elif self.category == "RV":
            if not self.business_rule_ref or not self.business_rule_ref.strip():
                errors.append(f"RV({self.issue_ref!r}) requires business_rule_ref.")
            if not self.mq2_check_ref or not self.mq2_check_ref.strip():
                errors.append(f"RV({self.issue_ref!r}) requires mq2_check_ref.")
        else:
            errors.append(f"Unsupported category: {self.category!r}.")
        if self.classification_status == "CONFIRMED_DQF" and self.category != "DQF":
            errors.append(f"CONFIRMED_DQF status mismatches category {self.category!r}.")
        if self.classification_status == "CONFIRMED_RV" and self.category != "RV":
            errors.append(f"CONFIRMED_RV status mismatches category {self.category!r}.")
        return errors


@dataclass
class CheckSpec:
    """Enterprise-configured validation check specification (database-independent)."""

    check_id: str
    category: FindingCategory
    description: str
    source_ref: str
    sql_template: Optional[str] = None
    business_rule_ref: Optional[str] = None
    kpi_ref: Optional[str] = None
    hold_reason: Optional[str] = None


@dataclass
class EnterpriseValidationConfig:
    """Declarative enterprise-specific validation configuration."""

    enterprise_id: str
    dataset_id: str
    database_type: str
    schema_version: str
    metadata_available: bool
    ground_truth_available: bool
    approved_thresholds: bool
    tables: list[str] = field(default_factory=list)
    dqf_checks: list[CheckSpec] = field(default_factory=list)
    rv_checks: list[CheckSpec] = field(default_factory=list)
    unresolved_dependencies: list[str] = field(default_factory=list)

    @classmethod
    def from_json(cls, path: Path | str) -> "EnterpriseValidationConfig":
        """Load and minimally validate an enterprise configuration JSON file."""
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        for required in ("enterprise_id", "dataset_id", "database_type", "schema_version"):
            if not data.get(required):
                raise ValueError(f"Enterprise config missing required field: {required}")
        return cls(
            enterprise_id=data["enterprise_id"],
            dataset_id=data["dataset_id"],
            database_type=data["database_type"],
            schema_version=data["schema_version"],
            metadata_available=bool(data.get("metadata_available", False)),
            ground_truth_available=bool(data.get("ground_truth_available", False)),
            approved_thresholds=bool(data.get("approved_thresholds", False)),
            tables=list(data.get("tables", [])),
            dqf_checks=[CheckSpec(**c) for c in data.get("dqf_checks", [])],
            rv_checks=[CheckSpec(**c) for c in data.get("rv_checks", [])],
            unresolved_dependencies=list(data.get("unresolved_dependencies", [])),
        )


@dataclass
class ReadinessReport:
    """Reusable enterprise validation readiness assessment."""

    enterprise_id: str
    dataset_id: str
    status: ReadinessStatus
    checks_passed: list[str] = field(default_factory=list)
    blocking_gaps: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def is_ready(self) -> bool:
        return self.status == "READY"


@dataclass
class EvidenceBundle:
    """Traceable container holding raw observations and classified findings for P5."""

    enterprise_id: str
    dataset_id: str
    observations: list[ValidationObservation] = field(default_factory=list)
    findings: list[FindingRecord] = field(default_factory=list)
    limitations: list[str] = field(default_factory=list)

    @property
    def confirmed_findings(self) -> list[FindingRecord]:
        return [
            f
            for f in self.findings
            if f.classification_status in ("CONFIRMED_DQF", "CONFIRMED_RV")
        ]

    @property
    def unresolved_findings(self) -> list[FindingRecord]:
        return [f for f in self.findings if f.classification_status in ("POTENTIAL", "UNRESOLVED")]

    @property
    def dqf_count(self) -> int:
        return sum(1 for f in self.confirmed_findings if f.category == "DQF")

    @property
    def rv_count(self) -> int:
        return sum(1 for f in self.confirmed_findings if f.category == "RV")


def assess_enterprise_readiness(
    config: EnterpriseValidationConfig,
    *,
    observations: Optional[list[ValidationObservation]] = None,
    findings: Optional[list[FindingRecord]] = None,
) -> ReadinessReport:
    """Evaluate whether an enterprise has sufficient metadata, mappings, and evidence for P5."""
    passed: list[str] = []
    gaps: list[str] = []
    warnings: list[str] = []

    if config.metadata_available and config.tables:
        passed.append("schema_and_metadata")
    else:
        gaps.append("Schema/metadata unavailable or no tables configured.")

    if config.dqf_checks:
        passed.append("dqf_criteria_configured")
    else:
        gaps.append("No DQF validation checks configured.")

    if config.rv_checks:
        unmapped_rv = [c.check_id for c in config.rv_checks if not c.business_rule_ref and not c.hold_reason]
        if unmapped_rv:
            gaps.append(f"Incomplete RV business-rule mappings: {', '.join(unmapped_rv)}.")
        else:
            passed.append("rv_rule_mappings_checked")
        held_rv = [c.check_id for c in config.rv_checks if c.hold_reason]
        if held_rv:
            warnings.append(f"Held RV checks pending owner/scope resolution: {', '.join(held_rv)}.")
    else:
        gaps.append("No RV validation checks configured.")

    if config.ground_truth_available:
        passed.append("ground_truth_available")
    else:
        gaps.append("Ground-truth benchmarks unavailable.")

    if config.approved_thresholds:
        passed.append("approved_thresholds")
    else:
        gaps.append("Validation outcome/threshold decisions pending approval.")

    if config.unresolved_dependencies:
        warnings.append(f"Open dependencies: {', '.join(config.unresolved_dependencies)}.")

    if observations is not None:
        executed = [o for o in observations if o.status in ("OBSERVED", "NO_ISSUE")]
        if executed:
            passed.append("execution_coverage_present")
        else:
            gaps.append("No executed validation observations available.")

    if findings is not None:
        f_errors = validate_counted_findings(findings)
        if f_errors:
            gaps.extend(f_errors)
        else:
            passed.append("finding_records_valid")

    status: ReadinessStatus = "READY" if not gaps else "HELD_UNRESOLVED"
    return ReadinessReport(
        enterprise_id=config.enterprise_id,
        dataset_id=config.dataset_id,
        status=status,
        checks_passed=passed,
        blocking_gaps=gaps,
        warnings=warnings,
    )


def validate_counted_findings(
    counted_findings: list[FindingRecord],
    *,
    dqf_count: Optional[int] = None,
    rv_count: Optional[int] = None,
) -> list[str]:
    """Validate finding-level evidence, duplicate issue_ref prevention, and count parity."""
    errors: list[str] = []
    seen_refs: set[str] = set()
    actual_dqf = 0
    actual_rv = 0

    for item in counted_findings:
        if not isinstance(item, FindingRecord):
            errors.append("All counted_findings entries must be FindingRecord instances.")
            continue
        errors.extend(item.validate())
        if item.classification_status not in ("CONFIRMED_DQF", "CONFIRMED_RV"):
            errors.append(
                f"Finding {item.issue_ref!r} has status {item.classification_status!r} and cannot be counted."
            )
        if item.issue_ref in seen_refs:
            errors.append(f"Duplicate issue_ref detected: {item.issue_ref!r}.")
        else:
            seen_refs.add(item.issue_ref)
        if item.category == "DQF":
            actual_dqf += 1
        elif item.category == "RV":
            actual_rv += 1

    if dqf_count is not None and dqf_count != actual_dqf:
        errors.append(f"dqf_count ({dqf_count}) does not match confirmed DQF findings ({actual_dqf}).")
    if rv_count is not None and rv_count != actual_rv:
        errors.append(f"rv_count ({rv_count}) does not match confirmed RV findings ({actual_rv}).")

    return errors
