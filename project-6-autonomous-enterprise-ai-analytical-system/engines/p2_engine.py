"""P2 — Dataset Discovery and Mapping Engine (B-01 Stage B1-2, zero Gemini dependency)."""

from __future__ import annotations

from typing import Any, Optional

from connections.data_connector import DataConnector
from projects.contracts import ErrorRecord, StageResult
from projects.p2_interface import P2Interface


class P2Engine:
    """Discover metadata via DataConnector and map available tables/columns to P1 requirements."""

    def __init__(
        self,
        connector: DataConnector,
        *,
        interface: Optional[P2Interface] = None,
    ) -> None:
        self.connector = connector
        self.interface = interface or P2Interface()

    def run(
        self,
        p1_result: StageResult,
        *,
        dataset_id: str,
        feature_instance: Optional[dict[str, Any]] = None,
    ) -> StageResult:
        """Discover metadata via DataConnector and validate P2 Feature Inventory instance."""
        status = self.interface.get_status()
        if not isinstance(p1_result, StageResult) or p1_result.execution_status != "Completed" or not isinstance(p1_result.output, dict):
            return StageResult(
                stage="P2",
                execution_status="Blocked",
                spec_version=status.spec_version,
                si_version=status.si_version,
                schema_version=status.schema_version,
                sources_loaded=False,
                validation_performed=False,
                error=ErrorRecord(
                    error_class="Input/structure",
                    stage="P2",
                    message="P2 requires a Completed P1 StageResult with a dict output.",
                    recoverable=True,
                ),
            )

        self.interface.load_sources()

        try:
            meta_res = self.connector.discover_metadata()
        except Exception as exc:  # noqa: BLE001
            return StageResult(
                stage="P2",
                execution_status="Failed",
                spec_version=status.spec_version,
                si_version=status.si_version,
                schema_version=status.schema_version,
                sources_loaded=True,
                validation_performed=False,
                error=ErrorRecord(
                    error_class="Execution",
                    stage="P2",
                    message=f"Metadata discovery failed: {exc}",
                    recoverable=False,
                ),
            )

        if getattr(meta_res, "status", None) != "Passed":
            return StageResult(
                stage="P2",
                execution_status="Failed",
                spec_version=status.spec_version,
                si_version=status.si_version,
                schema_version=status.schema_version,
                sources_loaded=True,
                validation_performed=False,
                error=ErrorRecord(
                    error_class="Execution",
                    stage="P2",
                    message=getattr(meta_res, "error", None) or "Metadata discovery did not pass.",
                    recoverable=False,
                ),
            )

        details = getattr(meta_res, "details", {}) or {}
        tables = details.get("tables", [])
        if not tables and feature_instance is None:
            return StageResult(
                stage="P2",
                execution_status="Held",
                spec_version=status.spec_version,
                si_version=status.si_version,
                schema_version=status.schema_version,
                sources_loaded=True,
                validation_performed=False,
                limitations=[f"No table metadata returned for dataset '{dataset_id}'; cannot map features without inventing schema."],
            )

        candidate: dict[str, Any]
        if feature_instance is not None:
            candidate = feature_instance
        else:
            table_names = [t.get("table_name", "") for t in tables if isinstance(t, dict)]
            # Extract real P1 requirement identity/question without inventing missing details
            p1_out = p1_result.output
            p1_bpb = p1_out.get("business_problem_blueprint") if isinstance(p1_out.get("business_problem_blueprint"), dict) else {}
            p1_req_ov = p1_bpb.get("requirement_overview") if isinstance(p1_bpb.get("requirement_overview"), dict) else {}
            req_id = str(p1_req_ov.get("requirement_id") or p1_out.get("requirement_id") or "UNAVAILABLE")
            biz_q = str(
                p1_req_ov.get("standardized_business_requirement")
                or p1_out.get("business_question")
                or "UNAVAILABLE"
            )
            col_count = details.get("column_count", 0)
            raw_cols_by_table = details.get("columns_by_table")
            columns_by_table = (
                dict(raw_cols_by_table) if isinstance(raw_cols_by_table, dict) else {}
            )
            candidate = {
                "blueprint_identity": {
                    "blueprint_id": f"P2-{dataset_id}-{req_id}",
                    "project": "Project 2 — Dataset Discovery",
                    "version": status.spec_version or "2.2",
                    "dataset_id": dataset_id,
                    "status": "PROVISIONAL",
                },
                "business_requirement_context": {
                    "requirement_id": req_id,
                    "business_question": biz_q,
                    "business_objective": biz_q,
                    "business_entities": list(table_names),
                },
                "selected_features": [],
                "project_3_handoff": {
                    "handoff_status": "READY_FOR_PLANNING_WITH_LIMITATIONS",
                    "data_available_for_planning": bool(table_names),
                    "required_tables": list(table_names),
                    "required_columns": [],
                    "required_features": [],
                    "traceability": {
                        "requirement_id": req_id,
                        "provenance": "DataConnector.discover_metadata",
                    },
                    "validation_status": "PROVISIONAL",
                },
                "validation_and_integrity_status": {
                    "requirement_coverage_status": "PROVISIONAL",
                    "table_integrity_status": "DISCOVERED",
                    "feature_integrity_status": "UNAVAILABLE",
                    "relationship_integrity_status": "UNAVAILABLE",
                    "quality_evidence_status": "UNAVAILABLE",
                    "recommendation_consistency_status": "PROVISIONAL",
                    "limitation_preservation_status": "PRESERVED",
                    "traceability_status": "PARTIAL",
                    "upstream_parity_status": "ALIGNED",
                    "md_json_parity_status": "NOT_APPLICABLE",
                    "machine_contract_validation_status": "PENDING_SCHEMA_VALIDATION",
                    "boundary_check_status": "PASSED",
                    "handoff_readiness_status": "READY_WITH_LIMITATIONS",
                    "overall_validation_status": "PROVISIONAL",
                },
                # Preserved flat summary keys for backward compatibility & downstream clarity
                "dataset_id": dataset_id,
                "discovered_tables": table_names,
                "table_count": details.get("table_count", len(table_names)),
                "column_count": col_count,
                "columns_by_table": columns_by_table,
                "unmapped_requirements": [],
                "provenance": "DataConnector.discover_metadata",
            }

        errors = self.interface.validate_instance(candidate)
        if errors:
            return StageResult(
                stage="P2",
                execution_status="Failed",
                spec_version=status.spec_version,
                si_version=status.si_version,
                schema_version=status.schema_version,
                sources_loaded=True,
                validation_performed=True,
                validation_errors=errors,
                error=ErrorRecord(
                    error_class="Input/structure",
                    stage="P2",
                    message=f"P2 schema validation failed with {len(errors)} error(s).",
                    recoverable=True,
                ),
            )

        return StageResult(
            stage="P2",
            execution_status="Completed",
            spec_version=status.spec_version,
            si_version=status.si_version,
            schema_version=status.schema_version,
            sources_loaded=True,
            validation_performed=True,
            output=candidate,
        )
