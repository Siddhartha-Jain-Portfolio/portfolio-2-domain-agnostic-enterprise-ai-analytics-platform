# Portfolio 2 — Domain-Agnostic Enterprise AI Analytics Platform

> A domain-agnostic enterprise AI analytics platform turning natural-language business questions into validated, traceable SQL insights across multiple industries without hardcoding a single business model into the core engine.

## Architecture Overview

| Project | Folder | Responsibility |
|---|---|---|
| **Project 0** | [`project-0-enterprise-analytics-sandbox/`](project-0-enterprise-analytics-sandbox/README.md) | Three synthetic enterprise environments (Retail, Banking, Manufacturing) with business docs and structured JSON companions. |
| **Project 1** | [`project-1-ai-business-requirement-interpreter/`](project-1-ai-business-requirement-interpreter/README.md) | Translates natural-language questions into structured analytical requirement blueprints. |
| **Project 2** | [`project-2-ai-dataset-discovery-system/`](project-2-ai-dataset-discovery-system/README.md) | Discovers and maps enterprise schemas, tables, and column metadata. |
| **Project 3** | [`project-3-ai-analytical-planning-system/`](project-3-ai-analytical-planning-system/README.md) | Designs analytical plans, KPI logic, grain, joins, and filters. |
| **Project 4** | [`project-4-ai-sql-workflow-generator/`](project-4-ai-sql-workflow-generator/README.md) | Generates, validates, dry-runs, and executes read-only BigQuery SQL workflows. |
| **Project 5** | [`project-5-ai-validation-explainability-engine/`](project-5-ai-validation-explainability-engine/README.md) | Performs deterministic checks, DQF/RV tracking, and explainability scoring. |
| **Project 6** | [`project-6-autonomous-enterprise-ai-analytical-system/`](project-6-autonomous-enterprise-ai-analytical-system/README.md) | Integrates P1–P5 into a Streamlit workspace with context management, cost/rate safeguards, and admin monitoring. |

## Core Safeguards

- **Read-only SQL only** (`SELECT` / `WITH`; DDL/DML blocked)
- **`100 MiB` per-query BigQuery billed-byte cap** (`maximum_bytes_billed`)
- **`10 GiB` shared daily BigQuery budget** (`00:00 UTC` reset, fail-closed)
- **Owner-configurable public usage controls** with rolling 60-second Gemini RPM/TPM enforcement
- **Zero secrets in source control** — private credentials managed strictly via environment / Secret Manager

## Deployment Status

Local implementation and offline regression testing are complete (`157` passed, `3` skipped, `0` failed, `0` errors). **Google Cloud Run** (`asia-south1`, keyless service account, scale-to-zero) is the planned hosting platform — **not yet deployed**.
