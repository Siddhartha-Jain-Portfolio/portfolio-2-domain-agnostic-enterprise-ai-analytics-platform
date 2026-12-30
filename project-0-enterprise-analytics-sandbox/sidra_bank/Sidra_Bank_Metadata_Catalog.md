# Sidra Bank — Enterprise Metadata Catalog

**Version:** `1.0`  
**Status:** `GENERATED BASELINE — LOCAL CSV PACKAGE (BIGQUERY NOT YET DEPLOYED)`

## 1. Environment & Portability Notes
- **Current Storage:** Local relational CSV files in `02 Enterprise Documents (Sidra Bank)/database files/` (`12` tables, `91,254` total rows).
- **Planned Future BigQuery Target:** Separate dataset ID (`sidra_bank`) under existing Project 6 GCP project ID — **not yet created or authorised**.
- **Privacy Classification:** 100% synthetic data (`Faker("en_IN")`, seed `20220101`). Zero real Aadhaar numbers or real customer records.
- **Constraint Enforcement Note:** Primary keys and foreign keys are enforced logically by the Python generator; when loaded into BigQuery later, declared PK/FK constraints are metadata-only (`NOT ENFORCED`).

## 2. Table Classification Summary
- **Master (3):** `branches`, `employees`, `customers`
- **Account / Position Snapshots (2):** `savings_accounts`, `loans` (as of `2026-06-30`)
- **Transaction / Lifecycle (6):** `account_transactions`, `loan_applications`, `credit_assessments`, `loan_repayments`, `expenses`, `funding_sources`
- **Observations (1):** `loan_outcomes` (`1:N` with `loans`, non-causal)
