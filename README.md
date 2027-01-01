# Portfolio 2 — Domain-Agnostic Enterprise AI Analytics Platform

> Turning plain-English business questions into validated, traceable SQL answers across **Retail**, **Banking**, and **Manufacturing**—without hardcoding a single industry's tables or rules into the core engine.

## Why I Built Portfolio 2

In **Portfolio 1**, I worked on Indian stock-market analysis, financial news themes, machine learning direction prediction, and layered SQL views in Google BigQuery. It taught me how to turn fragile manual spreadsheets into automated pipelines—but it also revealed one major limitation: **everything was built around one fixed stock-market table structure**. The moment you changed the database or industry, the setup broke.

That limitation sparked **Portfolio 2**. I wanted to build a **domain-agnostic Enterprise AI Analytics Platform**—designed to be reusable across different enterprise environments by discovering database structures dynamically, reading each company's own business rules, executing safe read-only queries, and checking its own work before answering a user. The demonstrated implementation and validation are based on three fictional enterprise environments: **Retail**, **Banking**, and **Manufacturing**.

## How the Platform Works (Projects 0–6)

Rather than asking an AI model to jump straight from a casual question to raw SQL, I broke the platform into **seven structured stages**—mirroring how a careful business analyst actually works:

| Stage | Project | What It Solves |
|---|---|---|
| **0** | [Enterprise Analytics Sandbox](project-0-enterprise-analytics-sandbox/README.md) | Builds three realistic fictional Indian companies (**Nova Retail**, **Sidra Bank**, and **Sidra Packaging Industries**) on Google BigQuery—complete with business rules, schemas, data dictionaries, and KPI benchmark tables. |
| **1** | [AI Business Requirement Interpreter](project-1-ai-business-requirement-interpreter/README.md) | Turns messy, everyday questions into clear, schema-validated requirements—without guessing missing details. |
| **2** | [AI Dataset Discovery System](project-2-ai-dataset-discovery-system/README.md) | Reads live BigQuery metadata from the target `dataset_id`, maps plain-English meanings to columns, verifies table joins, and flags data gaps honestly. |
| **3** | [AI Analytical Planning System](project-3-ai-analytical-planning-system/README.md) | Plans the analytical roadmap—strategy, KPI formulas, grain, filters, and decision trees—before a single line of SQL is written. |
| **4** | [AI SQL Workflow Generator](project-4-ai-sql-workflow-generator/README.md) | Uses Python as a gatekeeper to build modular, read-only BigQuery SQL, dry-run cost checks, and log every execution step. |
| **5** | [AI Validation & Explainability Engine](project-5-ai-validation-explainability-engine/README.md) | Checks results against business rules and ground-truth benchmarks, scores confidence from verified evidence, and structures plain-English explanations. |
| **6** | [Autonomous Enterprise AI Analytical System](project-6-autonomous-enterprise-ai-analytical-system/README.md) | Connects Projects 1–5 into a modular Streamlit web app with session memory, workflow controls, Supabase shared persistence, admin monitoring, and Cloud Run hosting. |

## Three Industries, One Shared Engine

To prove the core Python pipeline isn't quietly tied to one dataset, the platform is connected to three completely different synthetic enterprise environments in Google BigQuery (`portfolio-2-enterprise-ai`, location `US`):

- **Nova Retail Ltd.** (`nova_retail`) — Omnichannel retail selling Electronics, Apparel, and Home Goods (`10` BigQuery tables, incl. `ground_truth_metrics`).
- **Sidra Bank** (`sidra_bank`) — Regional cooperative-style banking in Uttar Pradesh covering savings, dual credit assessments, loans, and 90-day NPAs (`13` BigQuery tables, incl. `ground_truth_metrics`).
- **Sidra Packaging Industries** (`sidra_packaging`) — Make-to-order corrugated box conversion manufacturing covering board usage, quality checks, dispatch billing, cash flow, and environmental intensity (`19` BigQuery tables, incl. `ground_truth_metrics`).

Each company keeps its own Markdown business docs and three structured JSON companions inside [`project-0-enterprise-analytics-sandbox/`](project-0-enterprise-analytics-sandbox/README.md), while the reusable P1–P5 code stays completely independent of any single industry.

## How I Actually Built It

I come from a finance and strategy background (**B.Tech CSE · PGDM Finance, BIMTECH**) rather than writing production Python from scratch every day. My strengths are big-picture architecture, structured prompting, and real-time problem solving. So I built Portfolio 2 by working iteratively with clear guardrails:

- **Scrum-style checkpoints:** Each project was split into Major Questions and validated before becoming upstream input for the next stage.
- **Two-AI workflow:** I used ChatGPT to turn my ideas into clear specifications and translate technical replies into plain English, and Antigravity (working directly inside the local workspace and BigQuery) to build, organize, and test the codebase.
- **Append-only continuity logs:** Once the system grew too large for single chat threads, running history logs prevented AI "amnesia" and kept every design decision traceable.

## Core Safeguards & Architecture

- **Read-only SQL only:** `SELECT` / `WITH` queries only; all DDL/DML operations are blocked.
- **BigQuery cost controls:** `100 MiB` per-query cap (`maximum_bytes_billed`) plus a `10 GiB` shared daily application budget (`00:00 UTC` reset, fail-closed pre-execution guard—not a guaranteed hard cap on final cloud spend).
- **Shared cloud persistence:** **Supabase PostgreSQL** (via Supavisor transaction pooler) stores shared budgets, public usage controls, and metadata-only logs with default-deny Row Level Security (RLS) and revoked public client access.
- **Rolling Gemini rate controls:** Enforces configurable RPM/TPM caps, daily attempt limits, and `MAX_OUTPUT_TOKENS=4096`.
- **Semantic honesty:** If a user asks about data that does not exist in the enterprise (e.g., an untracked acquisition channel), the system states that limitation with citations instead of returning a misleading proxy metric.
- **Zero secrets in GitHub:** Credentials, `.env` files, raw CSV datasets, and local SQLite ledgers are excluded from source control; hosted secrets are injected through Google Secret Manager.

## Deployment & Operational Status

- **Hosting:** **Deployed on Google Cloud Run** (`asia-south1`, service revision `portfolio-2-project-6-00002-t6g`, serving 100% traffic, HTTP 200 health endpoint). Uses a **keyless runtime service account** via Application Default Credentials (preserving GCP's `iam.disableServiceAccountKeyCreation` organisation policy), `1 vCPU`, `512 MiB` memory, `min=0` / `max=1` instance, `900s` timeout, and session affinity.
- **Spend control:** A service-scoped Cloud Run Spend Cap of **₹400/month** (with 50%/80%/100% alerts) is configured. It governs the Cloud Run service only and is not a zero-cost guarantee for Supabase, Gemini, or the wider hosted architecture.
- **Public live-query controls:** **OFF by default.** After the approved hosted validation window passed (including semantic-alignment and quantitative tests), both the global Supabase Public Live Queries switch and the session-level Live Mode toggle were returned to **OFF**.
- **Test baseline on `main`:** **`169/169` offline tests passed** across 21 modules (at commit `d2d943b`). Further user testing and UI refinements remain ongoing follow-up work rather than unfinished core delivery.

> Explore [`project-6-autonomous-enterprise-ai-analytical-system/`](project-6-autonomous-enterprise-ai-analytical-system/README.md) for the live application architecture, local setup instructions, and full deployment details.
