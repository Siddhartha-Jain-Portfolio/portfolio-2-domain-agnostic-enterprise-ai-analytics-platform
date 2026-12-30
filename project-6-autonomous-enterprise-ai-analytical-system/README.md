# Project 6 — Autonomous Enterprise AI Analytical System

Integrates **Projects 1–5** into a domain-agnostic Streamlit analytical workspace supporting **Nova Retail**, **Sidra Bank**, and **Sidra Packaging Industries**.

## Application Tabs

1. **Ask Analytics** — Business-first conversational Q&A, charts, formatted tables, plain-English summaries, caveats, and follow-ups.
2. **Explore Data** — Enterprise introduction and simplified Table Guide.
3. **Technical & Governance** — Executed read-only SQL, job cost metrics, business-rule alignment, and deterministic validation checks.
4. **Admin Usage** — Protected dashboard (`scrypt` password auth) showing shared `10 GiB` daily budget, enterprise usage breakdown, activity metrics, metadata-only log, and owner-configurable `Public Usage Controls`.

## Architecture & Core Components

- `app.py` / `ui_formatter.py` — Streamlit workspace and formatting/secret helpers.
- `connections/` — BigQuery (ADC / SA), Gemini (`gemini-3.5-flash-lite`, strict local/hosted key separation), `DailyBudgetGuard`, `SupabaseBudgetStore`, `SupabaseUsageStore`, `UsageLogger`.
- `context/` — Dynamic enterprise registry, structured knowledge loader, `PublicControlsManager` (rolling 60-second RPM/TPM + UTC daily caps + audit log), UX helpers.
- `engines/`, `orchestration/`, `projects/`, `validation/` — P1–P5 pipeline engines, workflow management, runtime spec loaders, and rule/ad-hoc validators.
- `deployment/supabase_schema.sql` — 6-table PostgreSQL DDL with Row Level Security enabled and public role access revoked.

## Security & Cost Controls

- Read-only SQL only (`SELECT` / `WITH`).
- `100 MiB` per-query BigQuery billed-byte cap (`MAX_BYTES_BILLED=104857600`).
- `10 GiB` shared daily BigQuery budget (`00:00 UTC` reset, fail-closed).
- Public live queries disabled by default until hosted verification passes.
- Dedicated rolling 60-second Gemini RPM/TPM gate with conservative UTF-8 token reservation and `MAX_OUTPUT_TOKENS=4096`.
- Local secrets and runtime SQLite state excluded via `.gitignore` and `.dockerignore`.

## Local Setup

```bash
pip install -r requirements.txt
cp .env.example .env   # Fill in local values; never commit .env
streamlit run app.py
```

Offline tests run without live credentials:

```bash
python -m unittest discover -s tests -p "test_stage*.py" -v
```

## Planned Hosted Deployment

**Google Cloud Run** (`asia-south1`, scale-to-zero `min=0`, `max=1`, `1 vCPU`, `512Mi`, `timeout=900s`, session affinity, keyless runtime service account via ADC, secrets injected from Secret Manager, Supabase PostgreSQL for shared state). **Status: Not yet deployed.**
