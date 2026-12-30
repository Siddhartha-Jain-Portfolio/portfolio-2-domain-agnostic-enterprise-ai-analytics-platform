-- Portfolio 2 — Project 6: Shared Cloud Persistence Schema (Supabase PostgreSQL)
-- Stage 5 M3/M4: Idempotent DDL for the 6 approved tables.
-- Metadata only — zero raw SQL text, customer PII, passwords, or API keys are ever stored here.
-- Connect hosted Streamlit via Supavisor Transaction Pooler (port 6543, up to 200 pooled connections).

CREATE TABLE IF NOT EXISTS budget_reservations (
    reservation_id TEXT PRIMARY KEY,
    date_utc TEXT NOT NULL,
    dataset_id TEXT NOT NULL,
    user_id TEXT NOT NULL,
    purpose TEXT NOT NULL,
    estimated_floor_bytes BIGINT NOT NULL CHECK (estimated_floor_bytes >= 0),
    reserved_bytes BIGINT NOT NULL CHECK (reserved_bytes >= 0),
    confirmed_billed_bytes BIGINT CHECK (confirmed_billed_bytes IS NULL OR confirmed_billed_bytes >= 0),
    job_id TEXT,
    cached BOOLEAN NOT NULL DEFAULT FALSE,
    status TEXT NOT NULL CHECK (status IN ('RESERVED', 'RECONCILED', 'RELEASED')),
    note TEXT,
    created_at_utc TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at_utc TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_budget_reservations_date_status
    ON budget_reservations (date_utc, status);

CREATE TABLE IF NOT EXISTS usage_events (
    event_id TEXT PRIMARY KEY,
    timestamp_utc TEXT NOT NULL,
    project_id TEXT NOT NULL,
    dataset_id TEXT NOT NULL,
    operation_type TEXT NOT NULL,
    purpose TEXT NOT NULL,
    job_id TEXT,
    total_bytes_processed BIGINT,
    total_bytes_billed BIGINT,
    estimated_cost_usd DOUBLE PRECISION,
    status TEXT NOT NULL,
    error_message TEXT,
    sync_status TEXT NOT NULL DEFAULT 'synced',
    retry_count INTEGER NOT NULL DEFAULT 0,
    last_error TEXT
);

CREATE INDEX IF NOT EXISTS idx_usage_events_ts_desc
    ON usage_events (timestamp_utc DESC);

CREATE INDEX IF NOT EXISTS idx_usage_events_op_ts
    ON usage_events (operation_type, timestamp_utc);

-- Single-row owner-configurable public usage controls (hard caps remain locked in code)
CREATE TABLE IF NOT EXISTS public_usage_settings (
    settings_id INTEGER PRIMARY KEY CHECK (settings_id = 1),
    public_live_queries_enabled BOOLEAN NOT NULL DEFAULT FALSE,
    max_live_questions_per_session INTEGER NOT NULL DEFAULT 10 CHECK (max_live_questions_per_session BETWEEN 1 AND 50),
    global_daily_question_limit INTEGER NOT NULL DEFAULT 0 CHECK (global_daily_question_limit BETWEEN 0 AND 500),
    global_daily_gemini_attempt_limit INTEGER NOT NULL DEFAULT 0 CHECK (global_daily_gemini_attempt_limit BETWEEN 0 AND 2000),
    query_cooldown_seconds INTEGER NOT NULL DEFAULT 10 CHECK (query_cooldown_seconds BETWEEN 5 AND 120),
    public_max_retries_per_call INTEGER NOT NULL DEFAULT 2 CHECK (public_max_retries_per_call BETWEEN 0 AND 2),
    rpm_soft_limit INTEGER NOT NULL DEFAULT 0 CHECK (rpm_soft_limit BETWEEN 0 AND 200),
    tpm_soft_limit INTEGER NOT NULL DEFAULT 0 CHECK (tpm_soft_limit BETWEEN 0 AND 500000),
    updated_at_utc TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_by_session_ref TEXT
);

CREATE TABLE IF NOT EXISTS public_settings_audit (
    audit_id BIGSERIAL PRIMARY KEY,
    timestamp_utc TEXT NOT NULL,
    setting_key TEXT NOT NULL,
    old_value TEXT,
    new_value TEXT,
    changed_by_session_ref TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_public_settings_audit_ts
    ON public_settings_audit (timestamp_utc DESC);

CREATE TABLE IF NOT EXISTS global_usage_counters (
    date_utc TEXT PRIMARY KEY,
    live_questions_submitted INTEGER NOT NULL DEFAULT 0 CHECK (live_questions_submitted >= 0),
    gemini_attempts INTEGER NOT NULL DEFAULT 0 CHECK (gemini_attempts >= 0),
    updated_at_utc TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- True rolling 60-second Gemini RPM/TPM sliding-window event log (replaces fixed minute buckets)
CREATE TABLE IF NOT EXISTS gemini_rate_events (
    event_id TEXT PRIMARY KEY,
    created_at_utc TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    estimated_tokens INTEGER NOT NULL CHECK (estimated_tokens >= 0),
    confirmed_tokens INTEGER CHECK (confirmed_tokens IS NULL OR confirmed_tokens >= 0),
    status TEXT NOT NULL CHECK (status IN ('RESERVED', 'RECONCILED', 'UNCERTAIN')),
    updated_at_utc TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_gemini_rate_events_created
    ON gemini_rate_events (created_at_utc DESC);

-- ============================================================================
-- SECURITY MODEL — Default-Deny RLS & Role Revocations (Server-Side Only)
-- ============================================================================
-- All six tables are accessed EXCLUSIVELY by the trusted server-side Streamlit
-- backend over the PostgreSQL DSN (Supavisor transaction pooler, port 6543).
-- That privileged server connection (e.g., dedicated DB role or table owner)
-- bypasses/satisfies RLS and performs atomic budget reservations, reconciliation,
-- usage logging, public-control reads/writes, and rolling RPM/TPM enforcement.
--
-- Public PostgREST / Data API roles (anon, authenticated) MUST have zero direct
-- access to any table or sequence. No permissive public RLS policies are created.

ALTER TABLE budget_reservations ENABLE ROW LEVEL SECURITY;
ALTER TABLE usage_events ENABLE ROW LEVEL SECURITY;
ALTER TABLE public_usage_settings ENABLE ROW LEVEL SECURITY;
ALTER TABLE public_settings_audit ENABLE ROW LEVEL SECURITY;
ALTER TABLE global_usage_counters ENABLE ROW LEVEL SECURITY;
ALTER TABLE gemini_rate_events ENABLE ROW LEVEL SECURITY;

REVOKE ALL ON TABLE budget_reservations FROM anon, authenticated;
REVOKE ALL ON TABLE usage_events FROM anon, authenticated;
REVOKE ALL ON TABLE public_usage_settings FROM anon, authenticated;
REVOKE ALL ON TABLE public_settings_audit FROM anon, authenticated;
REVOKE ALL ON TABLE global_usage_counters FROM anon, authenticated;
REVOKE ALL ON TABLE gemini_rate_events FROM anon, authenticated;
REVOKE ALL ON SEQUENCE public_settings_audit_audit_id_seq FROM anon, authenticated;
