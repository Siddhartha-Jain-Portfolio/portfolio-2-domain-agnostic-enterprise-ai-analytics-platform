"""Centralised append-only BigQuery usage logger & server-side admin auth gate (NEW-15)."""

from __future__ import annotations

import contextlib
import hashlib
import hmac
import os
import secrets
import sqlite3
import time
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal, Optional

OperationType = Literal[
    "sql_query",
    "metadata",
    "dry_run",
    "failed",
    "cancelled",
    "stats_unavailable",
]

FREE_QUERY_BYTES_PER_MONTH = 1024 ** 4  # 1 TiB
FREE_STORAGE_BYTES = 10 * (1024 ** 3)  # 10 GiB (reference allowance; verify current GCP pricing)
DEFAULT_ON_DEMAND_USD_PER_TIB = 6.25  # Estimate only; NOT authoritative GCP billing
DEFAULT_LOG_PATH = Path(__file__).resolve().parents[1] / "runtime" / "bq_usage_log.sqlite"
DEFAULT_ADMIN_TOKEN_TTL_SECONDS = 30 * 60


def _utc_now_iso_z() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def estimate_on_demand_cost_usd(monthly_billed_bytes: int, rate_per_tib: float = DEFAULT_ON_DEMAND_USD_PER_TIB) -> float:
    """Estimate USD cost above 1 TiB free tier (ESTIMATE ONLY — not authoritative GCP billing)."""
    overage = max(0, monthly_billed_bytes - FREE_QUERY_BYTES_PER_MONTH)
    return round((overage / FREE_QUERY_BYTES_PER_MONTH) * rate_per_tib, 6)


def hash_admin_password(password: str, salt: Optional[bytes] = None) -> str:
    """Create a salted scrypt hash formatted as 'scrypt$<salt_hex>$<hash_hex>'."""
    salt_bytes = salt if salt is not None else secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode("utf-8"), salt=salt_bytes, n=16384, r=8, p=1)
    return f"scrypt${salt_bytes.hex()}${digest.hex()}"


def verify_admin_password(password: str, stored_hash: str) -> bool:
    """Verify a password against a stored 'scrypt$<salt_hex>$<hash_hex>' hash in constant time."""
    if not password or not stored_hash:
        return False
    parts = stored_hash.split("$")
    if len(parts) != 3 or parts[0] != "scrypt":
        return False
    try:
        salt_bytes = bytes.fromhex(parts[1])
        expected_hex = parts[2]
        digest = hashlib.scrypt(password.encode("utf-8"), salt=salt_bytes, n=16384, r=8, p=1)
    except ValueError:
        return False
    return hmac.compare_digest(digest.hex(), expected_hex)


@dataclass
class UsageEvent:
    """Single append-only usage event (no raw SQL text or customer PII)."""

    project_id: str
    dataset_id: str
    operation_type: OperationType
    purpose: str
    status: str
    job_id: Optional[str] = None
    total_bytes_processed: Optional[int] = None
    total_bytes_billed: Optional[int] = None
    error_message: Optional[str] = None
    event_id: Optional[str] = None
    timestamp_utc: Optional[str] = None

    def resolved_event_id(self) -> str:
        if self.event_id:
            return self.event_id
        if self.job_id:
            return f"{self.operation_type}:{self.job_id}"
        return f"{self.operation_type}:{uuid.uuid4()}"


class AdminSessionManager:
    """Server-side opaque session token store for admin-only usage-log access."""

    def __init__(
        self,
        password_hash: Optional[str] = None,
        *,
        ttl_seconds: int = DEFAULT_ADMIN_TOKEN_TTL_SECONDS,
    ) -> None:
        self._password_hash = password_hash if password_hash is not None else os.environ.get("ADMIN_PASSWORD_HASH", "")
        self.ttl_seconds = ttl_seconds
        self._tokens: dict[str, float] = {}

    def login(self, password: str) -> str:
        """Verify admin password and issue a short-lived opaque token."""
        if not self._password_hash:
            raise PermissionError("ADMIN_PASSWORD_HASH is not configured.")
        if not verify_admin_password(password, self._password_hash):
            raise PermissionError("Invalid administrator credentials.")
        token = secrets.token_urlsafe(32)
        self._tokens[token] = time.monotonic() + self.ttl_seconds
        return token

    def logout(self, token: str) -> None:
        self._tokens.pop(token, None)

    def require_valid_token(self, token: Optional[str]) -> None:
        """Validate server-issued admin token; raise PermissionError if missing/invalid/expired."""
        if not token or not isinstance(token, str):
            raise PermissionError("Administrator authentication required.")
        expiry = self._tokens.get(token)
        if expiry is None:
            raise PermissionError("Invalid administrator session token.")
        if time.monotonic() > expiry:
            self._tokens.pop(token, None)
            raise PermissionError("Administrator session token expired.")


class UsageLogger:
    """Append-only SQLite usage logger with non-fatal writes and admin-gated reads."""

    def __init__(
        self,
        db_path: Optional[Path] = None,
        *,
        backend: Optional[str] = None,
        admin_auth: Optional[AdminSessionManager] = None,
        cloud_store: Optional[Any] = None,
    ) -> None:
        self.db_path = Path(db_path) if db_path is not None else DEFAULT_LOG_PATH
        self.backend = (backend or os.environ.get("USAGE_LOG_BACKEND") or "sqlite").lower()
        self.admin_auth = admin_auth
        self.cloud_store = cloud_store
        if self.cloud_store is None:
            self._init_db()

    def _connect(self) -> sqlite3.Connection:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with contextlib.closing(self._connect()) as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS usage_events (
                    event_id TEXT PRIMARY KEY,
                    timestamp_utc TEXT NOT NULL,
                    project_id TEXT NOT NULL,
                    dataset_id TEXT NOT NULL,
                    operation_type TEXT NOT NULL,
                    purpose TEXT NOT NULL,
                    job_id TEXT,
                    total_bytes_processed INTEGER,
                    total_bytes_billed INTEGER,
                    estimated_cost_usd REAL,
                    status TEXT NOT NULL,
                    error_message TEXT,
                    sync_status TEXT NOT NULL DEFAULT 'pending',
                    retry_count INTEGER NOT NULL DEFAULT 0,
                    last_error TEXT
                )
                """
            )
            conn.commit()

    def log_event_safe(self, event: UsageEvent) -> tuple[bool, Optional[str]]:
        """Append usage event without ever raising and breaking the main query.

        Returns (success, warning_message).
        """
        try:
            event_id = event.resolved_event_id()
            ts = event.timestamp_utc or _utc_now_iso_z()
            est_cost = None
            if event.operation_type == "sql_query" and event.total_bytes_billed is not None:
                est_cost = round((event.total_bytes_billed / FREE_QUERY_BYTES_PER_MONTH) * DEFAULT_ON_DEMAND_USD_PER_TIB, 8)
            if self.cloud_store is not None:
                self.cloud_store.append_event(
                    {
                        "event_id": event_id,
                        "timestamp_utc": ts,
                        "project_id": event.project_id,
                        "dataset_id": event.dataset_id,
                        "operation_type": event.operation_type,
                        "purpose": event.purpose,
                        "job_id": event.job_id,
                        "total_bytes_processed": event.total_bytes_processed,
                        "total_bytes_billed": event.total_bytes_billed,
                        "estimated_cost_usd": est_cost,
                        "status": event.status,
                        "error_message": event.error_message,
                    }
                )
                return True, None
            with contextlib.closing(self._connect()) as conn:
                # INSERT OR IGNORE preserves append-only & deduplicates deterministic event_id.
                conn.execute(
                    """
                    INSERT OR IGNORE INTO usage_events (
                        event_id, timestamp_utc, project_id, dataset_id, operation_type,
                        purpose, job_id, total_bytes_processed, total_bytes_billed,
                        estimated_cost_usd, status, error_message, sync_status
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending')
                    """,
                    (
                        event_id,
                        ts,
                        event.project_id,
                        event.dataset_id,
                        event.operation_type,
                        event.purpose,
                        event.job_id,
                        event.total_bytes_processed,
                        event.total_bytes_billed,
                        est_cost,
                        event.status,
                        event.error_message,
                    ),
                )
                conn.commit()
            return True, None
        except Exception as exc:  # noqa: BLE001
            return False, f"Usage logging failed (non-fatal): {exc}"

    def _require_admin(self, admin_token: Optional[str]) -> None:
        if self.admin_auth is None:
            raise PermissionError("AdminSessionManager is not configured.")
        self.admin_auth.require_valid_token(admin_token)

    def get_usage_records(self, admin_token: Optional[str], limit: int = 200) -> list[dict[str, Any]]:
        """Return append-only usage records strictly to an authenticated administrator."""
        self._require_admin(admin_token)
        if self.cloud_store is not None:
            return self.cloud_store.get_usage_records(limit=limit)
        with contextlib.closing(self._connect()) as conn:
            rows = conn.execute(
                "SELECT * FROM usage_events ORDER BY timestamp_utc DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [dict(r) for r in rows]

    def get_monthly_summary(
        self,
        admin_token: Optional[str],
        year_month: str,
        *,
        storage_bytes_snapshot: Optional[int] = None,
    ) -> dict[str, Any]:
        """Return monthly query usage totals excluding dry_run and metadata operations."""
        self._require_admin(admin_token)
        if self.cloud_store is not None:
            return self.cloud_store.get_monthly_summary(
                year_month,
                storage_bytes_snapshot=storage_bytes_snapshot,
            )
        with contextlib.closing(self._connect()) as conn:
            row = conn.execute(
                """
                SELECT
                    COUNT(*) AS sql_query_count,
                    COALESCE(SUM(total_bytes_processed), 0) AS total_bytes_processed,
                    COALESCE(SUM(total_bytes_billed), 0) AS total_bytes_billed
                FROM usage_events
                WHERE substr(timestamp_utc, 1, 7) = ?
                  AND operation_type = 'sql_query'
                """,
                (year_month,),
            ).fetchone()
            other_counts = conn.execute(
                """
                SELECT operation_type, COUNT(*) AS cnt
                FROM usage_events
                WHERE substr(timestamp_utc, 1, 7) = ?
                  AND operation_type != 'sql_query'
                GROUP BY operation_type
                """,
                (year_month,),
            ).fetchall()
        processed = int(row["total_bytes_processed"] or 0)
        billed = int(row["total_bytes_billed"] or 0)
        return {
            "year_month": year_month,
            "sql_query_count": int(row["sql_query_count"] or 0),
            "total_bytes_processed": processed,
            "total_bytes_billed": billed,
            "remaining_free_query_bytes": max(0, FREE_QUERY_BYTES_PER_MONTH - billed),
            "estimated_cost_usd": estimate_on_demand_cost_usd(billed),
            "cost_note": "Estimated — not authoritative GCP billing.",
            "storage_bytes_snapshot": storage_bytes_snapshot,
            "remaining_free_storage_bytes": (
                max(0, FREE_STORAGE_BYTES - storage_bytes_snapshot) if storage_bytes_snapshot is not None else None
            ),
            "non_billable_operation_counts": {r["operation_type"]: int(r["cnt"]) for r in other_counts},
        }

    def get_pending_sync_records(self, admin_token: Optional[str]) -> list[dict[str, Any]]:
        """Return locally buffered records awaiting optional cloud batch upload."""
        self._require_admin(admin_token)
        with contextlib.closing(self._connect()) as conn:
            rows = conn.execute(
                "SELECT * FROM usage_events WHERE sync_status = 'pending' ORDER BY timestamp_utc ASC"
            ).fetchall()
        return [dict(r) for r in rows]

    def sync_pending_to_bigquery(self, admin_token: Optional[str], *_args: Any, **_kwargs: Any) -> dict[str, Any]:
        """Optional BigQuery batch-load sync interface (disabled by default in local mode)."""
        self._require_admin(admin_token)
        if self.backend != "bigquery":
            return {"synced": 0, "status": "skipped", "reason": "USAGE_LOG_BACKEND is not set to 'bigquery'."}
        return {"synced": 0, "status": "deferred", "reason": "Cloud batch sync activation deferred until MQ5 deployment."}
