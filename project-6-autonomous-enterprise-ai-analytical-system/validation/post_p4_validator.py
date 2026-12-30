"""Dynamic post-P4 analytical validation component connecting P1/P2/P3/P4 to P5 (B-02).

Supports completely new business questions dynamically from P1/P2/P3 outputs with zero
hardcoded B01-B10 dependencies. Preserves Observation vs Finding separation, P5 contract,
and fail-closed HELD_UNRESOLVED behaviour when evidence or rule references are missing.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Optional

from projects.contracts import CheckStatus, CorrectionStatus, StageResult
from validation.evidence_framework import FindingRecord, ValidationObservation

_COMMENT_LINE_RE = re.compile(r"--[^\n]*")
_COMMENT_BLOCK_RE = re.compile(r"/\*.*?\*/", re.DOTALL)
_WS_RE = re.compile(r"\s+")


def _strip_sql_comments(sql: str) -> str:
    """Remove SQL line and block comments and normalize whitespace."""
    no_block = _COMMENT_BLOCK_RE.sub(" ", sql or "")
    no_line = _COMMENT_LINE_RE.sub(" ", no_block)
    return _WS_RE.sub(" ", no_line).strip()


def _normalize_expr(expr: str) -> str:
    return _WS_RE.sub(" ", (expr or "").strip()).lower()


def _expr_present_unnegated(sql_clean: str, expr: str) -> bool:
    """Check whether expr appears in active (comment-stripped) SQL without direct NOT negation."""
    low_sql = sql_clean.lower()
    low_expr = _normalize_expr(expr)
    if not low_expr:
        return False
    idx = low_sql.find(low_expr)
    if idx == -1:
        return False
    prefix = low_sql[max(0, idx - 12) : idx]
    if re.search(r"\bnot\s*\(?\s*$", prefix):
        return False
    return True


_SQL_EXPR_HINT_RE = re.compile(
    r"(=|<>|!=|<=|>=|<|>|\b(in|between|is\s+not?\s*null|like|count|sum|avg|min|max|group\s+by|join|and|or)\b)",
    re.IGNORECASE,
)


def _dedupe_preserve_order(items: list[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for item in items:
        s = str(item).strip()
        if not s:
            continue
        key = s.lower()
        if key not in seen:
            seen.add(key)
            out.append(s)
    return out


def _extract_string_list(value: Any, preferred_keys: tuple[str, ...] = ()) -> list[str]:
    if not isinstance(value, list):
        return []
    out: list[str] = []
    for entry in value:
        if isinstance(entry, str) and entry.strip():
            out.append(entry.strip())
        elif isinstance(entry, dict):
            for k in preferred_keys:
                v = entry.get(k)
                if isinstance(v, str) and v.strip():
                    out.append(v.strip())
                    break
    return out


def _looks_like_sql_expr(text: str) -> bool:
    return bool(text and _SQL_EXPR_HINT_RE.search(text))


@dataclass
class DynamicValidationSpec:
    """Question-specific validation specification derived dynamically from P1/P2/P3."""

    business_question_ref: str
    affected_output: str
    required_tables: list[str] = field(default_factory=list)
    required_columns: list[str] = field(default_factory=list)
    required_filters: list[str] = field(default_factory=list)
    required_joins: list[str] = field(default_factory=list)
    required_aggregations: list[str] = field(default_factory=list)
    expected_kpi_formula: Optional[str] = None
    expected_metric_key: Optional[str] = None
    expected_metric_value: Optional[float] = None
    metric_tolerance: float = 1e-6
    business_rule_ref: Optional[str] = None
    mq2_check_ref: Optional[str] = None
    # Traceability extracted from nested P3 v1.x blueprint sections (informational only)
    dimensions: list[str] = field(default_factory=list)
    analytical_grains: list[str] = field(default_factory=list)
    kpi_ids: list[str] = field(default_factory=list)
    metric_ids: list[str] = field(default_factory=list)
    business_rule_ids: list[str] = field(default_factory=list)
    declared_validation_ids: list[str] = field(default_factory=list)


def build_dynamic_validation_spec(
    p1_result: StageResult,
    p2_result: StageResult,
    p3_result: StageResult,
) -> DynamicValidationSpec:
    """Build a DynamicValidationSpec from upstream P1/P2/P3 outputs (supports flat & nested P3 schema)."""
    p1_out = p1_result.output if isinstance(p1_result.output, dict) else {}
    p3_out = p3_result.output if isinstance(p3_result.output, dict) else {}

    # Requirement identity (flat P1 -> nested P1 BPB -> nested P3 requirement)
    p1_bpb = p1_out.get("business_problem_blueprint") if isinstance(p1_out.get("business_problem_blueprint"), dict) else {}
    p1_req_ov = p1_bpb.get("requirement_overview") if isinstance(p1_bpb.get("requirement_overview"), dict) else {}
    p3_req = p3_out.get("requirement") if isinstance(p3_out.get("requirement"), dict) else {}
    req_ref = str(
        p1_out.get("requirement_id")
        or p1_req_ov.get("requirement_id")
        or p3_req.get("requirement_id")
        or "UNSPECIFIED-REQ"
    )

    # Nested P3 blueprint sections
    data_foundation = p3_out.get("data_foundation") if isinstance(p3_out.get("data_foundation"), dict) else {}
    handoff = p3_out.get("handoff") if isinstance(p3_out.get("handoff"), dict) else {}
    kpis = p3_out.get("kpis") if isinstance(p3_out.get("kpis"), list) else []
    metrics = p3_out.get("metrics") if isinstance(p3_out.get("metrics"), list) else []
    filters_raw = p3_out.get("filters") if isinstance(p3_out.get("filters"), list) else []
    aggs_raw = p3_out.get("aggregations") if isinstance(p3_out.get("aggregations"), list) else []
    dims_raw = p3_out.get("dimensions") if isinstance(p3_out.get("dimensions"), list) else []
    grains_raw = p3_out.get("analytical_grains") if isinstance(p3_out.get("analytical_grains"), list) else []
    rules_raw = p3_out.get("business_rules") if isinstance(p3_out.get("business_rules"), list) else []
    val_raw = p3_out.get("validation") if isinstance(p3_out.get("validation"), list) else []

    # Tables: flat -> nested data_foundation -> nested handoff (never invented from all P2 tables)
    req_tables = _dedupe_preserve_order(
        _extract_string_list(p3_out.get("required_tables"), ("table_name", "name"))
        + _extract_string_list(data_foundation.get("required_tables"), ("table_name", "name"))
        + _extract_string_list(data_foundation.get("tables"), ("table_name", "name"))
        + _extract_string_list(data_foundation.get("source_tables"), ("table_name", "name"))
        + _extract_string_list(handoff.get("required_tables"), ("table_name", "name"))
    )

    # Columns: flat -> nested data_foundation -> nested handoff (never invented)
    req_cols = _dedupe_preserve_order(
        _extract_string_list(p3_out.get("required_columns"), ("column_name", "name"))
        + _extract_string_list(data_foundation.get("required_columns"), ("column_name", "name"))
        + _extract_string_list(data_foundation.get("columns"), ("column_name", "name"))
        + _extract_string_list(handoff.get("required_columns"), ("column_name", "name"))
    )

    # Joins: flat -> nested data_foundation
    req_joins = _dedupe_preserve_order(
        _extract_string_list(p3_out.get("required_joins"), ("sql_expression", "expression", "join_condition"))
        + _extract_string_list(data_foundation.get("required_joins"), ("sql_expression", "expression", "join_condition"))
        + _extract_string_list(data_foundation.get("joins"), ("sql_expression", "expression", "join_condition"))
        + _extract_string_list(data_foundation.get("join_conditions"), ("sql_expression", "expression", "join_condition"))
    )

    # Filters: flat + nested filters[] (only explicit SQL-like expressions; never prose-only sentences)
    nested_filters: list[str] = []
    for entry in filters_raw:
        if isinstance(entry, dict):
            expr = entry.get("sql_expression") or entry.get("expression")
            if isinstance(expr, str) and expr.strip():
                nested_filters.append(expr.strip())
            else:
                fdef = entry.get("filter_definition")
                if isinstance(fdef, str) and _looks_like_sql_expr(fdef.strip()):
                    nested_filters.append(fdef.strip())
        elif isinstance(entry, str) and entry.strip():
            nested_filters.append(entry.strip())
    req_filters = _dedupe_preserve_order(
        _extract_string_list(p3_out.get("required_filters")) + nested_filters
    )

    # Aggregations: flat + nested aggregations[] (explicit SQL-like expressions only)
    nested_aggs: list[str] = []
    for entry in aggs_raw:
        if isinstance(entry, dict):
            expr = (
                entry.get("sql_expression")
                or entry.get("expression")
                or entry.get("aggregation_expression")
            )
            if isinstance(expr, str) and expr.strip():
                nested_aggs.append(expr.strip())
        elif isinstance(entry, str) and entry.strip():
            nested_aggs.append(entry.strip())
    req_aggs = _dedupe_preserve_order(
        _extract_string_list(p3_out.get("required_aggregations")) + nested_aggs
    )

    # KPI formula (explicit only; never invented)
    kpi_formula = p3_out.get("expected_kpi_formula")
    if not kpi_formula:
        for k in kpis:
            if isinstance(k, dict):
                cand = k.get("expected_kpi_formula") or k.get("kpi_formula") or k.get("formula")
                if isinstance(cand, str) and cand.strip():
                    kpi_formula = cand.strip()
                    break

    # Traceability IDs (informational; never fabricated)
    kpi_ids = _dedupe_preserve_order(_extract_string_list(kpis, ("kpi_id", "kpi_name")))
    metric_ids = _dedupe_preserve_order(_extract_string_list(metrics, ("metric_id", "metric_name")))
    dim_names = _dedupe_preserve_order(_extract_string_list(dims_raw, ("dimension_name", "dimension_id")))
    grain_ids = _dedupe_preserve_order(_extract_string_list(grains_raw, ("grain_id",)))
    rule_ids = _dedupe_preserve_order(_extract_string_list(rules_raw, ("business_rule_id",)))
    declared_val_ids = _dedupe_preserve_order(_extract_string_list(val_raw, ("validation_id",)))

    # Business rule ref (flat or explicit nested business_rule_id)
    biz_rule_ref = p3_out.get("business_rule_ref")
    if not biz_rule_ref and rule_ids:
        biz_rule_ref = rule_ids[0]

    # MQ2 check ref: ONLY if explicitly present (never synthesized from validation_id!)
    mq2_ref = p3_out.get("mq2_check_ref")
    if not mq2_ref:
        for v in val_raw:
            if isinstance(v, dict):
                cand = v.get("mq2_check_ref")
                if isinstance(cand, str) and cand.strip():
                    mq2_ref = cand.strip()
                    break

    affected_output = str(
        p3_out.get("kpi_ref")
        or p3_out.get("metric_name")
        or (kpi_ids[0] if kpi_ids else None)
        or (metric_ids[0] if metric_ids else None)
        or "analytical_output"
    )

    return DynamicValidationSpec(
        business_question_ref=req_ref,
        affected_output=affected_output,
        required_tables=req_tables,
        required_columns=req_cols,
        required_filters=req_filters,
        required_joins=req_joins,
        required_aggregations=req_aggs,
        expected_kpi_formula=kpi_formula,
        expected_metric_key=p3_out.get("expected_metric_key"),
        expected_metric_value=p3_out.get("expected_metric_value"),
        metric_tolerance=float(p3_out.get("metric_tolerance", 1e-6)),
        business_rule_ref=biz_rule_ref,
        mq2_check_ref=mq2_ref,
        dimensions=dim_names,
        analytical_grains=grain_ids,
        kpi_ids=kpi_ids,
        metric_ids=metric_ids,
        business_rule_ids=rule_ids,
        declared_validation_ids=declared_val_ids,
    )


@dataclass
class PostP4ValidationResult:
    """Structured output passed from post-P4 validation into P5Engine.run()."""

    observations: list[ValidationObservation] = field(default_factory=list)
    findings: list[FindingRecord] = field(default_factory=list)
    counted_findings: Optional[list[FindingRecord]] = None
    dqf_count: Optional[int] = None
    rv_count: Optional[int] = None
    check_statuses: dict[str, CheckStatus] = field(default_factory=dict)
    correction_status: CorrectionStatus = "NONE_REQUIRED"
    revalidation_completed: bool = False
    limitations: list[str] = field(default_factory=list)
    spec: Optional[DynamicValidationSpec] = None


def _record_rv_or_potential(
    *,
    obs: list[ValidationObservation],
    findings: list[FindingRecord],
    limitations: list[str],
    obs_id: str,
    ref_prefix: str,
    check_label: str,
    expected: str,
    actual: str,
    spec: DynamicValidationSpec,
    source_file: str,
    source_version: str,
) -> bool:
    """Record CONFIRMED_RV if rule refs exist, else POTENTIAL (returns True if unresolved)."""
    if spec.business_rule_ref and spec.mq2_check_ref:
        ref = f"POST-P4-RV-{ref_prefix}"
        obs.append(
            ValidationObservation(
                observation_id=obs_id,
                check_id=str(spec.mq2_check_ref),
                enterprise_id="dynamic",
                dataset_id="runtime",
                status="OBSERVED",
                summary=f"{check_label}: expected {expected}; actual {actual}.",
                evidence_refs=[ref],
            )
        )
        findings.append(
            FindingRecord(
                issue_ref=ref,
                category="RV",
                source_file=source_file,
                source_version=source_version,
                affected_output=spec.affected_output,
                evidence_refs=[f"req:{spec.business_question_ref}", f"check:{check_label}"],
                duplicate_review_ref=f"dup-{ref}",
                classification_status="CONFIRMED_RV",
                business_rule_ref=str(spec.business_rule_ref),
                mq2_check_ref=str(spec.mq2_check_ref),
                notes=f"{check_label} failed. Expected: {expected}. Actual: {actual}.",
            )
        )
        return False

    limitations.append(
        f"{check_label} failed, but business_rule_ref/mq2_check_ref unavailable; kept POTENTIAL."
    )
    findings.append(
        FindingRecord(
            issue_ref=f"POST-P4-POT-{ref_prefix}",
            category="RV",
            source_file=source_file,
            source_version=source_version,
            affected_output=spec.affected_output,
            evidence_refs=[f"req:{spec.business_question_ref}", f"check:{check_label}"],
            duplicate_review_ref=f"dup-pot-{ref_prefix}",
            classification_status="POTENTIAL",
            notes=f"Unmapped rule reference for {check_label}; cannot confirm RV.",
        )
    )
    return True


def validate_post_p4_output(
    p1_result: StageResult,
    p2_result: StageResult,
    p3_result: StageResult,
    p4_result: StageResult,
    *,
    enterprise_id: str = "unspecified",
    dataset_id: str = "unspecified",
    source_file: str = "p3_p4_runtime_spec",
    source_version: str = "v1.0",
    correction_status: CorrectionStatus = "NONE_REQUIRED",
    revalidation_completed: bool = False,
) -> PostP4ValidationResult:
    """Dynamically validate completed P4 SQL and output against P1/P2/P3 requirements."""
    obs: list[ValidationObservation] = []
    findings: list[FindingRecord] = []
    limitations: list[str] = []

    spec = build_dynamic_validation_spec(p1_result, p2_result, p3_result)
    p3_out = p3_result.output if isinstance(p3_result.output, dict) else {}
    p4_out = p4_result.output if isinstance(p4_result.output, dict) else {}

    if p4_result.execution_status != "Completed" or not p4_out:
        limitations.append("P4 output unavailable or not Completed; post-P4 validation held unresolved.")
        return PostP4ValidationResult(
            observations=[
                ValidationObservation(
                    observation_id="obs-p4-unavailable",
                    check_id="P4-OUTPUT-AVAILABILITY",
                    enterprise_id=enterprise_id,
                    dataset_id=dataset_id,
                    status="UNAVAILABLE",
                    summary="P4 output missing or not Completed.",
                )
            ],
            check_statuses={"dqf_checks": "UNAVAILABLE", "rv_checks": "UNAVAILABLE"},
            correction_status=correction_status,
            revalidation_completed=revalidation_completed,
            limitations=limitations,
            spec=spec,
        )

    raw_sql = str(p4_out.get("sql") or p3_out.get("sql") or "")
    clean_sql = _strip_sql_comments(raw_sql)
    rows = p4_out.get("rows") if isinstance(p4_out.get("rows"), list) else []
    explicit_schema = p4_out.get("output_schema")

    checks_run = 0
    has_unresolved = False

    # 1. Required tables (MQ1-D2-004 -> DQF)
    for idx, tbl in enumerate(spec.required_tables, start=1):
        checks_run += 1
        pat = rf"\b(from|join)\s+[`\"\[]?[\w.\-]*\b{re.escape(str(tbl))}\b"
        if re.search(pat, clean_sql, re.IGNORECASE):
            obs.append(
                ValidationObservation(
                    observation_id=f"obs-tbl-{idx}",
                    check_id="MQ1-D2-004",
                    enterprise_id=enterprise_id,
                    dataset_id=dataset_id,
                    status="NO_ISSUE",
                    summary=f"Required table '{tbl}' referenced in active FROM/JOIN clause.",
                )
            )
        else:
            ref = f"POST-P4-DQF-TBL-{idx:03d}"
            obs.append(
                ValidationObservation(
                    observation_id=f"obs-tbl-{idx}",
                    check_id="MQ1-D2-004",
                    enterprise_id=enterprise_id,
                    dataset_id=dataset_id,
                    status="OBSERVED",
                    summary=f"Required table '{tbl}' missing from active FROM/JOIN clause.",
                    evidence_refs=[ref],
                )
            )
            findings.append(
                FindingRecord(
                    issue_ref=ref,
                    category="DQF",
                    source_file=source_file,
                    source_version=source_version,
                    affected_output=spec.affected_output,
                    evidence_refs=[f"req:{spec.business_question_ref}", f"p4_sql:missing_table:{tbl}"],
                    duplicate_review_ref=f"dup-{ref}",
                    classification_status="CONFIRMED_DQF",
                    criterion_ref="MQ1-D2-004",
                    notes=f"Required table '{tbl}' not found in active SQL.",
                )
            )

    # 2. Required output columns (handles empty rows properly!)
    if spec.required_columns:
        if rows and isinstance(rows[0], dict):
            actual_cols = {str(k).lower() for k in rows[0].keys()}
        elif isinstance(explicit_schema, (list, tuple)):
            actual_cols = {str(c).lower() for c in explicit_schema}
        else:
            actual_cols = None

        if actual_cols is None:
            has_unresolved = True
            limitations.append(
                "Output rows empty and output_schema not provided; required columns cannot be verified."
            )
            obs.append(
                ValidationObservation(
                    observation_id="obs-col-schema-unavailable",
                    check_id="MQ1-D2-004",
                    enterprise_id=enterprise_id,
                    dataset_id=dataset_id,
                    status="UNAVAILABLE",
                    summary="Empty result set without output_schema; column verification held.",
                )
            )
        else:
            for idx, col in enumerate(spec.required_columns, start=1):
                checks_run += 1
                if str(col).lower() in actual_cols:
                    obs.append(
                        ValidationObservation(
                            observation_id=f"obs-col-{idx}",
                            check_id="MQ1-D2-004",
                            enterprise_id=enterprise_id,
                            dataset_id=dataset_id,
                            status="NO_ISSUE",
                            summary=f"Required column '{col}' present in output schema.",
                        )
                    )
                else:
                    ref = f"POST-P4-DQF-COL-{idx:03d}"
                    findings.append(
                        FindingRecord(
                            issue_ref=ref,
                            category="DQF",
                            source_file=source_file,
                            source_version=source_version,
                            affected_output=spec.affected_output,
                            evidence_refs=[f"req:{spec.business_question_ref}", f"p4_output:missing_column:{col}"],
                            duplicate_review_ref=f"dup-{ref}",
                            classification_status="CONFIRMED_DQF",
                            criterion_ref="MQ1-D2-004",
                            notes=f"Required output column '{col}' missing.",
                        )
                    )

    # 3. Required filters (comment-stripped & unnegated)
    for idx, flt in enumerate(spec.required_filters, start=1):
        checks_run += 1
        if _expr_present_unnegated(clean_sql, str(flt)):
            obs.append(
                ValidationObservation(
                    observation_id=f"obs-flt-{idx}",
                    check_id=str(spec.mq2_check_ref or "UNMAPPED-FILTER"),
                    enterprise_id=enterprise_id,
                    dataset_id=dataset_id,
                    status="NO_ISSUE",
                    summary=f"Required filter '{flt}' active in SQL.",
                )
            )
        else:
            unresolved = _record_rv_or_potential(
                obs=obs,
                findings=findings,
                limitations=limitations,
                obs_id=f"obs-flt-{idx}",
                ref_prefix=f"FLT-{idx:03d}",
                check_label="required_filter",
                expected=str(flt),
                actual="missing or negated in active SQL",
                spec=spec,
                source_file=source_file,
                source_version=source_version,
            )
            has_unresolved = has_unresolved or unresolved

    # 4. Required joins
    for idx, jn in enumerate(spec.required_joins, start=1):
        checks_run += 1
        if _expr_present_unnegated(clean_sql, str(jn)):
            obs.append(
                ValidationObservation(
                    observation_id=f"obs-join-{idx}",
                    check_id=str(spec.mq2_check_ref or "UNMAPPED-JOIN"),
                    enterprise_id=enterprise_id,
                    dataset_id=dataset_id,
                    status="NO_ISSUE",
                    summary=f"Required join '{jn}' active in SQL.",
                )
            )
        else:
            unresolved = _record_rv_or_potential(
                obs=obs,
                findings=findings,
                limitations=limitations,
                obs_id=f"obs-join-{idx}",
                ref_prefix=f"JOIN-{idx:03d}",
                check_label="required_join",
                expected=str(jn),
                actual="missing in active SQL",
                spec=spec,
                source_file=source_file,
                source_version=source_version,
            )
            has_unresolved = has_unresolved or unresolved

    # 5. Required aggregations / grain
    for idx, agg in enumerate(spec.required_aggregations, start=1):
        checks_run += 1
        if _expr_present_unnegated(clean_sql, str(agg)):
            obs.append(
                ValidationObservation(
                    observation_id=f"obs-agg-{idx}",
                    check_id=str(spec.mq2_check_ref or "UNMAPPED-AGG"),
                    enterprise_id=enterprise_id,
                    dataset_id=dataset_id,
                    status="NO_ISSUE",
                    summary=f"Required aggregation '{agg}' active in SQL.",
                )
            )
        else:
            unresolved = _record_rv_or_potential(
                obs=obs,
                findings=findings,
                limitations=limitations,
                obs_id=f"obs-agg-{idx}",
                ref_prefix=f"AGG-{idx:03d}",
                check_label="required_aggregation",
                expected=str(agg),
                actual="missing in active SQL",
                spec=spec,
                source_file=source_file,
                source_version=source_version,
            )
            has_unresolved = has_unresolved or unresolved

    # 6. KPI formula presence
    if spec.expected_kpi_formula:
        checks_run += 1
        if _expr_present_unnegated(clean_sql, spec.expected_kpi_formula):
            obs.append(
                ValidationObservation(
                    observation_id="obs-kpi-formula",
                    check_id=str(spec.mq2_check_ref or "UNMAPPED-KPI"),
                    enterprise_id=enterprise_id,
                    dataset_id=dataset_id,
                    status="NO_ISSUE",
                    summary="Expected KPI formula present in active SQL.",
                )
            )
        else:
            unresolved = _record_rv_or_potential(
                obs=obs,
                findings=findings,
                limitations=limitations,
                obs_id="obs-kpi-formula",
                ref_prefix="KPI-001",
                check_label="kpi_formula",
                expected=spec.expected_kpi_formula,
                actual="formula mismatch in active SQL",
                spec=spec,
                source_file=source_file,
                source_version=source_version,
            )
            has_unresolved = has_unresolved or unresolved

    # 7. Result-level expected metric parity (when reference value supplied)
    if spec.expected_metric_key is not None and spec.expected_metric_value is not None:
        checks_run += 1
        actual_val: Optional[Any] = None
        if rows and isinstance(rows[0], dict):
            actual_val = rows[0].get(spec.expected_metric_key)
        try:
            ok = actual_val is not None and abs(float(actual_val) - float(spec.expected_metric_value)) <= spec.metric_tolerance
        except (TypeError, ValueError):
            ok = False
        if ok:
            obs.append(
                ValidationObservation(
                    observation_id="obs-metric-val",
                    check_id=str(spec.mq2_check_ref or "UNMAPPED-METRIC"),
                    enterprise_id=enterprise_id,
                    dataset_id=dataset_id,
                    status="NO_ISSUE",
                    summary=f"Metric '{spec.expected_metric_key}' matches expected reference.",
                )
            )
        else:
            unresolved = _record_rv_or_potential(
                obs=obs,
                findings=findings,
                limitations=limitations,
                obs_id="obs-metric-val",
                ref_prefix="VAL-001",
                check_label="metric_value_parity",
                expected=str(spec.expected_metric_value),
                actual=str(actual_val),
                spec=spec,
                source_file=source_file,
                source_version=source_version,
            )
            has_unresolved = has_unresolved or unresolved

    if checks_run == 0 or has_unresolved:
        limitations.append("Insufficient approved validation criteria or rule mappings for P5 confidence scoring.")
        return PostP4ValidationResult(
            observations=obs,
            findings=findings,
            counted_findings=None,
            dqf_count=None,
            rv_count=None,
            check_statuses={"dqf_checks": "UNAVAILABLE", "rv_checks": "UNAVAILABLE"},
            correction_status=correction_status,
            revalidation_completed=revalidation_completed,
            limitations=limitations,
            spec=spec,
        )

    # Deduplicate confirmed findings by (category, issue_ref) to prevent double-counting.
    seen_confirmed: set[tuple[str, str]] = set()
    confirmed: list[FindingRecord] = []
    for f in findings:
        if f.classification_status not in ("CONFIRMED_DQF", "CONFIRMED_RV"):
            continue
        key = (f.category, f.issue_ref)
        if key not in seen_confirmed:
            seen_confirmed.add(key)
            confirmed.append(f)
    dqf_cnt = sum(1 for f in confirmed if f.category == "DQF")
    rv_cnt = sum(1 for f in confirmed if f.category == "RV")
    return PostP4ValidationResult(
        observations=obs,
        findings=findings,
        counted_findings=confirmed,
        dqf_count=dqf_cnt,
        rv_count=rv_cnt,
        check_statuses={
            "dqf_checks": "PASSED" if dqf_cnt == 0 else "CONDITIONAL",
            "rv_checks": "PASSED" if rv_cnt == 0 else "FAILED",
        },
        correction_status=correction_status,
        revalidation_completed=revalidation_completed,
        limitations=limitations,
        spec=spec,
    )
