# Sidra Bank — Synthetic Enterprise Database & Documentation Package

## Structure
- **8 Authoritative Markdown Documents** (root of this folder): Company Profile, Stakeholder Registry, Database Schema, Data Dictionary, Business Rule Book, KPI Framework, Metadata Catalog, Ground Truth Reports.
- **`structured/`:** Machine-readable JSON companions (`sidra_bank_enterprise_conventions.json`, `sidra_bank_business_rules_structured.json`, `sidra_bank_schema_semantics.json`).
- **`scripts/`:** Single authoritative config (`sidra_bank_config.py`) and deterministic Python + Faker generator (`generate_sidra_bank_data.py`).
- **`database files/`:** 12 relational CSV exports + `sidra_bank_generation_summary.json`.

## Reproducibility
- **Observation Period:** `2022-01-01` to `2026-06-30` (4.5 years)
- **Random Seed:** `20220101` (`random.Random` + `Faker("en_IN")`)
- **Dependency:** `faker` (installed in a separate temporary venv; `05 Project_6/requirements.txt` unchanged)
- **Run Command:** `python scripts/generate_sidra_bank_data.py`

## Important Assumptions
- Fictional regional cooperative-style bank in Uttar Pradesh, India (5 district-based branches).
- Synthetic data only — zero real Aadhaar numbers or real customer identities.
- Cash-basis loan interest income; illustrative loan-loss provisioning (`0.40%` Standard/SMA, `15.00%` NPA).
- **Local package only** — no BigQuery dataset created or uploaded yet.
