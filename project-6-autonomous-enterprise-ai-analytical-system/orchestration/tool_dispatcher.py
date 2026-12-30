"""Python-controlled allowlisted ToolDispatcher enforcing the 9-step MQ3 Day 2 controls."""

from __future__ import annotations

from collections import OrderedDict
from typing import Any, Callable, Optional

from context.context_manager import ContextManager
from context.memory_models import FollowUpType
from orchestration.workflow_models import (
    ToolCallRequest,
    ToolCallResponse,
    VALID_PROGRESSION_ACTIONS,
    WorkflowPolicyConfig,
)
from projects.adapters import STAGE_ORDER, run_stage_adapter
from projects.contracts import ConnectionCheckResult, ErrorRecord, StageResult

VALID_FOLLOW_UP_TYPES: tuple[str, ...] = (
    "clarification",
    "changed_requirement",
    "new_question",
    "dataset_change",
)

# Declarative specifications for the 10 approved MQ3 Day 2 tools across all 5 groups.
APPROVED_TOOL_SPECS: dict[str, dict[str, Any]] = {
    "check_dataset_access": {
        "group": "Metadata",
        "description": "Verify authorised access to an approved BigQuery project and dataset.",
        "required": ("project_id", "dataset_id"),
        "optional": (),
    },
    "discover_dataset_tables": {
        "group": "Metadata",
        "description": "Discover table and column metadata via INFORMATION_SCHEMA.",
        "required": ("dataset_id",),
        "optional": ("project_id",),
    },
    "validate_sql_policy": {
        "group": "SQL",
        "description": "Validate that SQL is read-only (SELECT/WITH only, no DDL/DML).",
        "required": ("sql",),
        "optional": (),
    },
    "dry_run_sql": {
        "group": "SQL",
        "description": "Estimate query bytes processed via BigQuery dry-run without executing rows.",
        "required": ("sql", "dataset_id"),
        "optional": ("project_id",),
    },
    "execute_readonly_sql": {
        "group": "Execution",
        "description": "Submit an explicitly Python-authorised read-only SQL query (disabled by default).",
        "required": ("sql", "dataset_id"),
        "optional": ("max_rows",),
    },
    "get_reusable_stage_output": {
        "group": "Context",
        "description": "Retrieve a reusable Completed StageResult from ContextManager.",
        "required": ("session_id", "stage", "dataset_id", "expected_versions"),
        "optional": ("domain_name",),
    },
    "apply_follow_up": {
        "group": "Context",
        "description": "Apply the four-type follow-up and invalidation matrix via ContextManager.",
        "required": ("session_id", "follow_up_type"),
        "optional": ("affected_stage", "reason"),
    },
    "switch_dataset_or_domain": {
        "group": "Context",
        "description": "Perform prepare-before-mutate dataset/domain switch via ContextManager.",
        "required": ("session_id", "dataset_id", "domain_folder"),
        "optional": ("domain_name",),
    },
    "run_stage_validation": {
        "group": "Workflow",
        "description": "Load sources and run contract/schema validation for a P1-P5 stage.",
        "required": ("stage",),
        "optional": ("payload",),
    },
    "record_workflow_decision": {
        "group": "Workflow",
        "description": "Record a progression/recovery decision in WorkflowState.recovery_history.",
        "required": ("workflow_id", "stage", "action", "reason"),
        "optional": ("attempt",),
    },
}


def get_gemini_function_declarations() -> list[dict[str, Any]]:
    """Return declarative tool schemas suitable for Gemini FunctionDeclaration mapping."""
    return [
        {
            "name": name,
            "description": spec["description"],
            "group": spec["group"],
            "required": list(spec["required"]),
            "optional": list(spec["optional"]),
        }
        for name, spec in APPROVED_TOOL_SPECS.items()
    ]


class ToolDispatcher:
    """Enforces allowlist, schema, scope, SQL separation, and trusted Python-side authorisation."""

    def __init__(
        self,
        *,
        policy: Optional[WorkflowPolicyConfig] = None,
        bigquery_client: Optional[Any] = None,
        context_manager: Optional[ContextManager] = None,
        decision_recorder: Optional[Callable[[str, str, str, str, Optional[int]], dict[str, Any]]] = None,
        dry_run_cache_max_size: int = 32,
    ) -> None:
        self.policy = policy or WorkflowPolicyConfig()
        self.bigquery_client = bigquery_client
        self.context_manager = context_manager
        self.decision_recorder = decision_recorder
        self._dry_run_cache_max_size = max(1, int(dry_run_cache_max_size))
        self._dry_run_cache: OrderedDict[tuple[str, str, str], bool] = OrderedDict()

    def _cache_key(self, project_id: str, dataset_id: str, sql: str) -> tuple[str, str, str]:
        normalized_sql = " ".join(sql.strip().split())
        return (project_id, dataset_id, normalized_sql)

    def _record_dry_run(self, project_id: str, dataset_id: str, sql: str) -> None:
        key = self._cache_key(project_id, dataset_id, sql)
        self._dry_run_cache[key] = True
        self._dry_run_cache.move_to_end(key)
        while len(self._dry_run_cache) > self._dry_run_cache_max_size:
            self._dry_run_cache.popitem(last=False)

    def _has_dry_run(self, project_id: str, dataset_id: str, sql: str) -> bool:
        key = self._cache_key(project_id, dataset_id, sql)
        if key in self._dry_run_cache:
            self._dry_run_cache.move_to_end(key)
            return True
        return False

    def dispatch(
        self,
        request: ToolCallRequest,
        *,
        active_dataset_id: Optional[str] = None,
        python_sql_authorised: bool = False,
    ) -> ToolCallResponse:
        """Execute the 9-step Python-controlled validation and dispatch sequence.

        Note: `python_sql_authorised` is a trusted Python-side keyword parameter and can NEVER
        be supplied or overridden via Gemini `request.args`.
        """
        tool_name = request.tool_name
        args = request.args if isinstance(request.args, dict) else {}

        # Step 2: Allowlist check.
        if tool_name not in APPROVED_TOOL_SPECS:
            return self._blocked(
                tool_name,
                request.stage,
                f"Tool '{tool_name}' is not on the approved allowlist.",
                error_class="Input/structure",
            )

        spec = APPROVED_TOOL_SPECS[tool_name]

        # Step 3: Structure check (required keys & unexpected keys).
        missing = [k for k in spec["required"] if k not in args]
        if missing:
            return self._blocked(
                tool_name,
                request.stage,
                f"Missing required argument(s): {', '.join(missing)}.",
                error_class="Input/structure",
            )
        allowed_keys = set(spec["required"]) | set(spec["optional"])
        unexpected = sorted(k for k in args.keys() if k not in allowed_keys)
        if unexpected:
            return self._blocked(
                tool_name,
                request.stage,
                f"Unexpected argument(s) rejected: {', '.join(unexpected)}.",
                error_class="Input/structure",
            )

        # Step 4: Scope & value validation.
        if "project_id" in args:
            pid = args["project_id"]
            if not isinstance(pid, str) or pid not in self.policy.approved_project_ids:
                return self._blocked(
                    tool_name,
                    request.stage,
                    f"Project '{pid}' is outside the approved project allowlist.",
                    error_class="Input/structure",
                )
        if "dataset_id" in args:
            did = args["dataset_id"]
            if not isinstance(did, str) or not did.strip():
                return self._blocked(
                    tool_name,
                    request.stage,
                    "dataset_id must be a non-empty string.",
                    error_class="Input/structure",
                )
            if did not in self.policy.approved_dataset_ids:
                return self._blocked(
                    tool_name,
                    request.stage,
                    f"Dataset '{did}' is outside the approved dataset allowlist.",
                    error_class="Input/structure",
                )
            if active_dataset_id is not None and did != active_dataset_id:
                if tool_name != "switch_dataset_or_domain":
                    return self._blocked(
                        tool_name,
                        request.stage,
                        f"Dataset '{did}' does not match active dataset '{active_dataset_id}'.",
                        error_class="Input/structure",
                    )

        # Steps 5-8: Permission check, dispatch, capture structured result/error.
        try:
            return self._dispatch_approved(
                request,
                python_sql_authorised=python_sql_authorised,
            )
        except Exception as exc:  # noqa: BLE001
            err_class = "Temporary" if isinstance(exc, TimeoutError) else "Execution"
            return ToolCallResponse(
                tool_name=tool_name,
                status="Failed",
                error=ErrorRecord(
                    error_class=err_class,
                    stage=request.stage,
                    message=f"Tool '{tool_name}' failed: {exc}",
                    recoverable=(err_class == "Temporary"),
                ),
                provenance={"group": spec["group"], "source": request.source},
            )

    def _dispatch_approved(
        self,
        request: ToolCallRequest,
        *,
        python_sql_authorised: bool,
    ) -> ToolCallResponse:
        name = request.tool_name
        args = request.args
        group = APPROVED_TOOL_SPECS[name]["group"]
        prov = {"group": group, "source": request.source}

        if name == "check_dataset_access":
            if self.bigquery_client is None:
                return self._blocked(name, request.stage, "BigQuery client is not attached (offline mode).")
            res: ConnectionCheckResult = self.bigquery_client.check_connection()
            return self._from_connection_result(name, request.stage, res, prov)

        if name == "discover_dataset_tables":
            if self.bigquery_client is None:
                return self._blocked(name, request.stage, "BigQuery client is not attached (offline mode).")
            res = self.bigquery_client.discover_metadata()
            return self._from_connection_result(name, request.stage, res, prov)

        if name == "validate_sql_policy":
            sql = args["sql"]
            if not isinstance(sql, str):
                return self._blocked(name, request.stage, "sql must be a string.")
            validator = self.bigquery_client.validate_sql_policy if self.bigquery_client else _fallback_sql_policy
            ok, reason = validator(sql)
            return ToolCallResponse(
                tool_name=name,
                status="Passed" if ok else "Blocked",
                result={"valid": ok, "reason": reason, "policy": "read_only"},
                error=None
                if ok
                else ErrorRecord("Input/structure", request.stage, reason or "SQL policy failed.", recoverable=True),
                provenance={**prov, "execution_performed": False},
            )

        if name == "dry_run_sql":
            sql = args["sql"]
            if not isinstance(sql, str):
                return self._blocked(name, request.stage, "sql must be a string.")
            validator = self.bigquery_client.validate_sql_policy if self.bigquery_client else _fallback_sql_policy
            ok, reason = validator(sql)
            if not ok:
                return self._blocked(name, request.stage, reason or "SQL policy check failed.")
            if self.bigquery_client is None:
                return self._blocked(name, request.stage, "BigQuery client is not attached (offline mode).")
            res = self.bigquery_client.dry_run_sql(sql)
            if res.status == "Passed":
                eff_project = args.get("project_id") or getattr(self.bigquery_client, "project_id", "") or self.policy.approved_project_ids[0]
                self._record_dry_run(str(eff_project), str(args["dataset_id"]), sql)
            return self._from_connection_result(
                name,
                request.stage,
                res,
                {**prov, "execution_performed": False, "note": "dry-run does not prove execution"},
            )

        if name == "execute_readonly_sql":
            sql = args["sql"]
            if not isinstance(sql, str):
                return self._blocked(name, request.stage, "sql must be a string.")
            max_rows = args.get("max_rows", self.policy.max_rows)
            if not isinstance(max_rows, int) or isinstance(max_rows, bool) or not (1 <= max_rows <= self.policy.max_rows):
                return self._blocked(
                    name,
                    request.stage,
                    f"max_rows must be an integer between 1 and {self.policy.max_rows}.",
                )
            # Trusted Python-side authorisation gates ONLY.
            if not self.policy.allow_live_sql:
                return self._blocked(
                    name,
                    request.stage,
                    "Live SQL execution is disabled by WorkflowPolicyConfig.allow_live_sql=False.",
                )
            if not python_sql_authorised:
                return self._blocked(
                    name,
                    request.stage,
                    "Actual SQL execution requires explicit trusted Python-side authorisation.",
                )
            if self.bigquery_client is None:
                return self._blocked(name, request.stage, "BigQuery client is not attached (offline mode).")
            ok, reason = self.bigquery_client.validate_sql_policy(sql)
            if not ok:
                return self._blocked(name, request.stage, reason or "SQL policy check failed.")
            eff_project = args.get("project_id") or getattr(self.bigquery_client, "project_id", "") or self.policy.approved_project_ids[0]
            if not self._has_dry_run(str(eff_project), str(args["dataset_id"]), sql):
                return self._blocked(
                    name,
                    request.stage,
                    "Actual SQL execution requires a prior passing dry_run_sql for the exact project, dataset, and query.",
                )
            res = self.bigquery_client.execute_readonly_sql(sql, max_rows=max_rows)
            return self._from_connection_result(name, request.stage, res, {**prov, "execution_performed": True})

        if name == "get_reusable_stage_output":
            if self.context_manager is None:
                return self._blocked(name, request.stage, "ContextManager is not attached.")
            stage = args["stage"]
            if stage not in STAGE_ORDER:
                return self._blocked(name, request.stage, f"Invalid stage '{stage}'.")
            if not isinstance(args["expected_versions"], dict):
                return self._blocked(name, request.stage, "expected_versions must be a dict.")
            out = self.context_manager.get_reusable_stage_output(
                session_id=args["session_id"],
                stage=stage,
                dataset_id=args["dataset_id"],
                domain_name=args.get("domain_name"),
                expected_versions=args["expected_versions"],
            )
            return ToolCallResponse(tool_name=name, status="Passed", result=out, provenance=prov)

        if name == "apply_follow_up":
            if self.context_manager is None:
                return self._blocked(name, request.stage, "ContextManager is not attached.")
            ftype = args["follow_up_type"]
            if ftype not in VALID_FOLLOW_UP_TYPES:
                return self._blocked(name, request.stage, f"Unsupported follow_up_type '{ftype}'.")
            invalidated = self.context_manager.apply_follow_up(
                session_id=args["session_id"],
                follow_up_type=ftype,  # type: ignore[arg-type]
                affected_stage=args.get("affected_stage"),
                reason=args.get("reason"),
            )
            return ToolCallResponse(tool_name=name, status="Passed", result=invalidated, provenance=prov)

        if name == "switch_dataset_or_domain":
            if self.context_manager is None:
                return self._blocked(name, request.stage, "ContextManager is not attached.")
            updated = self.context_manager.switch_dataset_or_domain(
                session_id=args["session_id"],
                dataset_id=args["dataset_id"],
                domain_folder=args["domain_folder"],
                domain_name=args.get("domain_name"),
            )
            return ToolCallResponse(tool_name=name, status="Passed", result=updated, provenance=prov)

        if name == "run_stage_validation":
            stage = args["stage"]
            if stage not in STAGE_ORDER:
                return self._blocked(name, request.stage, f"Invalid stage '{stage}'.")
            sr: StageResult = run_stage_adapter(stage, payload=args.get("payload"))
            status = "Failed" if sr.execution_status == "Failed" else "Passed"
            return ToolCallResponse(
                tool_name=name,
                status=status,
                result=sr,
                error=sr.error,
                provenance={**prov, "upstream_engine_executed": False},
            )

        if name == "record_workflow_decision":
            action = args["action"]
            if action not in VALID_PROGRESSION_ACTIONS:
                return self._blocked(name, request.stage, f"Unsupported progression action '{action}'.")
            if self.decision_recorder is None:
                return self._blocked(name, request.stage, "Workflow decision recorder is not attached.")
            entry = self.decision_recorder(
                args["workflow_id"],
                args["stage"],
                action,
                args["reason"],
                args.get("attempt"),
            )
            return ToolCallResponse(tool_name=name, status="Passed", result=entry, provenance=prov)

        return self._blocked(name, request.stage, f"No handler registered for '{name}'.")

    @staticmethod
    def _blocked(
        tool_name: str,
        stage: str,
        message: str,
        *,
        error_class: str = "Input/structure",
    ) -> ToolCallResponse:
        return ToolCallResponse(
            tool_name=tool_name,
            status="Blocked",
            error=ErrorRecord(
                error_class=error_class,  # type: ignore[arg-type]
                stage=stage,
                message=message,
                recoverable=False,
            ),
        )

    @staticmethod
    def _from_connection_result(
        tool_name: str,
        stage: str,
        res: ConnectionCheckResult,
        provenance: dict[str, Any],
    ) -> ToolCallResponse:
        if res.status == "Passed":
            return ToolCallResponse(
                tool_name=tool_name,
                status="Passed",
                result=res,
                provenance={**provenance, "cost_boundary_note": res.cost_boundary_note},
            )
        mapped_status = "Blocked" if res.status == "Blocked" else "Failed"
        err_class = "Input/structure" if mapped_status == "Blocked" else "Execution"
        return ToolCallResponse(
            tool_name=tool_name,
            status=mapped_status,
            result=res,
            error=ErrorRecord(
                error_class=err_class,  # type: ignore[arg-type]
                stage=stage,
                message=res.error or f"{tool_name} returned status {res.status}.",
                recoverable=False,
            ),
            provenance=provenance,
        )


def _fallback_sql_policy(sql: str) -> tuple[bool, Optional[str]]:
    from connections.bigquery_client import BigQueryClient

    return BigQueryClient.validate_sql_policy(sql)
