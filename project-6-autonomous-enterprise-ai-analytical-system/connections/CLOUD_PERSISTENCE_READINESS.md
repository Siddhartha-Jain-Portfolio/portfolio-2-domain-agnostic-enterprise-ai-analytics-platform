# Cloud-Persistence Readiness — Shared Daily Budget Storage Contract

**Status:** Architectural readiness specification only. **No cloud database has been provisioned, no paid infrastructure has been activated, and no deployment has occurred.**

---

## 1. Existing Storage Boundary (`BudgetStoreProtocol`)

Implemented in [daily_budget_guard.py](file:///c:/Users/siddh/OneDrive/Desktop/Project%206%20AI%20Model%20Documents/05%20Project_6/connections/daily_budget_guard.py).  
`DailyBudgetGuard` depends solely on `BudgetStoreProtocol`, allowing a future Stage 5 cloud-backed store to plug in without changing `DailyBudgetGuard`, `BigQueryClient`, `P1–P5`, or the Admin Usage dashboard.

### Required Adapter Methods (4)

| Method | Responsibility |
|---|---|
| `get_totals(date_utc: str) -> tuple[int, int]` | Return `(confirmed_billed_bytes, active_reserved_bytes)` for the specified UTC calendar day (`YYYY-MM-DD`). |
| `reserve_atomic(...) -> tuple[bool, int, int]` | Atomically check `confirmed + reserved + estimated_floor_bytes <= daily_limit_bytes`; if allowed, record `status='RESERVED'` and return `(True, confirmed, new_reserved)`. Otherwise make no write and return `(False, confirmed, reserved)`. |
| `reconcile_atomic(...) -> dict[str, Any]` | Atomically transition `RESERVED → RECONCILED` with `actual_billed_bytes` (or `0` when `cached=True`) against the **reservation's original `date_utc`**. Must be idempotent: duplicate calls return `duplicate_ignored=True` without altering totals. |
| `release_atomic(...) -> dict[str, Any]` | Atomically transition `RESERVED → RELEASED` with `confirmed_billed_bytes=0` when execution fails or is cancelled. Must be idempotent and never release an already-reconciled reservation. |

---

## 2. Local Development Adapter vs. Multi-Instance Cloud Requirement

| Aspect | Current Local Adapter (`SQLiteBudgetStore`) | Required Future Cloud Adapter (Stage 5) |
|---|---|---|
| **Scope** | Local single-host development & offline tests **ONLY** | Multi-container / multi-instance hosted cloud (e.g., Streamlit Community Cloud) |
| **Persistence** | Local file `runtime/daily_budget_dev.sqlite` (`WAL` + `BEGIN IMMEDIATE` + `threading.Lock`) | Managed transactional store (e.g., Cloud SQL Postgres, Firestore transaction, or Supabase Postgres) |
| **Failure Mode on Hosted Cloud** | Ephemeral filesystem resets on restart and is **not** shared across instances — **NOT** production-ready for cloud | Durable shared ledger consistent across all active app containers |
| **Atomicity** | Single-host SQLite `BEGIN IMMEDIATE` write lock | Conditional transaction / `SELECT ... FOR UPDATE` / serializable isolation |
| **Idempotency** | `status != 'RESERVED'` guard returns `duplicate_ignored=True` | Same server-side state-transition guard keyed by `reservation_id` |
| **Daily Reset Key** | UTC calendar date (`YYYY-MM-DD`, `00:00 UTC`) | Same UTC calendar date (`YYYY-MM-DD`, `00:00 UTC`), distinct from GCP `QueryUsagePerDay` (Pacific Time) |
| **Cross-Midnight Settlement** | Reads `date_utc` from stored reservation row | Must settle against stored reservation `date_utc`, never wall-clock today |
| **Overage Recording** | Stores full `actual_billed_bytes`; reports overage above limit | Same: never truncate actual billed usage at `daily_limit_bytes` |
| **Privacy / Metadata Only** | Zero raw SQL, zero customer rows, zero API keys | Same strict metadata-only schema (`reservation_id`, `date_utc`, `dataset_id`, `user_id`, byte counts, `job_id`, `status`, timestamps) |

---

## 3. Acceptance Checklist for Future Stage 5 Cloud Adapter

Before replacing `SQLiteBudgetStore` in production:
1. Pass all existing `DailyBudgetGuard` unit & concurrency tests against the new adapter (including simulated simultaneous reservations from separate processes/clients).
2. Verify cross-midnight UTC settlement (`23:59:59 UTC` reserve → `00:00:01 UTC` reconcile settles to original UTC day).
3. Verify zero duplicate counting on repeated `reconcile()` / `release()` retries.
4. Verify no credentials or raw SQL are stored or exposed in logs or the Admin Usage tab.
5. Verify failover behaviour: if the cloud ledger is unreachable, `BigQueryClient.execute_readonly_sql()` blocks new queries safely rather than executing unmetered.
