"""Shared application-wide daily BigQuery budget guard (Stage 2).

Manages a configurable project-wide daily budget (default: 10 GiB binary =
10,737,418,240 bytes) shared across all users, sessions, and enterprises
(nova_retail, sidra_bank, sidra_packaging).

DAILY RESET TIMEZONE:
All budget records, usage calculations, and daily snapshots use UTC calendar
dates (``YYYY-MM-DD``), resetting daily at midnight UTC (00:00 UTC). Each
reservation is settled against the UTC date on which it was created, even if
reconciliation occurs after midnight UTC. This application-level reset is
distinct from Google Cloud's ``QueryUsagePerDay`` quota, which resets at
midnight Pacific Time (PT).

RESERVATION OVERAGE & NON-HARD-CAP NOTE:
Pre-execution reservations use the Stage 1 minimum billed-floor estimate, which
is a lower-bound floor — NOT a guaranteed upper bound on final BigQuery billing.
Therefore, this engine CANNOT guarantee that the 10 GiB daily budget will never
be exceeded when a query's final ``total_bytes_billed`` exceeds its reservation.
Instead, it guarantees:
  1. Actual billed usage is recorded accurately against the reservation's UTC day.
  2. Other active reservations remain accurately tracked and are not released or
     double-counted when another query experiences an overage.
  3. New reservations are blocked immediately once committed usage (confirmed +
     active reservations) reaches or exceeds the daily limit.
  4. Any daily confirmed or committed overage is reported explicitly in both
     ``get_snapshot()`` and ``ReconciliationResult``.

DEVELOPMENT PERSISTENCE NOTE:
``SQLiteBudgetStore`` provides atomic ``BEGIN IMMEDIATE`` transactions suitable
for local single-host development and testing ONLY. It is NOT production-ready
shared cloud persistence across ephemeral Streamlit Community Cloud containers;
Stage 5 will swap in a cloud transactional backend via the same interface.
"""

from __future__ import annotations

import contextlib
import sqlite3
import threading
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Literal, Optional, Protocol

BudgetState = Literal["NORMAL", "MONITOR", "WARNING", "HIGH_USAGE", "EXHAUSTED"]
ReservationStatus = Literal["RESERVED", "RECONCILED", "RELEASED"]

GIB_BYTES = 1024 ** 3  # Binary GiB convention (1,073,741,824 bytes)
DEFAULT_DAILY_BUDGET_BYTES = 10 * GIB_BYTES  # 10 GiB = 10,737,418,240 bytes
DEFAULT_BUDGET_DB_PATH = Path(__file__).resolve().parents[1] / "runtime" / "daily_budget_dev.sqlite"
DAILY_RESET_TIMEZONE = "UTC"
DAILY_RESET_POLICY = (
    "Resets daily at 00:00 UTC (YYYY-MM-DD); distinct from Google Cloud "
    "QueryUsagePerDay quota, which resets at midnight Pacific Time."
)


def _utc_today_str() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


@dataclass(frozen=True)
class BudgetThresholds:
    """Configurable percentage thresholds (0-100) for daily budget states."""

    monitor_pct: float = 50.0
    warning_pct: float = 70.0
    high_usage_pct: float = 85.0
    exhausted_pct: float = 100.0


@dataclass(frozen=True)
class BudgetDecision:
    """Result of checking and attempting to reserve budget prior to execution."""

    allowed: bool
    reason_code: str
    message: str
    reservation_id: Optional[str]
    budget_state: BudgetState
    daily_limit_bytes: int
    confirmed_billed_bytes: int
    active_reserved_bytes: int
    remaining_available_bytes: int
    requested_floor_bytes: int
    usage_pct: float
    date_utc: str


@dataclass(frozen=True)
class ReconciliationResult:
    """Result of reconciling or releasing a prior reservation.

    Distinguishes per-query overage vs. the original reservation
    (``overage_above_reservation_bytes``) from project-wide daily overages
    against ``daily_limit_bytes`` (``daily_confirmed_overage_bytes`` and
    ``daily_committed_overage_bytes``).
    """

    reservation_id: str
    date_utc: str
    status: ReservationStatus
    duplicate_ignored: bool
    reserved_bytes: int
    confirmed_billed_bytes: int
    released_delta_bytes: int
    overage_above_reservation_bytes: int
    daily_confirmed_billed_bytes: int
    daily_active_reserved_bytes: int
    daily_confirmed_overage_bytes: int
    daily_committed_overage_bytes: int
    is_daily_over_budget: bool
    remaining_available_bytes: int
    budget_state: BudgetState


class BudgetStoreProtocol(Protocol):
    """Storage adapter interface so Stage 5 can plug in a cloud transactional backend."""

    def get_totals(self, date_utc: str) -> tuple[int, int]: ...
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
    ) -> tuple[bool, int, int]: ...
    def reconcile_atomic(
        self,
        *,
        reservation_id: str,
        actual_billed_bytes: int,
        job_id: Optional[str],
        cached: bool,
    ) -> dict[str, Any]: ...
    def release_atomic(
        self,
        *,
        reservation_id: str,
        reason: str,
    ) -> dict[str, Any]: ...


class SQLiteBudgetStore:
    """Local-dev atomic SQLite budget ledger (BEGIN IMMEDIATE + WAL)."""

    def __init__(self, db_path: Optional[Path] = None) -> None:
        self.db_path = Path(db_path) if db_path is not None else DEFAULT_BUDGET_DB_PATH
        self._lock = threading.Lock()
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(self.db_path), timeout=30.0, isolation_level=None)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA busy_timeout=30000;")
        return conn

    def _init_db(self) -> None:
        with self._lock, contextlib.closing(self._connect()) as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS budget_reservations (
                    reservation_id TEXT PRIMARY KEY,
                    date_utc TEXT NOT NULL,
                    dataset_id TEXT NOT NULL,
                    user_id TEXT NOT NULL,
                    purpose TEXT NOT NULL,
                    estimated_floor_bytes INTEGER NOT NULL,
                    reserved_bytes INTEGER NOT NULL,
                    confirmed_billed_bytes INTEGER,
                    job_id TEXT,
                    cached INTEGER NOT NULL DEFAULT 0,
                    status TEXT NOT NULL,
                    note TEXT,
                    created_at_utc TEXT NOT NULL,
                    updated_at_utc TEXT NOT NULL
                )
                """
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_budget_date_status ON budget_reservations(date_utc, status)"
            )

    @staticmethod
    def _sum_totals(conn: sqlite3.Connection, date_utc: str) -> tuple[int, int]:
        row = conn.execute(
            """
            SELECT
                COALESCE(SUM(CASE WHEN status = 'RECONCILED' THEN confirmed_billed_bytes ELSE 0 END), 0) AS confirmed,
                COALESCE(SUM(CASE WHEN status = 'RESERVED' THEN reserved_bytes ELSE 0 END), 0) AS reserved
            FROM budget_reservations
            WHERE date_utc = ?
            """,
            (date_utc,),
        ).fetchone()
        return int(row["confirmed"]), int(row["reserved"])

    def get_totals(self, date_utc: str) -> tuple[int, int]:
        with self._lock, contextlib.closing(self._connect()) as conn:
            return self._sum_totals(conn, date_utc)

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
        with self._lock, contextlib.closing(self._connect()) as conn:
            conn.execute("BEGIN IMMEDIATE")
            try:
                confirmed, reserved = self._sum_totals(conn, date_utc)
                available = daily_limit_bytes - (confirmed + reserved)
                if estimated_floor_bytes > available:
                    conn.execute("ROLLBACK")
                    return False, confirmed, reserved
                now = _utc_now_iso()
                conn.execute(
                    """
                    INSERT INTO budget_reservations (
                        reservation_id, date_utc, dataset_id, user_id, purpose,
                        estimated_floor_bytes, reserved_bytes, confirmed_billed_bytes,
                        status, created_at_utc, updated_at_utc
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, NULL, 'RESERVED', ?, ?)
                    """,
                    (
                        reservation_id,
                        date_utc,
                        dataset_id,
                        user_id,
                        purpose,
                        estimated_floor_bytes,
                        estimated_floor_bytes,
                        now,
                        now,
                    ),
                )
                conn.execute("COMMIT")
                return True, confirmed, reserved + estimated_floor_bytes
            except Exception:
                conn.execute("ROLLBACK")
                raise

    def reconcile_atomic(
        self,
        *,
        reservation_id: str,
        actual_billed_bytes: int,
        job_id: Optional[str],
        cached: bool,
    ) -> dict[str, Any]:
        with self._lock, contextlib.closing(self._connect()) as conn:
            conn.execute("BEGIN IMMEDIATE")
            try:
                row = conn.execute(
                    "SELECT * FROM budget_reservations WHERE reservation_id = ?",
                    (reservation_id,),
                ).fetchone()
                if row is None:
                    conn.execute("ROLLBACK")
                    raise KeyError(f"Unknown reservation_id: {reservation_id}")
                date_utc = str(row["date_utc"])
                orig_reserved = int(row["reserved_bytes"])
                if row["status"] != "RESERVED":
                    confirmed, reserved = self._sum_totals(conn, date_utc)
                    conn.execute("COMMIT")
                    return {
                        "date_utc": date_utc,
                        "status": str(row["status"]),
                        "duplicate_ignored": True,
                        "reserved_bytes": orig_reserved,
                        "confirmed_billed_bytes": int(row["confirmed_billed_bytes"] or 0),
                        "daily_confirmed": confirmed,
                        "daily_reserved": reserved,
                    }
                # Enforce non-negative billed bytes; 0 for cached queries
                effective_actual = 0 if cached else max(0, int(actual_billed_bytes))
                note = "cache_hit_zero_billed" if cached else "reconciled_from_bq_job_stats"
                conn.execute(
                    """
                    UPDATE budget_reservations
                    SET status = 'RECONCILED',
                        confirmed_billed_bytes = ?,
                        job_id = ?,
                        cached = ?,
                        note = ?,
                        updated_at_utc = ?
                    WHERE reservation_id = ?
                    """,
                    (effective_actual, job_id, 1 if cached else 0, note, _utc_now_iso(), reservation_id),
                )
                confirmed, reserved = self._sum_totals(conn, date_utc)
                conn.execute("COMMIT")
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
                conn.execute("ROLLBACK")
                raise

    def release_atomic(self, *, reservation_id: str, reason: str) -> dict[str, Any]:
        with self._lock, contextlib.closing(self._connect()) as conn:
            conn.execute("BEGIN IMMEDIATE")
            try:
                row = conn.execute(
                    "SELECT * FROM budget_reservations WHERE reservation_id = ?",
                    (reservation_id,),
                ).fetchone()
                if row is None:
                    conn.execute("ROLLBACK")
                    raise KeyError(f"Unknown reservation_id: {reservation_id}")
                date_utc = str(row["date_utc"])
                orig_reserved = int(row["reserved_bytes"])
                if row["status"] != "RESERVED":
                    confirmed, reserved = self._sum_totals(conn, date_utc)
                    conn.execute("COMMIT")
                    return {
                        "date_utc": date_utc,
                        "status": str(row["status"]),
                        "duplicate_ignored": True,
                        "reserved_bytes": orig_reserved,
                        "confirmed_billed_bytes": int(row["confirmed_billed_bytes"] or 0),
                        "daily_confirmed": confirmed,
                        "daily_reserved": reserved,
                    }
                conn.execute(
                    """
                    UPDATE budget_reservations
                    SET status = 'RELEASED',
                        confirmed_billed_bytes = 0,
                        note = ?,
                        updated_at_utc = ?
                    WHERE reservation_id = ?
                    """,
                    (reason, _utc_now_iso(), reservation_id),
                )
                confirmed, reserved = self._sum_totals(conn, date_utc)
                conn.execute("COMMIT")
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
                conn.execute("ROLLBACK")
                raise


class DailyBudgetGuard:
    """Shared daily BigQuery budget controller (default 10 GiB binary across all users & enterprises)."""

    def __init__(
        self,
        store: Optional[BudgetStoreProtocol] = None,
        *,
        daily_limit_bytes: int = DEFAULT_DAILY_BUDGET_BYTES,
        thresholds: Optional[BudgetThresholds] = None,
        today_fn: Callable[[], str] = _utc_today_str,
    ) -> None:
        if daily_limit_bytes < 1:
            raise ValueError("daily_limit_bytes must be >= 1.")
        self.store: BudgetStoreProtocol = store if store is not None else SQLiteBudgetStore()
        self.daily_limit_bytes = int(daily_limit_bytes)
        self.thresholds = thresholds or BudgetThresholds()
        self._today_fn = today_fn

    def _classify_state(self, used_bytes: int) -> tuple[BudgetState, float]:
        pct = round((used_bytes / self.daily_limit_bytes) * 100.0, 2)
        if pct >= self.thresholds.exhausted_pct:
            return "EXHAUSTED", pct
        if pct >= self.thresholds.high_usage_pct:
            return "HIGH_USAGE", pct
        if pct >= self.thresholds.warning_pct:
            return "WARNING", pct
        if pct >= self.thresholds.monitor_pct:
            return "MONITOR", pct
        return "NORMAL", pct

    def get_snapshot(self, date_utc: Optional[str] = None) -> dict[str, Any]:
        """Return current shared UTC-day usage snapshot with explicit overage reporting.

        Distinguishes confirmed billed usage from active reservations, resets at
        00:00 UTC (distinct from Google Cloud ``QueryUsagePerDay``, which resets
        at midnight Pacific Time), and surfaces any confirmed or committed daily
        overage above ``daily_limit_bytes``.
        """
        day = date_utc or self._today_fn()
        confirmed, reserved = self.store.get_totals(day)
        committed = confirmed + reserved
        remaining = max(0, self.daily_limit_bytes - committed)
        confirmed_overage = max(0, confirmed - self.daily_limit_bytes)
        committed_overage = max(0, committed - self.daily_limit_bytes)
        state, pct = self._classify_state(committed)
        return {
            "date_utc": day,
            "reset_timezone": DAILY_RESET_TIMEZONE,
            "reset_policy": DAILY_RESET_POLICY,
            "unit": "bytes (1 GiB = 1024^3 bytes)",
            "daily_limit_bytes": self.daily_limit_bytes,
            "confirmed_billed_bytes": confirmed,
            "active_reserved_bytes": reserved,
            "committed_bytes": committed,
            "remaining_available_bytes": remaining,
            "confirmed_overage_bytes": confirmed_overage,
            "committed_overage_bytes": committed_overage,
            "is_over_budget": committed > self.daily_limit_bytes,
            "usage_pct": pct,
            "budget_state": state,
        }

    def reserve(
        self,
        *,
        dataset_id: str,
        estimated_floor_bytes: int,
        user_id: str = "anonymous",
        purpose: str = "readonly_sql_execution",
        date_utc: Optional[str] = None,
    ) -> BudgetDecision:
        """Atomically reserve the Stage 1 minimum billed floor before query execution.

        Note: ``estimated_floor_bytes`` is a lower-bound floor, NOT a guaranteed upper bound
        on actual billing. Final ``job.total_bytes_billed`` must be reconciled afterward.
        """
        if estimated_floor_bytes < 0:
            raise ValueError("estimated_floor_bytes must be >= 0.")
        day = date_utc or self._today_fn()
        res_id = f"res-{day}-{uuid.uuid4().hex[:12]}"
        ok, confirmed, reserved = self.store.reserve_atomic(
            reservation_id=res_id,
            date_utc=day,
            daily_limit_bytes=self.daily_limit_bytes,
            dataset_id=dataset_id,
            user_id=user_id,
            estimated_floor_bytes=int(estimated_floor_bytes),
            purpose=purpose,
        )
        committed = confirmed + reserved
        remaining = max(0, self.daily_limit_bytes - committed)
        state, pct = self._classify_state(committed)
        if not ok:
            reason = "BUDGET_EXHAUSTED" if committed >= self.daily_limit_bytes else "INSUFFICIENT_BUDGET"
            msg = (
                "Daily analytics allowance exhausted; new queries are paused until 00:00 UTC reset."
                if reason == "BUDGET_EXHAUSTED"
                else (
                    f"Insufficient remaining daily budget ({remaining} B available, "
                    f"{estimated_floor_bytes} B minimum floor required)."
                )
            )
            return BudgetDecision(
                allowed=False,
                reason_code=reason,
                message=msg,
                reservation_id=None,
                budget_state=state,
                daily_limit_bytes=self.daily_limit_bytes,
                confirmed_billed_bytes=confirmed,
                active_reserved_bytes=reserved,
                remaining_available_bytes=remaining,
                requested_floor_bytes=int(estimated_floor_bytes),
                usage_pct=pct,
                date_utc=day,
            )
        return BudgetDecision(
            allowed=True,
            reason_code="RESERVED",
            message=f"Reserved {estimated_floor_bytes} B minimum billed floor (state={state}).",
            reservation_id=res_id,
            budget_state=state,
            daily_limit_bytes=self.daily_limit_bytes,
            confirmed_billed_bytes=confirmed,
            active_reserved_bytes=reserved,
            remaining_available_bytes=remaining,
            requested_floor_bytes=int(estimated_floor_bytes),
            usage_pct=pct,
            date_utc=day,
        )

    def reconcile(
        self,
        reservation_id: str,
        *,
        actual_billed_bytes: Optional[int],
        job_id: Optional[str] = None,
        cached: bool = False,
    ) -> ReconciliationResult:
        """Replace reservation with confirmed BigQuery ``total_bytes_billed`` (idempotent).

        Settles against the reservation's original ``date_utc``. If actual billing
        exceeds the original reservation, other active reservations remain intact
        and tracked; any resulting daily overage is reported via
        ``daily_confirmed_overage_bytes``, ``daily_committed_overage_bytes``, and
        ``is_daily_over_budget``.
        """
        actual_val = 0 if cached else int(actual_billed_bytes or 0)
        res = self.store.reconcile_atomic(
            reservation_id=reservation_id,
            actual_billed_bytes=actual_val,
            job_id=job_id,
            cached=cached,
        )
        orig_res = res["reserved_bytes"]
        confirmed_val = res["confirmed_billed_bytes"]
        released_delta = max(0, orig_res - confirmed_val)
        overage = max(0, confirmed_val - orig_res)
        daily_confirmed = res["daily_confirmed"]
        daily_reserved = res["daily_reserved"]
        committed = daily_confirmed + daily_reserved
        remaining = max(0, self.daily_limit_bytes - committed)
        daily_confirmed_overage = max(0, daily_confirmed - self.daily_limit_bytes)
        daily_committed_overage = max(0, committed - self.daily_limit_bytes)
        state, _ = self._classify_state(committed)
        return ReconciliationResult(
            reservation_id=reservation_id,
            date_utc=str(res["date_utc"]),
            status=res["status"],
            duplicate_ignored=bool(res["duplicate_ignored"]),
            reserved_bytes=orig_res,
            confirmed_billed_bytes=confirmed_val,
            released_delta_bytes=released_delta,
            overage_above_reservation_bytes=overage,
            daily_confirmed_billed_bytes=daily_confirmed,
            daily_active_reserved_bytes=daily_reserved,
            daily_confirmed_overage_bytes=daily_confirmed_overage,
            daily_committed_overage_bytes=daily_committed_overage,
            is_daily_over_budget=committed > self.daily_limit_bytes,
            remaining_available_bytes=remaining,
            budget_state=state,
        )

    def release(self, reservation_id: str, *, reason: str = "query_failed") -> ReconciliationResult:
        """Release a reservation after a failed or cancelled query (idempotent)."""
        res = self.store.release_atomic(reservation_id=reservation_id, reason=reason)
        daily_confirmed = res["daily_confirmed"]
        daily_reserved = res["daily_reserved"]
        committed = daily_confirmed + daily_reserved
        remaining = max(0, self.daily_limit_bytes - committed)
        daily_confirmed_overage = max(0, daily_confirmed - self.daily_limit_bytes)
        daily_committed_overage = max(0, committed - self.daily_limit_bytes)
        state, _ = self._classify_state(committed)
        return ReconciliationResult(
            reservation_id=reservation_id,
            date_utc=str(res["date_utc"]),
            status=res["status"],
            duplicate_ignored=bool(res["duplicate_ignored"]),
            reserved_bytes=res["reserved_bytes"],
            confirmed_billed_bytes=res["confirmed_billed_bytes"],
            released_delta_bytes=res["reserved_bytes"] if not res["duplicate_ignored"] else 0,
            overage_above_reservation_bytes=0,
            daily_confirmed_billed_bytes=daily_confirmed,
            daily_active_reserved_bytes=daily_reserved,
            daily_confirmed_overage_bytes=daily_confirmed_overage,
            daily_committed_overage_bytes=daily_committed_overage,
            is_daily_over_budget=committed > self.daily_limit_bytes,
            remaining_available_bytes=remaining,
            budget_state=state,
        )
