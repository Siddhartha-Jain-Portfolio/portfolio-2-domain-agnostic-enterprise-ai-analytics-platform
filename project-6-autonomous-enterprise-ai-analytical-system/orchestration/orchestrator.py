"""Initial central orchestrator for Project 6 MQ1 Day 3."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Any, Optional

from projects.adapters import STAGE_ORDER, run_stage_adapter
from projects.contracts import (
    AnalyticsRequest,
    AnalyticsResponse,
    ErrorRecord,
    ExecutionStatus,
    StageResult,
    ValidationStateRecord,
)
from projects.domain_context import load_domain_context

if TYPE_CHECKING:
    from context.context_manager import ContextManager
    from context.memory_models import FollowUpType
    from orchestration.workflow_manager import WorkflowManager


def run_enterprise_analytics(
    user_query: str,
    dataset_id: str,
    domain_folder: Optional[str | Path] = None,
    domain_name: Optional[str] = None,
    stage_payloads: Optional[dict[str, Any]] = None,
    *,
    session_id: Optional[str] = None,
    context_manager: Optional[ContextManager] = None,
    follow_up_type: Optional[FollowUpType] = None,
    affected_stage: Optional[str] = None,
    workflow_manager: Optional[WorkflowManager] = None,
    workflow_id: Optional[str] = None,
    engine_registry: Optional[dict[str, Any]] = None,
    allow_sql_execution: bool = False,
    post_p4_validator: Optional[Any] = None,
) -> AnalyticsResponse:
    """Coordinate initial P1-P5 source loading, structural validation, and optional MQ2 session context.

    When session_id/context_manager are omitted, behaviour matches MQ1 identically.
    Does not execute live Gemini generation, BigQuery SQL, or MQ3 autonomous tool-calling/recovery.
    """
    req = AnalyticsRequest(
        user_query=user_query if isinstance(user_query, str) else "",
        dataset_id=dataset_id if isinstance(dataset_id, str) else "",
        domain_folder=str(domain_folder) if domain_folder is not None else None,
        domain_name=domain_name,
        stage_payloads=dict(stage_payloads or {}),
    )
    errors: list[ErrorRecord] = []
    limitations: list[str] = [
        "MQ1 Day 3 orchestrator coordinates source loading and contract validation only; autonomous AI/SQL execution is deferred to MQ2-MQ3.",
    ]

    if not req.user_query.strip() or not req.dataset_id.strip():
        err = ErrorRecord(
            error_class="Input/structure",
            stage="request",
            message="Both user_query and dataset_id must be non-empty strings.",
            recoverable=True,
        )
        errors.append(err)
        stage_results = {
            stage: StageResult(stage=stage, execution_status="Not Started")
            for stage in STAGE_ORDER
        }
        return AnalyticsResponse(
            request=req,
            overall_status="Failed",
            stage_results=stage_results,
            limitations=limitations,
            errors=errors,
        )

    domain_loaded = False
    domain_doc_count = 0
    bundle = None
    use_context = context_manager is not None and session_id is not None
    eff_follow_up: FollowUpType = follow_up_type or "new_question"

    if use_context and context_manager.has_session(session_id):
        existing_session = context_manager.get_session(session_id)
        dataset_changed = req.dataset_id != existing_session.active_dataset_id
        folder_changed = (
            domain_folder is not None
            and existing_session.domain_bundle is not None
            and Path(domain_folder).resolve() != existing_session.domain_bundle.folder_path.resolve()
        )
        if dataset_changed or folder_changed:
            eff_follow_up = "dataset_change"
            if domain_folder is None:
                err = ErrorRecord(
                    error_class="Input/structure",
                    stage="domain_context",
                    message="Dataset change requires a domain_folder to reload DomainContextBundle.",
                    recoverable=True,
                )
                errors.append(err)
                stage_results = {
                    stage: StageResult(
                        stage=stage,
                        execution_status="Blocked",
                        limitations=["Blocked due to missing domain_folder on dataset/domain switch."],
                    )
                    for stage in STAGE_ORDER
                }
                resp = AnalyticsResponse(
                    request=req,
                    overall_status="Blocked",
                    stage_results=stage_results,
                    domain_context_loaded=False,
                    domain_document_count=0,
                    limitations=limitations,
                    errors=errors,
                )
                context_manager.record_turn(session_id, req, resp, follow_up_type=eff_follow_up)
                return resp
            try:
                switched = context_manager.switch_dataset_or_domain(
                    session_id,
                    req.dataset_id,
                    domain_folder,
                    domain_name=domain_name,
                )
                bundle = switched.domain_bundle
                domain_loaded = bundle is not None
                domain_doc_count = len(bundle.documents) if bundle is not None else 0
            except Exception as exc:  # noqa: BLE001
                err = ErrorRecord(
                    error_class="Input/structure",
                    stage="domain_context",
                    message=f"Failed to switch dataset/domain context: {exc}",
                    recoverable=True,
                )
                errors.append(err)
                stage_results = {
                    stage: StageResult(
                        stage=stage,
                        execution_status="Blocked",
                        limitations=["Blocked due to failed domain context reload; previous bundle not reused."],
                    )
                    for stage in STAGE_ORDER
                }
                resp = AnalyticsResponse(
                    request=req,
                    overall_status="Blocked",
                    stage_results=stage_results,
                    domain_context_loaded=False,
                    domain_document_count=0,
                    limitations=limitations,
                    errors=errors,
                )
                context_manager.record_turn(session_id, req, resp, follow_up_type=eff_follow_up)
                return resp
        else:
            context_manager.apply_follow_up(
                session_id,
                eff_follow_up,
                affected_stage=affected_stage,
            )
            if existing_session.domain_bundle is not None:
                bundle = existing_session.domain_bundle
                domain_loaded = True
                domain_doc_count = len(bundle.documents)

    if bundle is None and domain_folder is not None:
        try:
            bundle = load_domain_context(Path(domain_folder), domain_name=domain_name)
            domain_loaded = True
            domain_doc_count = len(bundle.documents)
        except Exception as exc:  # noqa: BLE001
            err = ErrorRecord(
                error_class="Input/structure",
                stage="domain_context",
                message=f"Failed to load domain context: {exc}",
                recoverable=True,
            )
            errors.append(err)
            stage_results = {
                stage: StageResult(
                    stage=stage,
                    execution_status="Blocked",
                    limitations=["Blocked due to invalid or missing domain_folder."],
                )
                for stage in STAGE_ORDER
            }
            resp = AnalyticsResponse(
                request=req,
                overall_status="Blocked",
                stage_results=stage_results,
                domain_context_loaded=False,
                domain_document_count=0,
                limitations=limitations,
                errors=errors,
            )
            if use_context and context_manager.has_session(session_id):
                context_manager.record_turn(session_id, req, resp, follow_up_type=eff_follow_up)
            return resp

    if use_context and not context_manager.has_session(session_id):
        context_manager.create_session(
            session_id=session_id,
            dataset_id=req.dataset_id,
            domain_name=domain_name if domain_name is not None else (bundle.domain_name if bundle else None),
            domain_bundle=bundle,
        )

    use_workflow = workflow_manager is not None and workflow_id is not None
    if use_workflow and not workflow_manager.has_workflow(workflow_id):
        workflow_manager.create_workflow(
            workflow_id=workflow_id,
            dataset_id=req.dataset_id,
            session_ref=session_id,
        )

    stage_results: dict[str, StageResult] = {}
    blocked_downstream = False
    eff_workflow_id = workflow_id or "default-wf"
    for stage in STAGE_ORDER:
        if blocked_downstream:
            stage_results[stage] = StageResult(
                stage=stage,
                execution_status="Blocked",
                limitations=["Blocked by upstream stage validation failure."],
            )
            if use_workflow:
                workflow_manager.transition_stage(
                    workflow_id,
                    stage,
                    "Blocked",
                    reason="Blocked by upstream stage validation failure.",
                )
            continue

        supplied_payload = req.stage_payloads.get(stage)
        if engine_registry is not None and supplied_payload is None and stage in engine_registry:
            engine = engine_registry[stage]
            if stage == "P1":
                result = engine.run(req.user_query, domain_bundle=bundle)
            elif stage == "P2":
                result = engine.run(stage_results["P1"], dataset_id=req.dataset_id)
            elif stage == "P3":
                import inspect as _inspect_p3

                if "domain_bundle" in _inspect_p3.signature(engine.run).parameters:
                    result = engine.run(stage_results["P1"], stage_results["P2"], domain_bundle=bundle)
                else:
                    result = engine.run(stage_results["P1"], stage_results["P2"])
            elif stage == "P4":
                import inspect as _inspect

                p4_kwargs: dict[str, Any] = {
                    "workflow_id": eff_workflow_id,
                    "run_id": f"{eff_workflow_id}-r1",
                    "allow_execution": allow_sql_execution,
                }
                sig_params = _inspect.signature(engine.run).parameters
                if "p2_result" in sig_params and "P2" in stage_results:
                    p4_kwargs["p2_result"] = stage_results["P2"]
                if "domain_bundle" in sig_params:
                    p4_kwargs["domain_bundle"] = bundle
                result = engine.run(stage_results["P3"], **p4_kwargs)
            elif stage == "P5":
                if post_p4_validator is not None:
                    val_res = post_p4_validator(
                        stage_results["P1"],
                        stage_results["P2"],
                        stage_results["P3"],
                        stage_results["P4"],
                    )
                    result = engine.run(
                        stage_results["P4"],
                        dqf_count=val_res.dqf_count,
                        rv_count=val_res.rv_count,
                        counted_findings=val_res.counted_findings,
                        check_statuses=val_res.check_statuses,
                        correction_status=val_res.correction_status,
                        revalidation_completed=val_res.revalidation_completed,
                    )
                else:
                    result = engine.run(stage_results["P4"])
            else:
                result = run_stage_adapter(stage, payload=None)
        else:
            result = run_stage_adapter(stage, payload=supplied_payload)

        stage_results[stage] = result
        if use_workflow:
            workflow_manager.transition_stage(
                workflow_id,
                stage,
                result.execution_status,
                reason=f"Stage completed with status '{result.execution_status}'.",
            )
            if result.error is not None:
                workflow_manager.record_error(workflow_id, result.error)
        if result.error is not None:
            errors.append(result.error)
        if result.execution_status in ("Failed", "Blocked"):
            blocked_downstream = True

    p5_res = stage_results.get("P5")
    if p5_res and isinstance(p5_res.output, ValidationStateRecord):
        validation_state = p5_res.output
    else:
        validation_state = ValidationStateRecord(
            check_statuses={"integration_foundation": "NOT_RUN"},
            correction_status="NONE_REQUIRED",
            release_state="HELD_UNRESOLVED",
            dqf_count=None,
            rv_count=None,
            limitations=[
                "Nova Retail DQF/RV counts unavailable; confidence score not established (None)."
            ],
        )

    statuses = [r.execution_status for r in stage_results.values()]
    overall_status: ExecutionStatus
    if any(s == "Failed" for s in statuses):
        overall_status = "Failed"
    elif any(s == "Blocked" for s in statuses):
        overall_status = "Blocked"
    elif all(s == "Completed" for s in statuses):
        overall_status = "Completed"
    elif all(s == "Skipped" for s in statuses):
        overall_status = "Skipped"
    else:
        overall_status = "Held"

    resp = AnalyticsResponse(
        request=req,
        overall_status=overall_status,
        stage_results=stage_results,
        domain_context_loaded=domain_loaded,
        domain_document_count=domain_doc_count,
        validation_state=validation_state,
        limitations=limitations,
        errors=errors,
    )
    if use_workflow:
        workflow_manager.finalize_workflow(
            workflow_id,
            overall_status,
            reason=f"Orchestrator completed run with overall_status='{overall_status}'.",
        )
    if use_context and context_manager.has_session(session_id):
        context_manager.record_turn(session_id, req, resp, follow_up_type=eff_follow_up)
    return resp
