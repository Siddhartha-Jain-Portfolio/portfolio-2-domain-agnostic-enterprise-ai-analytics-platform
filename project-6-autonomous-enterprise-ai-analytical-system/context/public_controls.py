"""Owner-configurable Public Usage Controls & True Rolling 60s Gemini Rate Limiter (Stage 5 M4).

Centralizes:
- Owner-editable operational settings (cached 20s, invalidated immediately on save, audit-logged).
- Atomic daily visitor-question counter (keyed by UTC calendar date).
- Atomic combined Gemini pre-call gate inside a single DB transaction:
    1. Daily Gemini attempt limit (``global_usage_counters``)
    2. True rolling 60-second RPM (``gemini_rate_events`` — NO fixed-minute buckets)
    3. True rolling 60-second TPM using conservative UTF-8 byte estimate + ``MAX_OUTPUT_TOKENS``
- Fail-closed blocking whenever the shared database is unavailable.

Hard architectural safety limits (100 MiB BigQuery cap, 10 GiB daily BigQuery budget,
read-only SQL checks, fail-closed guards) are intentionally NOT editable here.
"""

from __future__ import annotations

import contextlib
import math
import sqlite3
import threading
import time
import uuid
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Optional, Protocol

MAX_OUTPUT_TOKENS = 4096
TPM_FRAMING_OVERHEAD_TOKENS = 256
TPM_UTF8_BYTES_PER_TOKEN = 2.2
RATE_WINDOW_SECONDS = 60.0
SETTINGS_CACHE_TTL_SECONDS = 20.0
DEFAULT_CONTROLS_DB_PATH = Path(__file__).resolve().parents[1] / "runtime" / "public_controls_dev.sqlite"
CONTROLS_ADVISORY_LOCK_KEY = 600_001_002


def _utc_today_str() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _utc_now_epoch() -> float:
    return time.time()


class PublicControlError(RuntimeError):
    """Raised when a public usage control or rate limiter blocks a request (never retried)."""

    def __init__(self, reason_code: str, message: str) -> None:
        super().__init__(message)
        self.reason_code = reason_code
        self.user_message = message


def estimate_gemini_tokens(
    prompt_text: str,
    *,
    max_output_tokens: int = MAX_OUTPUT_TOKENS,
) -> int:
    """Conservative pre-call token reservation using UTF-8 bytes / 2.2 + framing + output/thinking cap."""
    utf8_len = len((prompt_text or "").encode("utf-8"))
    est_input = math.ceil(utf8_len / TPM_UTF8_BYTES_PER_TOKEN) + TPM_FRAMING_OVERHEAD_TOKENS
    return int(est_input + max(0, int(max_output_tokens)))


def extract_gemini_usage_tokens(response: Any) -> Optional[int]:
    """Safely extract combined input + output + thinking tokens from Gemini ``usage_metadata``."""
    meta = getattr(response, "usage_metadata", None)
    if meta is None:
        return None
    prompt_tok = getattr(meta, "prompt_token_count", None)
    cand_tok = getattr(meta, "candidates_token_count", None)
    thought_tok = getattr(meta, "thoughts_token_count", None)
    total_tok = getattr(meta, "total_token_count", None)
    vals = [v for v in (prompt_tok, cand_tok, thought_tok, total_tok) if isinstance(v, (int, float)) and v >= 0]
    if not vals:
        return None
    total_val = int(total_tok) if isinstance(total_tok, (int, float)) and total_tok >= 0 else 0
    parts_sum = (
        (int(prompt_tok) if isinstance(prompt_tok, (int, float)) and prompt_tok >= 0 else 0)
        + (int(cand_tok) if isinstance(cand_tok, (int, float)) and cand_tok >= 0 else 0)
        + (int(thought_tok) if isinstance(thought_tok, (int, float)) and thought_tok >= 0 else 0)
    )
    return max(total_val, parts_sum)


SETTINGS_BOUNDS: dict[str, tuple[int, int]] = {
    "max_live_questions_per_session": (1, 50),
    "global_daily_question_limit": (0, 500),
    "global_daily_gemini_attempt_limit": (0, 2000),
    "query_cooldown_seconds": (5, 120),
    "public_max_retries_per_call": (0, 2),
    "rpm_soft_limit": (0, 200),
    "tpm_soft_limit": (0, 500_000),
}


@dataclass(frozen=True)
class PublicUsageSettings:
    """Owner-configurable public operational settings (defaults safe-closed for live queries)."""

    public_live_queries_enabled: bool = False
    max_live_questions_per_session: int = 10
    global_daily_question_limit: int = 0
    global_daily_gemini_attempt_limit: int = 0
    query_cooldown_seconds: int = 10
    public_max_retries_per_call: int = 2
    rpm_soft_limit: int = 0
    tpm_soft_limit: int = 0
    updated_at_utc: Optional[str] = None
    updated_by_session_ref: Optional[str] = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


DEFAULT_PUBLIC_SETTINGS = PublicUsageSettings()


def validate_settings_updates(updates: dict[str, Any]) -> dict[str, Any]:
    """Validate types and strict safe bounds for owner-configurable public settings."""
    cleaned: dict[str, Any] = {}
    for key, val in updates.items():
        if key == "public_live_queries_enabled":
            if not isinstance(val, bool):
                raise ValueError(f"{key} must be a boolean.")
            cleaned[key] = val
            continue
        if key not in SETTINGS_BOUNDS:
            raise ValueError(f"Setting '{key}' is not editable via Public Usage Controls.")
        if isinstance(val, bool) or not isinstance(val, int):
            raise ValueError(f"{key} must be an integer.")
        lo, hi = SETTINGS_BOUNDS[key]
        if val < lo or val > hi:
            raise ValueError(f"{key} must be between {lo} and {hi} (got {val}).")
        cleaned[key] = val
    return cleaned


class PublicControlsStoreProtocol(Protocol):
    def get_settings(self) -> PublicUsageSettings: ...
    def save_settings_and_audit(
        self,
        cleaned_updates: dict[str, Any],
        *,
        session_ref: str,
        now_iso: str,
    ) -> list[dict[str, Any]]: ...
    def get_audit_log(self, limit: int = 50) -> list[dict[str, Any]]: ...
    def reserve_question(self, *, date_utc: str, daily_limit: int, now_iso: str) -> tuple[bool, int]: ...
    def reserve_gemini_attempt(
        self,
        *,
        event_id: str,
        date_utc: str,
        daily_attempt_limit: int,
        rpm_limit: int,
        tpm_limit: int,
        estimated_tokens: int,
        now_epoch: float,
        now_iso: str,
    ) -> tuple[bool, str, dict[str, int]]: ...
    def reconcile_gemini_attempt(
        self,
        *,
        event_id: str,
        confirmed_tokens: Optional[int],
        now_iso: str,
    ) -> str: ...
    def get_usage_snapshot(self, *, date_utc: str, now_epoch: float) -> dict[str, int]: ...


class SQLitePublicControlsStore:
    """Atomic local-dev SQLite store for public settings, audit log, daily counters & rolling RPM/TPM."""

    def __init__(self, db_path: Optional[Path] = None) -> None:
        self.db_path = Path(db_path) if db_path is not None else DEFAULT_CONTROLS_DB_PATH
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
                CREATE TABLE IF NOT EXISTS public_usage_settings (
                    settings_id INTEGER PRIMARY KEY CHECK (settings_id = 1),
                    public_live_queries_enabled INTEGER NOT NULL DEFAULT 0,
                    max_live_questions_per_session INTEGER NOT NULL DEFAULT 10,
                    global_daily_question_limit INTEGER NOT NULL DEFAULT 0,
                    global_daily_gemini_attempt_limit INTEGER NOT NULL DEFAULT 0,
                    query_cooldown_seconds INTEGER NOT NULL DEFAULT 10,
                    public_max_retries_per_call INTEGER NOT NULL DEFAULT 2,
                    rpm_soft_limit INTEGER NOT NULL DEFAULT 0,
                    tpm_soft_limit INTEGER NOT NULL DEFAULT 0,
                    updated_at_utc TEXT,
                    updated_by_session_ref TEXT
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS public_settings_audit (
                    audit_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp_utc TEXT NOT NULL,
                    setting_key TEXT NOT NULL,
                    old_value TEXT,
                    new_value TEXT,
                    changed_by_session_ref TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS global_usage_counters (
                    date_utc TEXT PRIMARY KEY,
                    live_questions_submitted INTEGER NOT NULL DEFAULT 0,
                    gemini_attempts INTEGER NOT NULL DEFAULT 0,
                    updated_at_utc TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS gemini_rate_events (
                    event_id TEXT PRIMARY KEY,
                    created_epoch REAL NOT NULL,
                    created_at_utc TEXT NOT NULL,
                    estimated_tokens INTEGER NOT NULL,
                    confirmed_tokens INTEGER,
                    status TEXT NOT NULL,
                    updated_at_utc TEXT NOT NULL
                )
                """
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_gemini_rate_epoch ON gemini_rate_events(created_epoch)"
            )

    @staticmethod
    def _row_to_settings(row: Optional[sqlite3.Row]) -> PublicUsageSettings:
        if row is None:
            return DEFAULT_PUBLIC_SETTINGS
        return PublicUsageSettings(
            public_live_queries_enabled=bool(row["public_live_queries_enabled"]),
            max_live_questions_per_session=int(row["max_live_questions_per_session"]),
            global_daily_question_limit=int(row["global_daily_question_limit"]),
            global_daily_gemini_attempt_limit=int(row["global_daily_gemini_attempt_limit"]),
            query_cooldown_seconds=int(row["query_cooldown_seconds"]),
            public_max_retries_per_call=int(row["public_max_retries_per_call"]),
            rpm_soft_limit=int(row["rpm_soft_limit"]),
            tpm_soft_limit=int(row["tpm_soft_limit"]),
            updated_at_utc=row["updated_at_utc"],
            updated_by_session_ref=row["updated_by_session_ref"],
        )

    def get_settings(self) -> PublicUsageSettings:
        with self._lock, contextlib.closing(self._connect()) as conn:
            row = conn.execute("SELECT * FROM public_usage_settings WHERE settings_id = 1").fetchone()
            return self._row_to_settings(row)

    def save_settings_and_audit(
        self,
        cleaned_updates: dict[str, Any],
        *,
        session_ref: str,
        now_iso: str,
    ) -> list[dict[str, Any]]:
        if not cleaned_updates:
            return []
        with self._lock, contextlib.closing(self._connect()) as conn:
            conn.execute("BEGIN IMMEDIATE")
            try:
                cur_row = conn.execute("SELECT * FROM public_usage_settings WHERE settings_id = 1").fetchone()
                cur = self._row_to_settings(cur_row)
                merged = cur.to_dict()
                changes: list[dict[str, Any]] = []
                for key, new_val in cleaned_updates.items():
                    old_val = merged.get(key)
                    if old_val != new_val:
                        merged[key] = new_val
                        changes.append(
                            {
                                "timestamp_utc": now_iso,
                                "setting_key": key,
                                "old_value": str(old_val),
                                "new_value": str(new_val),
                                "changed_by_session_ref": session_ref,
                            }
                        )
                conn.execute(
                    """
                    INSERT INTO public_usage_settings (
                        settings_id, public_live_queries_enabled, max_live_questions_per_session,
                        global_daily_question_limit, global_daily_gemini_attempt_limit,
                        query_cooldown_seconds, public_max_retries_per_call,
                        rpm_soft_limit, tpm_soft_limit, updated_at_utc, updated_by_session_ref
                    ) VALUES (1, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(settings_id) DO UPDATE SET
                        public_live_queries_enabled = excluded.public_live_queries_enabled,
                        max_live_questions_per_session = excluded.max_live_questions_per_session,
                        global_daily_question_limit = excluded.global_daily_question_limit,
                        global_daily_gemini_attempt_limit = excluded.global_daily_gemini_attempt_limit,
                        query_cooldown_seconds = excluded.query_cooldown_seconds,
                        public_max_retries_per_call = excluded.public_max_retries_per_call,
                        rpm_soft_limit = excluded.rpm_soft_limit,
                        tpm_soft_limit = excluded.tpm_soft_limit,
                        updated_at_utc = excluded.updated_at_utc,
                        updated_by_session_ref = excluded.updated_by_session_ref
                    """,
                    (
                        1 if merged["public_live_queries_enabled"] else 0,
                        int(merged["max_live_questions_per_session"]),
                        int(merged["global_daily_question_limit"]),
                        int(merged["global_daily_gemini_attempt_limit"]),
                        int(merged["query_cooldown_seconds"]),
                        int(merged["public_max_retries_per_call"]),
                        int(merged["rpm_soft_limit"]),
                        int(merged["tpm_soft_limit"]),
                        now_iso,
                        session_ref,
                    ),
                )
                for ch in changes:
                    conn.execute(
                        """
                        INSERT INTO public_settings_audit (
                            timestamp_utc, setting_key, old_value, new_value, changed_by_session_ref
                        ) VALUES (?, ?, ?, ?, ?)
                        """,
                        (
                            ch["timestamp_utc"],
                            ch["setting_key"],
                            ch["old_value"],
                            ch["new_value"],
                            ch["changed_by_session_ref"],
                        ),
                    )
                conn.execute("COMMIT")
                return changes
            except Exception:
                conn.execute("ROLLBACK")
                raise

    def get_audit_log(self, limit: int = 50) -> list[dict[str, Any]]:
        with self._lock, contextlib.closing(self._connect()) as conn:
            rows = conn.execute(
                "SELECT timestamp_utc, setting_key, old_value, new_value, changed_by_session_ref "
                "FROM public_settings_audit ORDER BY audit_id DESC LIMIT ?",
                (int(limit),),
            ).fetchall()
            return [dict(r) for r in rows]

    def reserve_question(self, *, date_utc: str, daily_limit: int, now_iso: str) -> tuple[bool, int]:
        with self._lock, contextlib.closing(self._connect()) as conn:
            conn.execute("BEGIN IMMEDIATE")
            try:
                conn.execute(
                    "INSERT OR IGNORE INTO global_usage_counters (date_utc, live_questions_submitted, gemini_attempts, updated_at_utc) VALUES (?, 0, 0, ?)",
                    (date_utc, now_iso),
                )
                row = conn.execute(
                    "SELECT live_questions_submitted FROM global_usage_counters WHERE date_utc = ?",
                    (date_utc,),
                ).fetchone()
                current = int(row["live_questions_submitted"])
                if current >= int(daily_limit):
                    conn.execute("ROLLBACK")
                    return False, current
                conn.execute(
                    "UPDATE global_usage_counters SET live_questions_submitted = live_questions_submitted + 1, updated_at_utc = ? WHERE date_utc = ?",
                    (now_iso, date_utc),
                )
                conn.execute("COMMIT")
                return True, current + 1
            except Exception:
                conn.execute("ROLLBACK")
                raise

    def reserve_gemini_attempt(
        self,
        *,
        event_id: str,
        date_utc: str,
        daily_attempt_limit: int,
        rpm_limit: int,
        tpm_limit: int,
        estimated_tokens: int,
        now_epoch: float,
        now_iso: str,
    ) -> tuple[bool, str, dict[str, int]]:
        cutoff = float(now_epoch) - RATE_WINDOW_SECONDS
        with self._lock, contextlib.closing(self._connect()) as conn:
            conn.execute("BEGIN IMMEDIATE")
            try:
                conn.execute("DELETE FROM gemini_rate_events WHERE created_epoch <= ?", (cutoff,))
                conn.execute(
                    "INSERT OR IGNORE INTO global_usage_counters (date_utc, live_questions_submitted, gemini_attempts, updated_at_utc) VALUES (?, 0, 0, ?)",
                    (date_utc, now_iso),
                )
                d_row = conn.execute(
                    "SELECT gemini_attempts FROM global_usage_counters WHERE date_utc = ?",
                    (date_utc,),
                ).fetchone()
                daily_attempts = int(d_row["gemini_attempts"])
                r_row = conn.execute(
                    """
                    SELECT COUNT(*) AS rpm,
                           COALESCE(SUM(CASE WHEN status = 'RECONCILED' THEN confirmed_tokens ELSE estimated_tokens END), 0) AS tpm
                    FROM gemini_rate_events
                    WHERE created_epoch > ?
                    """,
                    (cutoff,),
                ).fetchone()
                rolling_rpm = int(r_row["rpm"])
                rolling_tpm = int(r_row["tpm"])
                stats = {
                    "daily_attempts": daily_attempts,
                    "rolling_rpm": rolling_rpm,
                    "rolling_tpm": rolling_tpm,
                    "estimated_tokens": int(estimated_tokens),
                }
                if daily_attempts + 1 > int(daily_attempt_limit):
                    conn.execute("ROLLBACK")
                    return False, "DAILY_GEMINI_LIMIT_REACHED", stats
                if rolling_rpm + 1 > int(rpm_limit):
                    conn.execute("ROLLBACK")
                    return False, "RPM_LIMIT_REACHED", stats
                if rolling_tpm + int(estimated_tokens) > int(tpm_limit):
                    conn.execute("ROLLBACK")
                    return False, "TPM_LIMIT_REACHED", stats
                conn.execute(
                    """
                    INSERT INTO gemini_rate_events (
                        event_id, created_epoch, created_at_utc, estimated_tokens,
                        confirmed_tokens, status, updated_at_utc
                    ) VALUES (?, ?, ?, ?, NULL, 'RESERVED', ?)
                    """,
                    (event_id, float(now_epoch), now_iso, int(estimated_tokens), now_iso),
                )
                conn.execute(
                    "UPDATE global_usage_counters SET gemini_attempts = gemini_attempts + 1, updated_at_utc = ? WHERE date_utc = ?",
                    (now_iso, date_utc),
                )
                conn.execute("COMMIT")
                stats["daily_attempts"] = daily_attempts + 1
                stats["rolling_rpm"] = rolling_rpm + 1
                stats["rolling_tpm"] = rolling_tpm + int(estimated_tokens)
                return True, "ALLOWED", stats
            except Exception:
                conn.execute("ROLLBACK")
                raise

    def reconcile_gemini_attempt(
        self,
        *,
        event_id: str,
        confirmed_tokens: Optional[int],
        now_iso: str,
    ) -> str:
        new_status = "RECONCILED" if confirmed_tokens is not None else "UNCERTAIN"
        val = int(confirmed_tokens) if confirmed_tokens is not None else None
        with self._lock, contextlib.closing(self._connect()) as conn:
            conn.execute("BEGIN IMMEDIATE")
            try:
                conn.execute(
                    "UPDATE gemini_rate_events SET status = ?, confirmed_tokens = ?, updated_at_utc = ? WHERE event_id = ?",
                    (new_status, val, now_iso, event_id),
                )
                conn.execute("COMMIT")
                return new_status
            except Exception:
                conn.execute("ROLLBACK")
                raise

    def get_usage_snapshot(self, *, date_utc: str, now_epoch: float) -> dict[str, int]:
        cutoff = float(now_epoch) - RATE_WINDOW_SECONDS
        with self._lock, contextlib.closing(self._connect()) as conn:
            d_row = conn.execute(
                "SELECT live_questions_submitted, gemini_attempts FROM global_usage_counters WHERE date_utc = ?",
                (date_utc,),
            ).fetchone()
            r_row = conn.execute(
                """
                SELECT COUNT(*) AS rpm,
                       COALESCE(SUM(CASE WHEN status = 'RECONCILED' THEN confirmed_tokens ELSE estimated_tokens END), 0) AS tpm
                FROM gemini_rate_events
                WHERE created_epoch > ?
                """,
                (cutoff,),
            ).fetchone()
            return {
                "live_questions_today": int(d_row["live_questions_submitted"]) if d_row else 0,
                "gemini_attempts_today": int(d_row["gemini_attempts"]) if d_row else 0,
                "rolling_rpm": int(r_row["rpm"]) if r_row else 0,
                "rolling_tpm": int(r_row["tpm"]) if r_row else 0,
            }


class SupabasePublicControlsStore:
    """Atomic PostgreSQL store (pg_advisory_xact_lock) for hosted multi-instance controls."""

    def __init__(self, dsn: str, *, connect_fn: Optional[Callable[[str], Any]] = None) -> None:
        from connections.cloud_budget_store import default_pg_connect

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
    def _row_to_settings(row: Any) -> PublicUsageSettings:
        if row is None:
            return DEFAULT_PUBLIC_SETTINGS
        return PublicUsageSettings(
            public_live_queries_enabled=bool(row[0]),
            max_live_questions_per_session=int(row[1]),
            global_daily_question_limit=int(row[2]),
            global_daily_gemini_attempt_limit=int(row[3]),
            query_cooldown_seconds=int(row[4]),
            public_max_retries_per_call=int(row[5]),
            rpm_soft_limit=int(row[6]),
            tpm_soft_limit=int(row[7]),
            updated_at_utc=str(row[8]) if row[8] is not None else None,
            updated_by_session_ref=str(row[9]) if row[9] is not None else None,
        )

    def get_settings(self) -> PublicUsageSettings:
        with self._connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT public_live_queries_enabled, max_live_questions_per_session,
                           global_daily_question_limit, global_daily_gemini_attempt_limit,
                           query_cooldown_seconds, public_max_retries_per_call,
                           rpm_soft_limit, tpm_soft_limit, updated_at_utc, updated_by_session_ref
                    FROM public_usage_settings WHERE settings_id = 1
                    """
                )
                row = cur.fetchone()
            conn.commit()
            return self._row_to_settings(row)

    def save_settings_and_audit(
        self,
        cleaned_updates: dict[str, Any],
        *,
        session_ref: str,
        now_iso: str,
    ) -> list[dict[str, Any]]:
        if not cleaned_updates:
            return []
        with self._connection() as conn:
            try:
                with conn.cursor() as cur:
                    cur.execute("SELECT pg_advisory_xact_lock(%s)", (CONTROLS_ADVISORY_LOCK_KEY,))
                    cur.execute(
                        """
                        SELECT public_live_queries_enabled, max_live_questions_per_session,
                               global_daily_question_limit, global_daily_gemini_attempt_limit,
                               query_cooldown_seconds, public_max_retries_per_call,
                               rpm_soft_limit, tpm_soft_limit, updated_at_utc, updated_by_session_ref
                        FROM public_usage_settings WHERE settings_id = 1
                        FOR UPDATE
                        """
                    )
                    cur_settings = self._row_to_settings(cur.fetchone())
                    merged = cur_settings.to_dict()
                    changes: list[dict[str, Any]] = []
                    for key, new_val in cleaned_updates.items():
                        old_val = merged.get(key)
                        if old_val != new_val:
                            merged[key] = new_val
                            changes.append(
                                {
                                    "timestamp_utc": now_iso,
                                    "setting_key": key,
                                    "old_value": str(old_val),
                                    "new_value": str(new_val),
                                    "changed_by_session_ref": session_ref,
                                }
                            )
                    cur.execute(
                        """
                        INSERT INTO public_usage_settings (
                            settings_id, public_live_queries_enabled, max_live_questions_per_session,
                            global_daily_question_limit, global_daily_gemini_attempt_limit,
                            query_cooldown_seconds, public_max_retries_per_call,
                            rpm_soft_limit, tpm_soft_limit, updated_at_utc, updated_by_session_ref
                        ) VALUES (1, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                        ON CONFLICT (settings_id) DO UPDATE SET
                            public_live_queries_enabled = EXCLUDED.public_live_queries_enabled,
                            max_live_questions_per_session = EXCLUDED.max_live_questions_per_session,
                            global_daily_question_limit = EXCLUDED.global_daily_question_limit,
                            global_daily_gemini_attempt_limit = EXCLUDED.global_daily_gemini_attempt_limit,
                            query_cooldown_seconds = EXCLUDED.query_cooldown_seconds,
                            public_max_retries_per_call = EXCLUDED.public_max_retries_per_call,
                            rpm_soft_limit = EXCLUDED.rpm_soft_limit,
                            tpm_soft_limit = EXCLUDED.tpm_soft_limit,
                            updated_at_utc = EXCLUDED.updated_at_utc,
                            updated_by_session_ref = EXCLUDED.updated_by_session_ref
                        """,
                        (
                            bool(merged["public_live_queries_enabled"]),
                            int(merged["max_live_questions_per_session"]),
                            int(merged["global_daily_question_limit"]),
                            int(merged["global_daily_gemini_attempt_limit"]),
                            int(merged["query_cooldown_seconds"]),
                            int(merged["public_max_retries_per_call"]),
                            int(merged["rpm_soft_limit"]),
                            int(merged["tpm_soft_limit"]),
                            now_iso,
                            session_ref,
                        ),
                    )
                    for ch in changes:
                        cur.execute(
                            """
                            INSERT INTO public_settings_audit (
                                timestamp_utc, setting_key, old_value, new_value, changed_by_session_ref
                            ) VALUES (%s, %s, %s, %s, %s)
                            """,
                            (
                                ch["timestamp_utc"],
                                ch["setting_key"],
                                ch["old_value"],
                                ch["new_value"],
                                ch["changed_by_session_ref"],
                            ),
                        )
                conn.commit()
                return changes
            except Exception:
                conn.rollback()
                raise

    def get_audit_log(self, limit: int = 50) -> list[dict[str, Any]]:
        cols = ["timestamp_utc", "setting_key", "old_value", "new_value", "changed_by_session_ref"]
        with self._connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    f"SELECT {', '.join(cols)} FROM public_settings_audit ORDER BY audit_id DESC LIMIT %s",
                    (int(limit),),
                )
                rows = cur.fetchall() or []
            conn.commit()
        return [dict(zip(cols, r)) for r in rows]

    def reserve_question(self, *, date_utc: str, daily_limit: int, now_iso: str) -> tuple[bool, int]:
        with self._connection() as conn:
            try:
                with conn.cursor() as cur:
                    cur.execute("SELECT pg_advisory_xact_lock(%s)", (CONTROLS_ADVISORY_LOCK_KEY,))
                    cur.execute(
                        "INSERT INTO global_usage_counters (date_utc, live_questions_submitted, gemini_attempts, updated_at_utc) VALUES (%s, 0, 0, %s) ON CONFLICT (date_utc) DO NOTHING",
                        (date_utc, now_iso),
                    )
                    cur.execute(
                        "SELECT live_questions_submitted FROM global_usage_counters WHERE date_utc = %s FOR UPDATE",
                        (date_utc,),
                    )
                    current = int((cur.fetchone() or (0,))[0])
                    if current >= int(daily_limit):
                        conn.rollback()
                        return False, current
                    cur.execute(
                        "UPDATE global_usage_counters SET live_questions_submitted = live_questions_submitted + 1, updated_at_utc = %s WHERE date_utc = %s",
                        (now_iso, date_utc),
                    )
                conn.commit()
                return True, current + 1
            except Exception:
                conn.rollback()
                raise

    def reserve_gemini_attempt(
        self,
        *,
        event_id: str,
        date_utc: str,
        daily_attempt_limit: int,
        rpm_limit: int,
        tpm_limit: int,
        estimated_tokens: int,
        now_epoch: float,
        now_iso: str,
    ) -> tuple[bool, str, dict[str, int]]:
        """Atomic combined check using PostgreSQL server clock ``NOW()`` for the rolling 60s window."""
        del now_epoch, now_iso  # Authoritative server time comes from PostgreSQL NOW()
        with self._connection() as conn:
            try:
                with conn.cursor() as cur:
                    cur.execute("SELECT pg_advisory_xact_lock(%s)", (CONTROLS_ADVISORY_LOCK_KEY,))
                    cur.execute("DELETE FROM gemini_rate_events WHERE created_at_utc <= NOW() - INTERVAL '60 seconds'")
                    cur.execute(
                        "INSERT INTO global_usage_counters (date_utc, live_questions_submitted, gemini_attempts, updated_at_utc) VALUES (%s, 0, 0, NOW()) ON CONFLICT (date_utc) DO NOTHING",
                        (date_utc,),
                    )
                    cur.execute(
                        "SELECT gemini_attempts FROM global_usage_counters WHERE date_utc = %s FOR UPDATE",
                        (date_utc,),
                    )
                    daily_attempts = int((cur.fetchone() or (0,))[0])
                    cur.execute(
                        """
                        SELECT COUNT(*),
                               COALESCE(SUM(CASE WHEN status = 'RECONCILED' THEN confirmed_tokens ELSE estimated_tokens END), 0)
                        FROM gemini_rate_events
                        WHERE created_at_utc > NOW() - INTERVAL '60 seconds'
                        """
                    )
                    r_row = cur.fetchone() or (0, 0)
                    rolling_rpm, rolling_tpm = int(r_row[0] or 0), int(r_row[1] or 0)
                    stats = {
                        "daily_attempts": daily_attempts,
                        "rolling_rpm": rolling_rpm,
                        "rolling_tpm": rolling_tpm,
                        "estimated_tokens": int(estimated_tokens),
                    }
                    if daily_attempts + 1 > int(daily_attempt_limit):
                        conn.rollback()
                        return False, "DAILY_GEMINI_LIMIT_REACHED", stats
                    if rolling_rpm + 1 > int(rpm_limit):
                        conn.rollback()
                        return False, "RPM_LIMIT_REACHED", stats
                    if rolling_tpm + int(estimated_tokens) > int(tpm_limit):
                        conn.rollback()
                        return False, "TPM_LIMIT_REACHED", stats
                    cur.execute(
                        """
                        INSERT INTO gemini_rate_events (
                            event_id, created_at_utc, estimated_tokens, confirmed_tokens, status, updated_at_utc
                        ) VALUES (%s, NOW(), %s, NULL, 'RESERVED', NOW())
                        """,
                        (event_id, int(estimated_tokens)),
                    )
                    cur.execute(
                        "UPDATE global_usage_counters SET gemini_attempts = gemini_attempts + 1, updated_at_utc = NOW() WHERE date_utc = %s",
                        (date_utc,),
                    )
                conn.commit()
                stats["daily_attempts"] = daily_attempts + 1
                stats["rolling_rpm"] = rolling_rpm + 1
                stats["rolling_tpm"] = rolling_tpm + int(estimated_tokens)
                return True, "ALLOWED", stats
            except Exception:
                conn.rollback()
                raise

    def reconcile_gemini_attempt(
        self,
        *,
        event_id: str,
        confirmed_tokens: Optional[int],
        now_iso: str,
    ) -> str:
        del now_iso  # Authoritative server time comes from PostgreSQL NOW()
        new_status = "RECONCILED" if confirmed_tokens is not None else "UNCERTAIN"
        val = int(confirmed_tokens) if confirmed_tokens is not None else None
        with self._connection() as conn:
            try:
                with conn.cursor() as cur:
                    cur.execute(
                        "UPDATE gemini_rate_events SET status = %s, confirmed_tokens = %s, updated_at_utc = NOW() WHERE event_id = %s",
                        (new_status, val, event_id),
                    )
                conn.commit()
                return new_status
            except Exception:
                conn.rollback()
                raise

    def get_usage_snapshot(self, *, date_utc: str, now_epoch: float) -> dict[str, int]:
        del now_epoch  # Authoritative server time comes from PostgreSQL NOW()
        with self._connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT live_questions_submitted, gemini_attempts FROM global_usage_counters WHERE date_utc = %s",
                    (date_utc,),
                )
                d_row = cur.fetchone()
                cur.execute(
                    """
                    SELECT COUNT(*),
                           COALESCE(SUM(CASE WHEN status = 'RECONCILED' THEN confirmed_tokens ELSE estimated_tokens END), 0)
                    FROM gemini_rate_events
                    WHERE created_at_utc > NOW() - INTERVAL '60 seconds'
                    """
                )
                r_row = cur.fetchone() or (0, 0)
            conn.commit()
            return {
                "live_questions_today": int(d_row[0]) if d_row else 0,
                "gemini_attempts_today": int(d_row[1]) if d_row else 0,
                "rolling_rpm": int(r_row[0] or 0),
                "rolling_tpm": int(r_row[1] or 0),
            }


class PublicControlsManager:
    """High-level manager adding 20s settings cache, admin auth checks, and fail-closed guards."""

    def __init__(
        self,
        store: Optional[PublicControlsStoreProtocol] = None,
        *,
        cache_ttl_seconds: float = SETTINGS_CACHE_TTL_SECONDS,
        today_fn: Callable[[], str] = _utc_today_str,
        now_epoch_fn: Callable[[], float] = _utc_now_epoch,
        now_iso_fn: Callable[[], str] = _utc_now_iso,
    ) -> None:
        self.store: PublicControlsStoreProtocol = store if store is not None else SQLitePublicControlsStore()
        self.cache_ttl_seconds = max(0.0, float(cache_ttl_seconds))
        self._today_fn = today_fn
        self._now_epoch_fn = now_epoch_fn
        self._now_iso_fn = now_iso_fn
        self._cache_lock = threading.Lock()
        self._cached_settings: Optional[PublicUsageSettings] = None
        self._cache_expires_at: float = 0.0

    def invalidate_cache(self) -> None:
        with self._cache_lock:
            self._cached_settings = None
            self._cache_expires_at = 0.0

    def get_settings(self, *, force_refresh: bool = False) -> PublicUsageSettings:
        """Return cached settings (20s TTL); falls back safely to defaults on storage error."""
        now_mono = time.monotonic()
        if not force_refresh and self.cache_ttl_seconds > 0:
            with self._cache_lock:
                if self._cached_settings is not None and now_mono < self._cache_expires_at:
                    return self._cached_settings
        try:
            fresh = self.store.get_settings()
        except Exception:  # noqa: BLE001
            # Safe conservative defaults (public_live_queries_enabled=False, limits=0)
            return DEFAULT_PUBLIC_SETTINGS
        if self.cache_ttl_seconds > 0:
            with self._cache_lock:
                self._cached_settings = fresh
                self._cache_expires_at = now_mono + self.cache_ttl_seconds
        return fresh

    def update_settings(
        self,
        *,
        admin_token: Optional[str],
        admin_auth: Any,
        updates: dict[str, Any],
        session_ref: str = "admin",
    ) -> list[dict[str, Any]]:
        """Validate auth + bounds, save atomically with audit rows, and invalidate cache."""
        if admin_auth is None:
            raise PermissionError("AdminSessionManager is not configured.")
        admin_auth.require_valid_token(admin_token)
        cleaned = validate_settings_updates(updates)
        changes = self.store.save_settings_and_audit(
            cleaned,
            session_ref=str(session_ref or "admin")[:64],
            now_iso=self._now_iso_fn(),
        )
        self.invalidate_cache()
        return changes

    def get_audit_log(self, *, admin_token: Optional[str], admin_auth: Any, limit: int = 50) -> list[dict[str, Any]]:
        if admin_auth is None:
            raise PermissionError("AdminSessionManager is not configured.")
        admin_auth.require_valid_token(admin_token)
        return self.store.get_audit_log(limit=limit)

    def reserve_public_question(self) -> tuple[bool, str]:
        """Check enabled flag + global daily question limit atomically (fail-closed)."""
        settings = self.get_settings()
        if not settings.public_live_queries_enabled:
            return False, "Public live queries are currently paused by the administrator."
        try:
            allowed, _cnt = self.store.reserve_question(
                date_utc=self._today_fn(),
                daily_limit=settings.global_daily_question_limit,
                now_iso=self._now_iso_fn(),
            )
        except Exception as exc:  # noqa: BLE001
            return False, f"Usage control check failed safely; query paused ({exc})."
        if not allowed:
            return False, "The daily shared live-question limit has been reached. Please try again after 00:00 UTC."
        return True, "ALLOWED"

    def reserve_gemini_attempt(self, *, prompt_text: str) -> str:
        """Atomically enforce daily Gemini limit + rolling 60s RPM + TPM (fail-closed).

        Returns ``event_id`` to reconcile after the HTTP call completes.
        Raises ``PublicControlError`` if blocked or if shared storage is unreachable.
        """
        settings = self.get_settings()
        est_tokens = estimate_gemini_tokens(prompt_text, max_output_tokens=MAX_OUTPUT_TOKENS)
        event_id = f"gem-{uuid.uuid4().hex}"
        try:
            allowed, code, _stats = self.store.reserve_gemini_attempt(
                event_id=event_id,
                date_utc=self._today_fn(),
                daily_attempt_limit=settings.global_daily_gemini_attempt_limit,
                rpm_limit=settings.rpm_soft_limit,
                tpm_limit=settings.tpm_soft_limit,
                estimated_tokens=est_tokens,
                now_epoch=self._now_epoch_fn(),
                now_iso=self._now_iso_fn(),
            )
        except Exception as exc:  # noqa: BLE001
            raise PublicControlError(
                "RATE_LIMITER_UNAVAILABLE",
                f"Gemini usage guard unavailable; request blocked safely ({exc}).",
            ) from exc
        if not allowed:
            msg_map = {
                "DAILY_GEMINI_LIMIT_REACHED": "The daily AI request allowance has been reached. Please try again later.",
                "RPM_LIMIT_REACHED": "The AI service is momentarily busy (per-minute limit). Please wait a moment and try again.",
                "TPM_LIMIT_REACHED": "The AI service is momentarily busy (token limit). Please wait a moment and try again.",
            }
            raise PublicControlError(code, msg_map.get(code, "Request blocked by usage controls."))
        return event_id

    def reconcile_gemini_attempt(self, event_id: str, *, confirmed_tokens: Optional[int]) -> str:
        """Replace estimated token reservation with actual usage_metadata tokens (or keep UNCERTAIN)."""
        try:
            return self.store.reconcile_gemini_attempt(
                event_id=event_id,
                confirmed_tokens=confirmed_tokens,
                now_iso=self._now_iso_fn(),
            )
        except Exception:  # noqa: BLE001
            return "UNCERTAIN"

    def get_status_snapshot(self) -> dict[str, Any]:
        settings = self.get_settings()
        usage = self.store.get_usage_snapshot(
            date_utc=self._today_fn(),
            now_epoch=self._now_epoch_fn(),
        )
        return {
            "date_utc": self._today_fn(),
            "settings": settings.to_dict(),
            "usage": usage,
            "locked_safeguards": {
                "max_bytes_billed_bytes": 100 * 1024 * 1024,
                "daily_bigquery_budget_bytes": 10 * 1024 ** 3,
                "max_output_tokens": MAX_OUTPUT_TOKENS,
                "read_only_sql_enforced": True,
                "fail_closed": True,
            },
        }
