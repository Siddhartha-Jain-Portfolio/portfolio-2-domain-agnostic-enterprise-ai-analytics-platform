# Project 0 — Enterprise Analytics Sandbox

Reference documentation and structured metadata companions for three synthetic enterprise environments used by Projects 1–6:

| Enterprise | Folder | Domain | Operational Tables |
|---|---|---|---|
| **Nova Retail** | `nova_retail/` | Omnichannel Retail | 10 (incl. `ground_truth_metrics`) |
| **Sidra Bank** | `sidra_bank/` | Regional Cooperative Banking | 12 |
| **Sidra Packaging Industries** | `sidra_packaging/` | Make-to-Order Corrugated Packaging | 18 + `ground_truth_metrics` |

## Contents

Each enterprise folder contains:
- Root-level **Markdown business context documents** (Company Profile, Database Schema, Data Dictionary, Business Rule Book, KPI Framework, Metadata Catalog, etc.) — kept directly at the folder root for dynamic loading by `enterprise_registry.py` and `structured_knowledge.py`.
- `structured/` — **3 JSON companions** (`*_enterprise_conventions.json`, `*_schema_semantics.json`, `*_business_rules_structured.json`).

Raw synthetic CSV datasets are hosted in Google BigQuery and are intentionally excluded from GitHub.
