"""Supabase PostgreSQL adapters for shared budget reservations and usage logging (Stage 5 M3).

Implements the existing ``BudgetStoreProtocol`` verbatim so ``DailyBudgetGuard``,
``BigQueryClient``, and ``P1-P5`` require zero business-logic changes.
Designed for Supavisor transaction-pooler connections (port 6543).
Supports dependency injection via ``connect_fn`` for 100% offline unit/concurrency testing.
"""

from __future__ import annotations

import contextlib
from datetime import datetime, timezone
from typing import Any, Callable, Optional

from connections.usage_logger import (
    FREE_QUERY_BYTES_PER_MONTH,
    FREE_STORAGE_BYTES,
    estimate_on_demand_cost_usd,
)

# Stable 64-bit advisory lock keys for cross-instance serialization
BUDGET_ADVISORY_LOCK_KEY = 600_001_001


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def default_pg_connect(dsn: str) -> Any:
    """Open a psycopg v3 connection (autocommit=False, prepare_threshold=None for Supavisor)."""
    try:
        import psycopg
    except ImportError as exc:
        raise RuntimeError(
            "psycopg is required for Supabase PostgreSQL mode. "
            "Install psycopg[binary]>=3.2,<4.0 in the hosted environment."
        ) from exc
    return psycopg.connect(dsn, autocommit=False, connect_timeout=10, prepare_threshold=None)


class SupabaseBudgetStore:
    """Transactional PostgreSQL implementation of ``BudgetStoreProtocol``."""

    def __init__(
        self,
        dsn: str,
        *,
        connect_fn: Optional[Callable[[str], Any]] = None,
    ) -> None:
        if not (dsn or "").strip():
            raise ValueError("Supabase PostgreSQL DSN is required.")
        self._dsn = dsn.strip()
        self._connect_fn = connect_fn or default_pg_connect

    @contextlib.contextmanager
    def _connection(self):
        conn = self._connect_fn(self._dsn)
        try:
            yield conn
        finally:
            try:
                conn.close()
            except Exception:  # noqa: BLE001
                pass

    @staticmethod
    def _sum_totals(cur: Any, date_utc: str) -> tuple[int, int]:
        cur.execute(
            """
            SELECT
                COALESCE(SUM(CASE WHEN status = 'RECONCILED' THEN confirmed_billed_bytes ELSE 0 END), 0),
                COALESCE(SUM(CASE WHEN status = 'RESERVED' THEN reserved_bytes ELSE 0 END), 0)
            FROM budget_reservations
            WHERE date_utc = %s
            """,
            (date_utc,),
        )
        row = cur.fetchone()
        if not row:
            return 0, 0
        return int(row[0] or 0), int(row[1] or 0)

    def get_totals(self, date_utc: str) -> tuple[int, int]:
        with self._connection() as conn:
            with conn.cursor() as cur:
                totals = self._sum_totals(cur, date_utc)
            conn.commit()
            return totals

    def reserve_atomic(
        self,
        *,
        reservation_id: str,
        date_utc: str,
        daily_limit_bytes: int,
        dataset_id: str,
        user_id: str,
        estimated_floor_bytes: int,
        purpose: str,
    ) -> tuple[bool, int, int]:
        with self._connection() as conn:
            try:
                with conn.cursor() as cur:
                    cur.execute("SELECT pg_advisory_xact_lock(%s)", (BUDGET_ADVISORY_LOCK_KEY,))
                    confirmed, reserved = self._sum_totals(cur, date_utc)
                    available = daily_limit_bytes - (confirmed + reserved)
                    if estimated_floor_bytes > available:
                        conn.rollback()
                        return False, confirmed, reserved
                    now = _utc_now_iso()
                    cur.execute(
                        """
                        INSERT INTO budget_reservations (
                            reservation_id, date_utc, dataset_id, user_id, purpose,
                            estimated_floor_bytes, reserved_bytes, confirmed_billed_bytes,
                            status, created_at_utc, updated_at_utc
                        ) VALUES (%s, %s, %s, %s, %s, %s, %s, NULL, 'RESERVED', %s, %s)
                        """,
                        (
                            reservation_id,
                            date_utc,
                            dataset_id,
                            user_id,
                            purpose,
                            int(estimated_floor_bytes),
                            int(estimated_floor_bytes),
                            now,
                            now,
                        ),
                    )
                conn.commit()
                return True, confirmed, reserved + int(estimated_floor_bytes)
            except Exception:
                conn.rollback()
                raise

    def reconcile_atomic(
        self,
        *,
        reservation_id: str,
        actual_billed_bytes: int,
        job_id: Optional[str],
        cached: bool,
    ) -> dict[str, Any]:
        with self._connection() as conn:
            try:
                with conn.cursor() as cur:
                    cur.execute("SELECT pg_advisory_xact_lock(%s)", (BUDGET_ADVISORY_LOCK_KEY,))
                    cur.execute(
                        """
                        SELECT date_utc, reserved_bytes, confirmed_billed_bytes, status
                        FROM budget_reservations
                        WHERE reservation_id = %s
                        FOR UPDATE
                        """,
                        (reservation_id,),
                    )
                    row = cur.fetchone()
                    if row is None:
                        conn.rollback()
                        raise KeyError(f"Unknown reservation_id: {reservation_id}")
                    date_utc, orig_reserved, existing_confirmed, status = (
                        str(row[0]),
                        int(row[1]),
                        int(row[2] or 0),
                        str(row[3]),
                    )
                    if status != "RESERVED":
                        confirmed, reserved = self._sum_totals(cur, date_utc)
                        conn.commit()
                        return {
                            "date_utc": date_utc,
                            "status": status,
                            "duplicate_ignored": True,
                            "reserved_bytes": orig_reserved,
                            "confirmed_billed_bytes": existing_confirmed,
                            "daily_confirmed": confirmed,
                            "daily_reserved": reserved,
                        }
                    effective_actual = 0 if cached else max(0, int(actual_billed_bytes))
                    note = "cache_hit_zero_billed" if cached else "reconciled_from_bq_job_stats"
                    cur.execute(
                        """
                        UPDATE budget_reservations
                        SET status = 'RECONCILED',
                            confirmed_billed_bytes = %s,
                            job_id = %s,
                            cached = %s,
                            note = %s,
                            updated_at_utc = %s
                        WHERE reservation_id = %s
                        """,
                        (effective_actual, job_id, bool(cached), note, _utc_now_iso(), reservation_id),
                    )
                    confirmed, reserved = self._sum_totals(cur, date_utc)
                conn.commit()
                return {
                    "date_utc": date_utc,
                    "status": "RECONCILED",
                    "duplicate_ignored": False,
                    "reserved_bytes": orig_reserved,
                    "confirmed_billed_bytes": effective_actual,
                    "daily_confirmed": confirmed,
                    "daily_reserved": reserved,
                }
            except Exception:
                conn.rollback()
                raise

    def release_atomic(self, *, reservation_id: str, reason: str) -> dict[str, Any]:
        with self._connection() as conn:
            try:
                with conn.cursor() as cur:
                    cur.execute("SELECT pg_advisory_xact_lock(%s)", (BUDGET_ADVISORY_LOCK_KEY,))
                    cur.execute(
                        """
                        SELECT date_utc, reserved_bytes, confirmed_billed_bytes, status
                        FROM budget_reservations
                        WHERE reservation_id = %s
                        FOR UPDATE
                        """,
                        (reservation_id,),
                    )
                    row = cur.fetchone()
                    if row is None:
                        conn.rollback()
                        raise KeyError(f"Unknown reservation_id: {reservation_id}")
                    date_utc, orig_reserved, existing_confirmed, status = (
                        str(row[0]),
                        int(row[1]),
                        int(row[2] or 0),
                        str(row[3]),
                    )
                    if status != "RESERVED":
                        confirmed, reserved = self._sum_totals(cur, date_utc)
                        conn.commit()
                        return {
                            "date_utc": date_utc,
                            "status": status,
                            "duplicate_ignored": True,
                            "reserved_bytes": orig_reserved,
                            "confirmed_billed_bytes": existing_confirmed,
                            "daily_confirmed": confirmed,
                            "daily_reserved": reserved,
                        }
                    cur.execute(
                        """
                        UPDATE budget_reservations
                        SET status = 'RELEASED',
                            confirmed_billed_bytes = 0,
                            note = %s,
                            updated_at_utc = %s
                        WHERE reservation_id = %s
                        """,
                        (reason, _utc_now_iso(), reservation_id),
                    )
                    confirmed, reserved = self._sum_totals(cur, date_utc)
                conn.commit()
                return {
                    "date_utc": date_utc,
                    "status": "RELEASED",
                    "duplicate_ignored": False,
                    "reserved_bytes": orig_reserved,
                    "confirmed_billed_bytes": 0,
                    "daily_confirmed": confirmed,
                    "daily_reserved": reserved,
                }
            except Exception:
                conn.rollback()
                raise


class SupabaseUsageStore:
    """Metadata-only shared PostgreSQL storage backend for ``UsageLogger``."""

    def __init__(
        self,
        dsn: str,
        *,
        connect_fn: Optional[Callable[[str], Any]] = None,
    ) -> None:
        if not (dsn or "").strip():
            raise ValueError("Supabase PostgreSQL DSN is required.")
        self._dsn = dsn.strip()
        self._connect_fn = connect_fn or default_pg_connect

    @contextlib.contextmanager
    def _connection(self):
        conn = self._connect_fn(self._dsn)
        try:
            yield conn
        finally:
            try:
                conn.close()
            except Exception:  # noqa: BLE001
                pass

    def append_event(self, payload: dict[str, Any]) -> None:
        with self._connection() as conn:
            try:
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        INSERT INTO usage_events (
                            event_id, timestamp_utc, project_id, dataset_id, operation_type,
                            purpose, job_id, total_bytes_processed, total_bytes_billed,
                            estimated_cost_usd, status, error_message, sync_status
                        ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 'synced')
                        ON CONFLICT (event_id) DO NOTHING
                        """,
                        (
                            payload["event_id"],
                            payload["timestamp_utc"],
                            payload["project_id"],
                            payload["dataset_id"],
                            payload["operation_type"],
                            payload["purpose"],
                            payload.get("job_id"),
                            payload.get("total_bytes_processed"),
                            payload.get("total_bytes_billed"),
                            payload.get("estimated_cost_usd"),
                            payload["status"],
                            payload.get("error_message"),
                        ),
                    )
                conn.commit()
            except Exception:
                conn.rollback()
                raise

    def get_usage_records(self, limit: int = 200) -> list[dict[str, Any]]:
        cols = [
            "event_id", "timestamp_utc", "project_id", "dataset_id", "operation_type",
            "purpose", "job_id", "total_bytes_processed", "total_bytes_billed",
            "estimated_cost_usd", "status", "error_message", "sync_status",
            "retry_count", "last_error",
        ]
        with self._connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    f"SELECT {', '.join(cols)} FROM usage_events ORDER BY timestamp_utc DESC LIMIT %s",
                    (int(limit),),
                )
                rows = cur.fetchall()
            conn.commit()
        return [dict(zip(cols, row)) for row in rows]

    def get_monthly_summary(
        self,
        year_month: str,
        *,
        storage_bytes_snapshot: Optional[int] = None,
    ) -> dict[str, Any]:
        with self._connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT
                        COUNT(*),
                        COALESCE(SUM(total_bytes_processed), 0),
                        COALESCE(SUM(total_bytes_billed), 0)
                    FROM usage_events
                    WHERE substr(timestamp_utc, 1, 7) = %s
                      AND operation_type = 'sql_query'
                    """,
                    (year_month,),
                )
                sql_row = cur.fetchone() or (0, 0, 0)
                cur.execute(
                    """
                    SELECT operation_type, COUNT(*)
                    FROM usage_events
                    WHERE substr(timestamp_utc, 1, 7) = %s
                      AND operation_type != 'sql_query'
                    GROUP BY operation_type
                    """,
                    (year_month,),
                )
                other_rows = cur.fetchall() or []
            conn.commit()
        processed = int(sql_row[1] or 0)
        billed = int(sql_row[2] or 0)
        return {
            "year_month": year_month,
            "sql_query_count": int(sql_row[0] or 0),
            "total_bytes_processed": processed,
            "total_bytes_billed": billed,
            "remaining_free_query_bytes": max(0, FREE_QUERY_BYTES_PER_MONTH - billed),
            "estimated_cost_usd": estimate_on_demand_cost_usd(billed),
            "cost_note": "Estimated — not authoritative GCP billing.",
            "storage_bytes_snapshot": storage_bytes_snapshot,
            "remaining_free_storage_bytes": (
                max(0, FREE_STORAGE_BYTES - storage_bytes_snapshot) if storage_bytes_snapshot is not None else None
            ),
            "non_billable_operation_counts": {str(r[0]): int(r[1]) for r in other_rows},
        }
