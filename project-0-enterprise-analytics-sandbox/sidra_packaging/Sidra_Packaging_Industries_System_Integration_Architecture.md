# Sidra Packaging Industries — System and Integration Architecture

**Document ID:** `SIDRA-PACK-DOC-008`  
**Version:** `1.0`  
**Status:** Approved Documentation Baseline *(Design level only — no BigQuery or Streamlit changes made yet)*

---

## 1. End-to-End Architecture Overview

```mermaid
flowchart LR
    A["Docs + Structured JSONs<br/>02 Enterprise Documents (Sidra Packaging)"] --> B["Seeded Python Generator<br/>(Future Stage)"]
    B --> C["19 CSV Exports<br/>(18 operational + GTM)"]
    C --> D["Independent Validation<br/>& Cash Reconciliation"]
    D --> E["BigQuery Dataset<br/>portfolio-2-enterprise-ai.sidra_packaging"]
    E --> F["Project 6 Streamlit App<br/>(P1–P5 + Gemini + Intent Routing)"]
    A --> F
```

---

## 2. Artifact & Naming Alignment with Project 6

- **Folder:** `02 Enterprise Documents (Sidra Packaging)/` — matches Project 6's `context/enterprise_registry.py` auto-discovery regex `^02 Enterprise Documents \((.+)\)$` → slug **`sidra_packaging`**.
- **BigQuery Dataset:** `portfolio-2-enterprise-ai.sidra_packaging` (`location=US`), matching `nova_retail` and `sidra_bank`.
- **CSV Loading Standard:** Explicit BigQuery schemas (`autodetect=False`), `null_markers=[""]`, `WRITE_EMPTY`, `max_bad_records=0`.
- **Metadata Registration:** `18` PKs + `23` FKs = **`41` `NOT ENFORCED` constraints** registered via `ALTER TABLE`, verified across `INFORMATION_SCHEMA.TABLE_CONSTRAINTS`, `KEY_COLUMN_USAGE`, and `CONSTRAINT_COLUMN_USAGE`.
- **Reference Table:** Standalone 8-column `ground_truth_metrics` (no PK/FK, exact parity with `nova_retail` and `sidra_bank`).

---

## 3. Structured Knowledge & AI Integration

When later approved for live integration:
1. Add `sidra_packaging` to `APPROVED_DATASET_IDS` in `05 Project_6/.env` (`nova_retail,sidra_bank,sidra_packaging`).
2. `context/structured_knowledge.py` discovers the 3 enterprise-prefixed JSON files under `structured/` (or root — **note:** verify placement at integration time; current files sit at folder root per this stage's flat-folder instruction and can be moved/mirrored into `structured/` at integration if needed).
3. `context/enterprise_overview.py` automatically populates the Streamlit **Understanding the Enterprise** panel from `Company_Profile.md`, `KPI_Framework.md`, and `Schema_Semantics.json`.
4. `context/business_rule_retriever.py` and `validation/rule_alignment.py` load narrowly scoped `applies_when_keywords` from `Sidra_Packaging_Industries_Business_Rules_Structured.json` (applying the lesson learned from Sidra Bank's `BR-SAV-01`).
5. Add manufacturing-specific starter questions in `05 Project_6/app.py`.

---

## 4. Analytical & Governance Safeguards

- **Context Isolation:** Switching between `nova_retail`, `sidra_bank`, and `sidra_packaging` resets session state, `ContextManager`, and `WorkflowManager`.
- **Cost & Security:** `100 MB` BigQuery `MAX_BYTES_BILLED` cap, read-only SQL enforcement, Live Mode disabled by default, cloud usage-log sync disabled, `₹0 / $0` boundary preserved.
- **Validation Parity:** P1–P5 workflow queries `sidra_packaging.ground_truth_metrics` and preserves `2026 H1` partial-year warnings.

---

## 5. Out of Scope in Current Stage

- No generator script, CSV exports, BigQuery dataset creation, `.env` updates, or Streamlit code edits are performed in this documentation stage.
