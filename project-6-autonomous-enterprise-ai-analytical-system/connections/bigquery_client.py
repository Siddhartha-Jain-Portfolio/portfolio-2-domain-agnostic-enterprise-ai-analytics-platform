"""BigQuery Sandbox Python connection module (google-cloud-bigquery)."""

from __future__ import annotations

import hashlib
import math
import os
import re
import threading
import time
from pathlib import Path
from typing import Any, Optional

from dotenv import load_dotenv
from google.cloud import bigquery

from connections.usage_logger import UsageEvent, UsageLogger
from projects.contracts import ConnectionCheckResult

DEFAULT_ENV_PATH = Path(__file__).resolve().parents[1] / ".env"
DEFAULT_MAX_BYTES_BILLED = 100 * 1024 * 1024  # 100 MB (configurable via MAX_BYTES_BILLED)
MIN_BILLING_UNIT_BYTES = 1024 * 1024  # 1 MiB rounding increment
MIN_BILLING_PER_TABLE_BYTES = 10 * 1024 * 1024  # 10 MiB minimum per query / per referenced table
DEFAULT_METADATA_CACHE_TTL_SECONDS = 3600  # 1 hour

_METADATA_CACHE_LOCK = threading.Lock()
_METADATA_CACHE: dict[tuple[str, str], tuple[float, ConnectionCheckResult]] = {}

_SQL_CTE_RE = re.compile(r"\b(?:WITH|,)\s+([A-Za-z_][A-Za-z0-9_]*)\s+AS\s*\(", re.IGNORECASE)
_SQL_TABLE_REF_RE = re.compile(
    r"\b(?:FROM|JOIN)\s+`?([A-Za-z0-9_.\-]+)`?",
    re.IGNORECASE,
)


def clear_metadata_cache(project_id: Optional[str] = None, dataset_id: Optional[str] = None) -> None:
    """Clear cached metadata entries globally or for a specific (project_id, dataset_id)."""
    with _METADATA_CACHE_LOCK:
        if project_id is None and dataset_id is None:
            _METADATA_CACHE.clear()
        else:
            to_drop = [
                k for k in _METADATA_CACHE
                if (project_id is None or k[0] == project_id) and (dataset_id is None or k[1] == dataset_id)
            ]
            for k in to_drop:
                _METADATA_CACHE.pop(k, None)


def count_referenced_tables(sql: str) -> list[str]:
    """Extract distinct referenced base tables from read-only SQL (excluding CTEs & UNNEST)."""
    cleaned = re.sub(r"/\*.*?\*/", " ", sql or "", flags=re.DOTALL)
    cleaned = re.sub(r"--[^\n]*", " ", cleaned)
    cleaned = re.sub(r"'[^']*'", "''", cleaned)
    ctes = {m.group(1).lower() for m in _SQL_CTE_RE.finditer(cleaned)}
    tables: set[str] = set()
    for m in _SQL_TABLE_REF_RE.finditer(cleaned):
        raw = m.group(1).strip().strip("`")
        low = raw.lower()
        if not raw or low in ctes or low == "unnest" or low.startswith("("):
            continue
        tables.add(low)
    return sorted(tables)


def estimate_minimum_billed_bytes(
    bytes_processed_estimate: Optional[int],
    sql: str,
) -> dict[str, Any]:
    """Compute a conservative *minimum billed-floor estimate* for BigQuery on-demand billing.

    IMPORTANT: This is a lower-bound floor estimate ONLY — NOT a complete prediction of
    final confirmed ``job.total_bytes_billed``. Under BigQuery's billing rules (10 MiB
    minimum per query and per referenced table, rounded up to 1 MiB), mixed queries
    combining one large table with multiple small tables may actually bill *higher* than
    ``max(10 MiB * table_count, ceil_to_1MiB(processed_bytes_estimate))``.
    Always rely on confirmed ``job.total_bytes_billed`` after execution for authoritative usage.
    """
    ref_tables = count_referenced_tables(sql)
    table_count = len(ref_tables)
    effective_tables = max(1, table_count)
    floor_bytes = effective_tables * MIN_BILLING_PER_TABLE_BYTES
    proc_rounded = 0
    if bytes_processed_estimate is not None and bytes_processed_estimate > 0:
        proc_rounded = math.ceil(bytes_processed_estimate / MIN_BILLING_UNIT_BYTES) * MIN_BILLING_UNIT_BYTES
    minimum_billed_floor = max(floor_bytes, proc_rounded)
    return {
        "referenced_tables": ref_tables,
        "referenced_tables_count": table_count,
        "minimum_floor_bytes": floor_bytes,
        "minimum_billed_floor_bytes": minimum_billed_floor,
        "estimated_billed_bytes": minimum_billed_floor,
        "is_authoritative_billing": False,
        "estimate_basis": (
            "minimum_billed_floor_only: max(10 MiB per referenced table, ceil_to_1MiB(bytes_processed_estimate)); "
            "NOT a complete prediction of final confirmed BigQuery billed bytes"
        ),
    }
FORBIDDEN_SQL_PATTERN = re.compile(
    r"\b(INSERT|UPDATE|DELETE|DROP|ALTER|CREATE|TRUNCATE|MERGE|GRANT|REVOKE|CALL|EXECUTE)\b",
    re.IGNORECASE,
)


def _resolve_max_bytes_billed(override: Optional[int] = None) -> int:
    if override is not None:
        if override < 1:
            raise ValueError("max_bytes_billed must be >= 1.")
        return override
    raw = os.environ.get("MAX_BYTES_BILLED", "").strip()
    if not raw:
        return DEFAULT_MAX_BYTES_BILLED
    val = int(raw)
    if val < 1:
        raise ValueError("MAX_BYTES_BILLED must be >= 1.")
    return val


class BigQueryClient:
    """Python BigQuery client strictly separating auth, metadata, SQL validation, dry-run, and execution."""

    def __init__(
        self,
        project_id: Optional[str] = None,
        dataset_id: Optional[str] = None,
        env_path: Optional[Path] = None,
        *,
        max_bytes_billed: Optional[int] = None,
        usage_logger: Optional[UsageLogger] = None,
        metadata_cache_ttl_seconds: int = DEFAULT_METADATA_CACHE_TTL_SECONDS,
        budget_guard: Optional[Any] = None,
        user_id: str = "local_user",
        st_secrets: Optional[Any] = None,
        credentials_info: Optional[dict[str, Any]] = None,
    ) -> None:
        from ui_formatter import resolve_mapping_secret, resolve_secret

        load_dotenv(dotenv_path=env_path or DEFAULT_ENV_PATH, override=False)
        self.project_id = (
            project_id
            or resolve_secret("GCP_PROJECT_ID", st_secrets=st_secrets)
            or "portfolio-2-enterprise-ai"
        )
        self.dataset_id = (
            dataset_id
            or resolve_secret("BQ_DATASET_ID", st_secrets=st_secrets)
            or "nova_retail"
        )
        self.max_bytes_billed = _resolve_max_bytes_billed(max_bytes_billed)
        self.usage_logger = usage_logger
        self.metadata_cache_ttl_seconds = max(0, int(metadata_cache_ttl_seconds))
        self.budget_guard = budget_guard
        self.user_id = str(user_id or "local_user")
        self._credentials_info = (
            dict(credentials_info)
            if credentials_info is not None
            else (
                resolve_mapping_secret("gcp_service_account", st_secrets=st_secrets)
                or resolve_mapping_secret("GCP_SERVICE_ACCOUNT_JSON", st_secrets=st_secrets)
            )
        )
        self.auth_mode = "service_account" if self._credentials_info else "adc"
        self._last_dry_run_floors: dict[str, int] = {}
        self._client: Optional[bigquery.Client] = None

    @staticmethod
    def _sql_digest(sql: str) -> str:
        norm = re.sub(r"\s+", " ", (sql or "").strip())
        return hashlib.sha256(norm.encode("utf-8")).hexdigest()[:16]

    def _get_client(self) -> bigquery.Client:
        if self._client is None:
            if self._credentials_info is not None:
                from google.oauth2 import service_account

                creds = service_account.Credentials.from_service_account_info(
                    self._credentials_info,
                    scopes=["https://www.googleapis.com/auth/bigquery.readonly", "https://www.googleapis.com/auth/bigquery"],
                )
                self._client = bigquery.Client(project=self.project_id, credentials=creds)
            else:
                self._client = bigquery.Client(project=self.project_id)
        return self._client

    def check_connection(self) -> ConnectionCheckResult:
        """1. Authentication and authorised dataset access check."""
        try:
            client = self._get_client()
            ds = client.get_dataset(f"{self.project_id}.{self.dataset_id}")
            return ConnectionCheckResult(
                service="BigQuery Sandbox",
                operation="authorised_access",
                status="Passed",
                details={
                    "project_id": self.project_id,
                    "dataset_id": ds.dataset_id,
                    "location": ds.location,
                },
            )
        except Exception as exc:  # noqa: BLE001
            return ConnectionCheckResult(
                service="BigQuery Sandbox",
                operation="authorised_access",
                status="Failed",
                error=str(exc),
            )

    def discover_metadata(self, *, force_refresh: bool = False) -> ConnectionCheckResult:
        """2. Metadata discovery via INFORMATION_SCHEMA with TTL caching and max_bytes_billed cap."""
        cache_key = (self.project_id, self.dataset_id)
        if not force_refresh and self.metadata_cache_ttl_seconds > 0:
            with _METADATA_CACHE_LOCK:
                entry = _METADATA_CACHE.get(cache_key)
                if entry is not None and time.monotonic() < entry[0]:
                    cached = entry[1]
                    cached_details = dict(cached.details or {})
                    cached_details["cache_hit"] = True
                    return ConnectionCheckResult(
                        service=cached.service,
                        operation=cached.operation,
                        status=cached.status,
                        details=cached_details,
                    )

        try:
            client = self._get_client()
            tables_sql = (
                f"SELECT table_name, table_type "
                f"FROM `{self.project_id}.{self.dataset_id}.INFORMATION_SCHEMA.TABLES` "
                f"ORDER BY table_name"
            )
            cols_sql = (
                f"SELECT table_name, column_name, data_type "
                f"FROM `{self.project_id}.{self.dataset_id}.INFORMATION_SCHEMA.COLUMNS` "
                f"ORDER BY table_name, ordinal_position"
            )
            meta_cfg = bigquery.QueryJobConfig(maximum_bytes_billed=self.max_bytes_billed)
            t_job = client.query(tables_sql, job_config=meta_cfg)
            tables = [{"table_name": r.table_name, "table_type": r.table_type} for r in t_job.result()]
            c_job = client.query(cols_sql, job_config=meta_cfg)
            col_rows = list(c_job.result())
            columns_by_table: dict[str, list[dict[str, str]]] = {}
            for r in col_rows:
                tname = str(r.table_name)
                columns_by_table.setdefault(tname, []).append(
                    {"column_name": str(r.column_name), "data_type": str(r.data_type)}
                )
            col_count = len(col_rows)

            t_proc = getattr(t_job, "total_bytes_processed", None)
            c_proc = getattr(c_job, "total_bytes_processed", None)
            t_bill = getattr(t_job, "total_bytes_billed", None)
            c_bill = getattr(c_job, "total_bytes_billed", None)
            meta_proc = (
                (t_proc or 0) + (c_proc or 0)
                if (t_proc is not None or c_proc is not None)
                else None
            )
            meta_bill = (
                (t_bill or 0) + (c_bill or 0)
                if (t_bill is not None or c_bill is not None)
                else None
            )

            if self.usage_logger is not None:
                self.usage_logger.log_event_safe(
                    UsageEvent(
                        project_id=self.project_id,
                        dataset_id=self.dataset_id,
                        operation_type="metadata",
                        purpose="discover_metadata",
                        status="Passed",
                        job_id=getattr(c_job, "job_id", None) or getattr(t_job, "job_id", None),
                        total_bytes_processed=meta_proc,
                        total_bytes_billed=meta_bill,
                    )
                )
            result = ConnectionCheckResult(
                service="BigQuery Sandbox",
                operation="metadata_discovery",
                status="Passed",
                details={
                    "project_id": self.project_id,
                    "dataset_id": self.dataset_id,
                    "table_count": len(tables),
                    "column_count": col_count,
                    "tables": tables,
                    "columns_by_table": columns_by_table,
                    "cache_hit": False,
                    "bytes_processed": meta_proc,
                    "bytes_billed": meta_bill,
                    "max_bytes_billed": self.max_bytes_billed,
                },
            )
            if self.metadata_cache_ttl_seconds > 0:
                with _METADATA_CACHE_LOCK:
                    _METADATA_CACHE[cache_key] = (
                        time.monotonic() + self.metadata_cache_ttl_seconds,
                        result,
                    )
            return result
        except Exception as exc:  # noqa: BLE001
            return ConnectionCheckResult(
                service="BigQuery Sandbox",
                operation="metadata_discovery",
                status="Failed",
                error=str(exc),
            )

    @staticmethod
    def validate_sql_policy(sql: str) -> tuple[bool, Optional[str]]:
        """3. Local read-only SQL policy check (SELECT/WITH only, no DDL/DML)."""
        stripped = (sql or "").strip()
        if not stripped:
            return False, "SQL query is empty."
        if not re.match(r"^(SELECT|WITH)\b", stripped, re.IGNORECASE):
            return False, "Only SELECT or WITH read-only queries are permitted."
        match = FORBIDDEN_SQL_PATTERN.search(stripped)
        if match:
            return False, f"Forbidden SQL keyword detected: {match.group(1).upper()}"
        return True, None

    def dry_run_sql(self, sql: str) -> ConnectionCheckResult:
        """4. SQL dry-run (estimates bytes_processed_estimate and enforces max_bytes_billed)."""
        ok, reason = self.validate_sql_policy(sql)
        if not ok:
            return ConnectionCheckResult(
                service="BigQuery Sandbox",
                operation="sql_dry_run",
                status="Blocked",
                error=reason,
            )
        try:
            client = self._get_client()
            job = client.query(sql, job_config=bigquery.QueryJobConfig(dry_run=True, use_query_cache=False))
            estimate = job.total_bytes_processed
            billed_est = estimate_minimum_billed_bytes(estimate, sql)
            minimum_billed_floor = billed_est["minimum_billed_floor_bytes"]
            self._last_dry_run_floors[self._sql_digest(sql)] = minimum_billed_floor
            exceeds = (
                (estimate is not None and estimate > self.max_bytes_billed)
                or minimum_billed_floor > self.max_bytes_billed
            )
            details: dict[str, Any] = {
                "bytes_processed_estimate": estimate,
                "minimum_billed_floor_bytes": minimum_billed_floor,
                "estimated_billed_bytes": minimum_billed_floor,
                "minimum_floor_bytes": billed_est["minimum_floor_bytes"],
                "referenced_tables": billed_est["referenced_tables"],
                "referenced_tables_count": billed_est["referenced_tables_count"],
                "is_authoritative_billing": False,
                "estimate_basis": billed_est["estimate_basis"],
                "max_bytes_billed": self.max_bytes_billed,
            }
            if self.usage_logger is not None:
                _, warn = self.usage_logger.log_event_safe(
                    UsageEvent(
                        project_id=self.project_id,
                        dataset_id=self.dataset_id,
                        operation_type="dry_run",
                        purpose="sql_dry_run",
                        status="Blocked" if exceeds else "Passed",
                        job_id=getattr(job, "job_id", None),
                        total_bytes_processed=estimate,
                        total_bytes_billed=0,
                    )
                )
                if warn:
                    details["usage_log_warning"] = warn
            if exceeds:
                return ConnectionCheckResult(
                    service="BigQuery Sandbox",
                    operation="sql_dry_run",
                    status="Blocked",
                    details=details,
                    error=(
                        f"Dry-run estimate (processed={estimate} B, minimum_billed_floor={minimum_billed_floor} B "
                        f"across {billed_est['referenced_tables_count']} table(s)) "
                        f"exceeds MAX_BYTES_BILLED ({self.max_bytes_billed} B)."
                    ),
                )
            return ConnectionCheckResult(
                service="BigQuery Sandbox",
                operation="sql_dry_run",
                status="Passed",
                details=details,
            )
        except Exception as exc:  # noqa: BLE001
            if self.usage_logger is not None:
                self.usage_logger.log_event_safe(
                    UsageEvent(
                        project_id=self.project_id,
                        dataset_id=self.dataset_id,
                        operation_type="failed",
                        purpose="sql_dry_run",
                        status="Failed",
                        error_message=str(exc),
                    )
                )
            return ConnectionCheckResult(
                service="BigQuery Sandbox",
                operation="sql_dry_run",
                status="Failed",
                error=str(exc),
            )

    def execute_readonly_sql(
        self,
        sql: str,
        max_rows: int = 100,
        *,
        estimated_floor_bytes: Optional[int] = None,
    ) -> ConnectionCheckResult:
        """5. Actual read-only SQL execution with maximum_bytes_billed, DailyBudgetGuard, and usage logging."""
        ok, reason = self.validate_sql_policy(sql)
        if not ok:
            return ConnectionCheckResult(
                service="BigQuery Sandbox",
                operation="sql_execution",
                status="Blocked",
                error=reason,
            )

        # Stage 4: Reserve minimum billed floor via existing DailyBudgetGuard (when configured)
        reservation_id: Optional[str] = None
        floor_bytes: Optional[int] = None
        if self.budget_guard is not None:
            sql_key = self._sql_digest(sql)
            cached_floor = self._last_dry_run_floors.pop(sql_key, None)
            if estimated_floor_bytes is not None:
                floor_bytes = max(0, int(estimated_floor_bytes))
            elif cached_floor is not None:
                floor_bytes = cached_floor
            else:
                floor_bytes = estimate_minimum_billed_bytes(None, sql)["minimum_billed_floor_bytes"]
            try:
                decision = self.budget_guard.reserve(
                    dataset_id=self.dataset_id,
                    estimated_floor_bytes=floor_bytes,
                    user_id=self.user_id,
                    purpose="readonly_sql_execution",
                )
            except Exception as exc:  # noqa: BLE001
                return ConnectionCheckResult(
                    service="BigQuery Sandbox",
                    operation="sql_execution",
                    status="Blocked",
                    error=f"Daily budget check failed safely; query not executed ({exc}).",
                )
            if not decision.allowed:
                if self.usage_logger is not None:
                    self.usage_logger.log_event_safe(
                        UsageEvent(
                            project_id=self.project_id,
                            dataset_id=self.dataset_id,
                            operation_type="cancelled",
                            purpose="readonly_sql_execution",
                            status="Blocked",
                            error_message=decision.reason_code,
                        )
                    )
                return ConnectionCheckResult(
                    service="BigQuery Sandbox",
                    operation="sql_execution",
                    status="Blocked",
                    details={
                        "budget_reason_code": decision.reason_code,
                        "budget_state": decision.budget_state,
                        "daily_limit_bytes": decision.daily_limit_bytes,
                        "remaining_available_bytes": decision.remaining_available_bytes,
                        "requested_floor_bytes": decision.requested_floor_bytes,
                        "date_utc": decision.date_utc,
                    },
                    error=decision.message,
                )
            reservation_id = decision.reservation_id

        try:
            client = self._get_client()
            job_config = bigquery.QueryJobConfig(maximum_bytes_billed=self.max_bytes_billed)
            job = client.query(sql, job_config=job_config)
            rows = [dict(r) for r in job.result(max_results=max_rows)]
            if getattr(job, "total_bytes_billed", None) is None and hasattr(job, "reload"):
                try:
                    job.reload()
                except Exception:  # noqa: BLE001
                    pass
            processed = getattr(job, "total_bytes_processed", None)
            billed = getattr(job, "total_bytes_billed", None)
            cache_hit = bool(getattr(job, "cache_hit", False))
            details: dict[str, Any] = {
                "job_id": job.job_id,
                "bytes_processed": processed,
                "bytes_billed": billed,
                "cache_hit": cache_hit,
                "max_bytes_billed": self.max_bytes_billed,
                "row_count": len(rows),
                "rows": rows,
            }
            if self.budget_guard is not None and reservation_id is not None:
                details["budget_reservation_id"] = reservation_id
                details["budget_reserved_floor_bytes"] = floor_bytes
                # Reconcile when billing stats are confirmed OR query was served from cache.
                # If stats are genuinely unavailable on a non-cached job, keep the reservation
                # active (do NOT fabricate 0 billed bytes) and surface an explicit warning.
                if cache_hit or billed is not None:
                    try:
                        rec = self.budget_guard.reconcile(
                            reservation_id,
                            actual_billed_bytes=0 if cache_hit else billed,
                            job_id=job.job_id,
                            cached=cache_hit,
                        )
                        details["budget_reconciliation"] = {
                            "status": rec.status,
                            "confirmed_billed_bytes": rec.confirmed_billed_bytes,
                            "released_delta_bytes": rec.released_delta_bytes,
                            "overage_above_reservation_bytes": rec.overage_above_reservation_bytes,
                            "daily_confirmed_overage_bytes": rec.daily_confirmed_overage_bytes,
                            "daily_committed_overage_bytes": rec.daily_committed_overage_bytes,
                            "is_daily_over_budget": rec.is_daily_over_budget,
                            "budget_state": rec.budget_state,
                            "date_utc": rec.date_utc,
                        }
                    except Exception as exc:  # noqa: BLE001
                        details["budget_warning"] = f"Budget reconciliation failed (non-fatal): {exc}"
                else:
                    details["budget_warning"] = (
                        "BigQuery billing stats unavailable; minimum floor reservation kept active "
                        "to avoid under-counting daily usage."
                    )
            if self.usage_logger is not None:
                op_type = "stats_unavailable" if (billed is None and not cache_hit) else "sql_query"
                _, warn = self.usage_logger.log_event_safe(
                    UsageEvent(
                        project_id=self.project_id,
                        dataset_id=self.dataset_id,
                        operation_type=op_type,
                        purpose="readonly_sql_execution",
                        status="Passed",
                        job_id=job.job_id,
                        total_bytes_processed=processed,
                        total_bytes_billed=0 if cache_hit else billed,
                    )
                )
                if warn:
                    details["usage_log_warning"] = warn
            return ConnectionCheckResult(
                service="BigQuery Sandbox",
                operation="sql_execution",
                status="Passed",
                details=details,
            )
        except Exception as exc:  # noqa: BLE001
            if self.budget_guard is not None and reservation_id is not None:
                try:
                    self.budget_guard.release(reservation_id, reason="sql_execution_failed")
                except Exception:  # noqa: BLE001
                    pass
            if self.usage_logger is not None:
                self.usage_logger.log_event_safe(
                    UsageEvent(
                        project_id=self.project_id,
                        dataset_id=self.dataset_id,
                        operation_type="failed",
                        purpose="readonly_sql_execution",
                        status="Failed",
                        error_message=str(exc),
                    )
                )
            return ConnectionCheckResult(
                service="BigQuery Sandbox",
                operation="sql_execution",
                status="Failed",
                error=str(exc),
            )

    def validate_dataset_exists(
        self,
        dataset_id: Optional[str] = None,
        *,
        allow_live: bool = False,
    ) -> ConnectionCheckResult:
        """Validate dataset existence; returns explicit offline status when allow_live=False (B-05)."""
        target_dataset = dataset_id or self.dataset_id
        if not allow_live:
            return ConnectionCheckResult(
                service="BigQuery Sandbox",
                operation="dataset_validation_offline",
                status="Blocked",
                details={
                    "project_id": self.project_id,
                    "dataset_id": target_dataset,
                    "live_validation_performed": False,
                    "mode": "offline",
                },
                error="Live dataset validation disabled (allow_live=False); dataset not verified against BigQuery.",
            )
        prev_ds = self.dataset_id
        try:
            self.dataset_id = target_dataset
            return self.check_connection()
        finally:
            self.dataset_id = prev_ds
