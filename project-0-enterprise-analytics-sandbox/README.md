# Project 0 — Enterprise Analytics Sandbox

## The Main Goal

Before an AI system can answer real business questions, it needs realistic company environments to work inside. Instead of downloading a basic, ready-made sample dataset, I built complete fictional companies from the ground up—with business rules, linked relational tables, plain-English documentation, and pre-calculated KPI benchmarks—hosted on Google BigQuery (`portfolio-2-enterprise-ai`, location `US`).

## The Problem or Need

Public toy datasets rarely include the messy rules that real analysts deal with: discount caps, return adjustments, timezone cutoffs, credit-score routes, or cash-basis accounting. Testing an AI platform on a single flat CSV wouldn't prepare it for real enterprise questions—or prove that the platform works across different industries.

## How I Built It

### 1. Starting With Nova Retail Ltd. (Retail)
Just like a house needs separate rooms with clear rules so things stay organized, I first designed **Nova Retail Ltd.** from scratch:

- **Company & workflows:** Omnichannel retail selling Electronics, Apparel, and Home Goods across four Indian regions (North, South, East, West) through physical stores and e-commerce, with two core operational flows—**upstream** (buying from vendors, checking quality, stocking shelves) and **downstream** (browsing, purchasing, returning).
- **Rules, KPIs & guardrails:** A Business Rule Book and KPI Framework so every store computes metrics consistently, with realistic constraints (e.g., discount ceilings, positive margin checks, category tax rates).
- **Connected tables & documentation:** `9` operational tables (`92` columns) separating master tables (`stores`, `vendors`, `products`, `customers`) from daily activity (`purchase_orders`, `orders`, `order_items`, `returns`, and snapshot `inventory`), plus a standalone `ground_truth_metrics` table (`8` pre-calculated KPI benchmarks) deployed to BigQuery.

### 2. Expanding to Proving Multi-Industry Reusability
After Project 6's core engine worked on Nova Retail, I added two completely different synthetic Indian businesses—using Nova Retail only as a documentation structure reference, never copying its retail rules:

- **Sidra Bank (`sidra_bank`):** A fictional regional cooperative-style bank in Uttar Pradesh operating across 5 district branches (`2022–2026 H1`), modeling zero-balance savings, dual credit assessments (CIBIL vs. alternative scoring), personal and small-business loans, cash-basis interest income, 90-day NPA buckets, and maker-checker expense approvals.
- **Sidra Packaging Industries (`sidra_packaging`):** A fictional make-to-order corrugated cardboard box conversion plant (sheet plant) in Noida / Greater Noida (`2022–2026 H1`), modeling board-sheet procurement, production material usage, quality inspections, dispatch-level billing, FIFO customer advance allocation, scrap recovery credits, exact direct cash flow, and monthly environmental readings.

## Important Decisions and Challenges

- **Paper plans meet real-world data:** Generating real transactions across Nova Retail exposed document mismatches that looked fine on paper. That taught me to validate early in small checkpoints rather than waiting until the end—the exact strategy I used to build Sidra Bank and Sidra Packaging cleanly.
- **Reconciling UTC vs. IST:** BigQuery stores physical timestamps in UTC, while Nova Retail reports business dates in India Standard Time (`IST`, `UTC+05:30`). Reconciling that offset ensured `ground_truth_metrics` matched live calculations cleanly.
- **Docs-first & exact-date checks:** For Sidra Packaging, I audited all 13 documentation and JSON files before writing generator code, and tightened chronological checks from month-end to exact transaction dates so no employee or supplier could appear before their active date.
- **Honest financial outcomes:** Sidra Bank reflects a realistic early-stage operating loss while expanding across five branches, rather than doctoring transactions to force a profit.

## What This Project Achieved

| Enterprise | Folder | Domain | BigQuery Tables |
|---|---|---|---|
| **Nova Retail Ltd.** | [`nova_retail/`](nova_retail/) | Omnichannel Retail | **10** (`9` operational + `ground_truth_metrics`) |
| **Sidra Bank** | [`sidra_bank/`](sidra_bank/) | Regional Cooperative Banking | **13** (`12` operational + `ground_truth_metrics`) |
| **Sidra Packaging Industries** | [`sidra_packaging/`](sidra_packaging/) | Make-to-Order Corrugated Packaging | **19** (`18` operational/financial + `ground_truth_metrics`) |

Every enterprise environment includes an 8-column `ground_truth_metrics` table for consistent benchmark parity across industries.

## Repository Contents

Each enterprise folder contains:
- Root-level **Markdown business context documents** (Company Profile, Database Schema, Data Dictionary, Business Rule Book, KPI Framework, Metadata Catalog, etc.) — kept directly at the folder root for dynamic loading by Project 6's `enterprise_registry.py` and `structured_knowledge.py`.
- `structured/` — **3 machine-readable JSON companions**:
  - `*_enterprise_conventions.json` (currency, timezone, fiscal calendar)
  - `*_schema_semantics.json` (tables, columns, join keys, allowed values)
  - `*_business_rules_structured.json` (checkable business rules)

> Raw synthetic CSV datasets are hosted in Google BigQuery (`portfolio-2-enterprise-ai`) and are intentionally excluded from GitHub. All enterprises are fictional synthetic models with zero real personal data or Aadhaar numbers.

## What I Learned

- **Build and validate together:** Catching mismatches early across connected tables saves massive rework later.
- **Keep reusable structure separate from business meaning:** Standardizing the folder layout and 3 JSON companions made adding Banking and Manufacturing straightforward without altering core platform code.

## How It Connects to the Wider Platform

Project 0 provides the governed business context, live BigQuery schemas, and ground-truth benchmark tables consumed by [Project 2](../project-2-ai-dataset-discovery-system/README.md) (discovery), [Project 3](../project-3-ai-analytical-planning-system/README.md) (planning), [Project 4](../project-4-ai-sql-workflow-generator/README.md) (SQL execution), [Project 5](../project-5-ai-validation-explainability-engine/README.md) (validation), and [Project 6](../project-6-autonomous-enterprise-ai-analytical-system/README.md) (the shared Streamlit application).
