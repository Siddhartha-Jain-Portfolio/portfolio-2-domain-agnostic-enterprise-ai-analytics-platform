# Project 6 — Operational Runbook

## 1. Offline Operation & Environment Setup

- Use the existing `05 Project_6/.venv` Python environment.
- Keep `.env` local and excluded by `.gitignore`. Use `.env.example` as the safe template.
- Keep `allow_live_sql=False` (default) and `allow_live=False` for `validate_dataset_exists()` during offline work.

## 2. Test Execution & Verification

- Run offline `unittest` suites from the workspace root; **exclude `test_connections_live.py`**.
- Preserve raw test outputs inside `05 Project_6/` (e.g., `mq5_day2_test_run.log`).
- Known historical snapshot tests (`test_day2_offline.py::test_orchestration_folder_remains_empty_in_day2` and `test_mq4_day4_architecture.py::test_01_inventory_count_and_no_ordinary_cycles`) reflect pre-MQ5 snapshots; use `test_current_architecture_integrity.py` for forward-looking integrity checks.

## 3. Configuration & Secret Handling

- Never commit `.env`, `.streamlit/secrets.toml`, `*.sqlite`, `*.db`, `*.log`, `.venv/`, `__pycache__/`, or API keys/tokens.
- Configure project/dataset allowlists via `APPROVED_PROJECT_IDS` and `APPROVED_DATASET_IDS` (empty/invalid values safely fall back to `portfolio-2-enterprise-ai` and `nova_retail`).
- Never pass or trust caller-supplied `is_admin=True`; always use server-side opaque `admin_token` via `AdminSessionManager`.
- Usage logs store metadata only — never raw SQL or customer-level data.

## 4. Approval-Gated Live Operations

Every live/external action requires **separate explicit Project Owner approval**:

| Operation | Gate / Prerequisite |
|---|---|
| **`B-05` live BigQuery dataset check** | Separate approval; does **not** authorise `NEW-05`. |
| **`NEW-05` live BigQuery/Gemini smoke test** | Separate approval; does **not** authorise `B-05`. |
| **Cloud-backed usage-log sync (`NEW-15`)** | Remains **disabled** unless separately approved. |
| **External GitHub push / deployment** | Requires explicit Project Owner authorisation. |

## 5. Cost Safeguards & Limitations

- Always preserve `MAX_BYTES_BILLED=104857600` (100 MB default) and mandatory `dry_run_sql()` before any approved live query.
- `B-04` (`gemini-3.5-flash-lite`) is a documentation exception only and does not authorise live Gemini calls.
- Final dependency pinning (`requirements.txt`) belongs to **MQ5 Day 5**.
