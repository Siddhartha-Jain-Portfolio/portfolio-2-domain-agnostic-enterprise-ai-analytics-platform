# Project 6 — Autonomous Enterprise AI Analytical System

## The Main Goal

By the end of Project 5, all five capabilities—understanding questions, discovering data, planning analysis, executing safe SQL, and checking reliability—existed as separate designs. **Project 6 is the final assembly and live application:** connecting Projects 1–5 into one working, domain-agnostic Streamlit web app backed by Google BigQuery, Gemini, Supabase PostgreSQL, and Google Cloud Run.

## The Problem or Need

Separate blueprints on paper don't help a business user ask a question and get a trustworthy answer. Project 6 solves the real engineering problems of bringing everything together: passing structured outputs cleanly between stages, remembering follow-up context without leaking across companies, stopping infinite retry loops, capping free/low-cost cloud usage, protecting admin logs, and deploying securely without restricted JSON key files.

## How I Built It

1. **Coordinating P1–P5 through one central orchestrator:** Aligned all upstream AI specs and connected Gemini (`gemini-3.5-flash-lite`) and Google BigQuery through Python (`orchestration/orchestrator.py`). Python coordinates the sequence—validating every handoff format and tracking whether each stage passed, failed, or needed clarification.
2. **Smart session memory (`ContextManager`):** Real users ask follow-up questions without repeating themselves. `ContextManager` remembers completed questions and references within the current session—and automatically clears prior context when the user switches topics or enterprise databases so nothing leaks between **Nova Retail**, **Sidra Bank**, and **Sidra Packaging Industries**.
3. **Controlled workflows (`WorkflowManager`):** Separates AI reasoning from rule enforcement. Gemini can propose actions and tool calls, while Python validates permissions, checks rules, decides whether to proceed/pause/stop, and enforces strict retry limits.
4. **Modular, clean boundaries:** Organized code into dedicated packages (`connections/`, `context/`, `engines/`, `orchestration/`, `projects/`, `validation/`) with clear one-way dependencies.
5. **Adding real-world persistence & cost controls:** Added a `10 GiB` daily shared BigQuery budget guard, rolling 60-second Gemini RPM/TPM caps, and an authenticated **Admin Usage** tab. Because local SQLite cannot serve as a shared cloud ledger across restarts or containers, I added **Supabase PostgreSQL** (`deployment/supabase_schema.sql`, 6 tables with default-deny RLS).
6. **Switching to keyless Google Cloud Run:** Streamlit Community Cloud required a service-account JSON key file, which GCP's organisation policy (`iam.disableServiceAccountKeyCreation`) properly blocks. Rather than weakening security, I deployed on **Google Cloud Run (`asia-south1`)** using an attached keyless runtime service account via Application Default Credentials and Secret Manager.

## Important Decisions and Challenges

- **Five-layer semantic-alignment fix (Cloud Run v2 / commit `d2d943b`):** During post-deployment testing, a visitor asked how Sidra Packaging acquires new clients—data the database does not track—and the app returned customer-category counts instead of stating the data was unavailable. I implemented a five-layer domain-agnostic fix: qualitative-process intent routing (`conversation_controller.py`), anti-proxy rules in P3/P4, a deterministic `ADHOC-SEMANTIC` check (`ad_hoc_validator.py`), semantic-alignment instructions in both Gemini summary paths, and an explicit non-retry informational UI branch (`ux_helpers.py`).
- **Transaction-scoped pooler checks:** A diagnostic script initially ran session-level `SET default_transaction_read_only` through the Supavisor transaction pooler, leaking onto pooled connections. Switching diagnostics to transaction-scoped `BEGIN READ ONLY` / `ROLLBACK` resolved the issue cleanly.
- **Three-enterprise scaling fixes:** Expanding from Nova Retail to Sidra Bank and Sidra Packaging caught a 14-table overview display cap (which would have hidden 5 of Sidra Packaging's 19 tables) and missing overview metadata—both fixed without duplicating the core pipeline.
- **Working style & continuity log:** Building Project 6 was the most technical part of Portfolio 2. Using ChatGPT to clarify requirements, Antigravity to execute and test inside the local workspace, and an append-only continuity log to prevent context loss kept the whole system coherent.

## Application Tabs

1. **Ask Analytics** — Business-first conversational Q&A, charts, formatted tables, plain-English summaries, caveats, and follow-ups.
2. **Explore Data** — Enterprise introduction and simplified Table Guide (covering `10` Nova Retail, `13` Sidra Bank, and `19` Sidra Packaging tables).
3. **Technical & Governance** — Executed read-only SQL, job cost metrics, business-rule alignment, and deterministic validation checks.
4. **Admin Usage** — Protected dashboard (`scrypt` password auth) showing shared `10 GiB` daily budget, enterprise usage breakdown, activity metrics, metadata-only log, and owner-configurable `Public Usage Controls`.

## Architecture & Core Components

- `app.py` / `ui_formatter.py` — Streamlit workspace, formatting, and secret helpers.
- `connections/` — BigQuery client (ADC / runtime SA), Gemini client (`gemini-3.5-flash-lite`, strict local/hosted key separation), `DailyBudgetGuard`, `SupabaseBudgetStore`, `SupabaseUsageStore` (in `cloud_budget_store.py`), and `UsageLogger`.
- `context/` — Dynamic `enterprise_registry.py`, `structured_knowledge.py`, `conversation_controller.py`, `business_rule_retriever.py`, `PublicControlsManager`, and `ux_helpers.py`.
- `engines/`, `orchestration/`, `projects/`, `validation/` — P1–P5 pipeline engines, workflow/tool orchestration, runtime spec loaders, and deterministic/semantic validators (`ad_hoc_validator.py`, `post_p4_validator.py`, `rule_alignment.py`, `evidence_framework.py`).
- `deployment/supabase_schema.sql` — 6-table PostgreSQL DDL with default-deny Row Level Security enabled and public role access revoked.

## Security, Cost & Governance Safeguards

- **Read-only SQL only:** `SELECT` / `WITH` statements only; DDL/DML blocked.
- **Per-query cap:** `100 MiB` (`MAX_BYTES_BILLED=104857600`) enforced on every BigQuery job.
- **Shared daily budget:** `10 GiB` (`00:00 UTC` reset, fail-closed soft pre-execution guard—not a guaranteed hard cap on final cloud spend).
- **Rolling Gemini controls:** 60-second RPM/TPM gate with conservative UTF-8 token reservation and `MAX_OUTPUT_TOKENS=4096` (configured hosted settings: 40 daily questions, 400 daily Gemini attempts, 12 RPM, 200,000 TPM, 10 questions/session, 10-second minimum interval, 2 retries).
- **Two-gate public live execution:** Requires **both** the owner-controlled global Supabase `Public Live Queries` switch **and** the session-level `Enable Live Mode` toggle.
- **Zero secrets in source control:** `.env`, runtime SQLite files, and `.streamlit/secrets.toml` excluded via `.gitignore` and `.dockerignore`.

## Deployment & Current Operational Status

- **Hosted platform:** **Deployed on Google Cloud Run** (`asia-south1`, `1 vCPU`, `512 MiB` memory, `min=0`, `max=1` instance, `timeout=900s`, session affinity, instance-based billing, keyless runtime service account via ADC, 3 secrets injected via Secret Manager, Supabase PostgreSQL for shared state).
- **Active revision:** **`portfolio-2-project-6-00002-t6g`** (image v2), `Ready=True`, serving **100% traffic**, HTTP 200 health endpoint (initial revision was `portfolio-2-project-6-00001-7rl`).
- **Spend cap:** Service-scoped Cloud Run Spend Cap of **₹400/month** (50%/80%/100% alerts). Covers Cloud Run service billing only—not a zero-cost guarantee for Supabase, Gemini, or the full hosted architecture.
- **Public Live Queries status:** **OFF by default.** Both the global Supabase switch and session Live Mode control were returned to **OFF** after the approved hosted validation window passed.
- **Verified hosted results:** Smoke tests passed for all three enterprises (Nova Retail `35,000` orders, Sidra Bank `2,800` distinct customers, Sidra Packaging live query succeeding after an initial 12 RPM throttle during concurrent traffic; 7/7 budget reservations reconciled). On Cloud Run v2, semantic Test A (unsupported client-acquisition question) returned unavailable with citations and no SQL job, and Test B returned `1,826` customer orders.
- **Offline test baseline on `main`:** **`169/169` passed** across 21 modules (commit `d2d943b`).
- **Open follow-up items (intentionally documented):** Five local-only offline-mode/development refinements (reaching `171/171` locally) have **not yet been synced to GitHub or deployed to Cloud Run**, and a proposed single-loop `st.rerun()` chat-rendering refactor remains optional and unimplemented.

## Local Setup & Testing

```bash
pip install -r requirements.txt
cp .env.example .env   # Fill in local values; never commit .env
streamlit run app.py
```

Run offline tests without live credentials:

```bash
python -m unittest discover -s tests -v
```

For operational commands and troubleshooting, see [`RUNBOOK.md`](RUNBOOK.md) and [`connections/CLOUD_PERSISTENCE_READINESS.md`](connections/CLOUD_PERSISTENCE_READINESS.md).

## What I Learned

- **Integration is about boundaries, not just wiring:** Separating Gemini's reasoning from Python's rule enforcement—and session memory from workflow control—is what stops a large AI system from collapsing into confusion.
- **Separate milestones honestly:** Deployment, interface verification, hosted smoke tests, semantic validation, and public access switches are distinct states and should never be blurred together.
- **You don't need to be a career coder to architect systems:** Breaking the build into small, tested checkpoints let me deliver a complete end-to-end platform from a finance and strategy background.

## How It Connects to the Wider Platform

Project 6 is the runtime home of Portfolio 2—loading enterprise contexts from [Project 0](../project-0-enterprise-analytics-sandbox/README.md) and executing [Project 1](../project-1-ai-business-requirement-interpreter/README.md) through [Project 5](../project-5-ai-validation-explainability-engine/README.md) as one cohesive, governed application.
