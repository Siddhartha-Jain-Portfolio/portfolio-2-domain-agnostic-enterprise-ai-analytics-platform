# Sidra Packaging Industries — Documentation Package README

## Project Overview
**Sidra Packaging Industries** is the third and final enterprise environment for Project 6 (alongside **Nova Retail** and **Sidra Bank**). It models a fictional Indian small-to-medium **corrugated cardboard box conversion manufacturer (sheet plant)** operating in Noida / Greater Noida, Uttar Pradesh.

## Purpose of This Package
This folder contains the **approved, implementation-ready documentation baseline** that governs all upcoming stages: deterministic Python data generation, CSV validation, BigQuery deployment, and Streamlit multi-enterprise integration.

## Architecture Summary
- **Target Dataset:** `portfolio-2-enterprise-ai.sidra_packaging` (`location=US`)
- **Total Tables:** **`19`** (`18` operational/financial tables + `1` standalone 8-column `ground_truth_metrics` reference table)
- **Primary / Foreign Keys:** `18` PKs + `23` FKs (`41` `NOT ENFORCED` constraints)
- **Observation Period:** `2022-01-01` to `2026-06-30` (`54` months; final period is **`2026 H1 — 6 months`**)
- **Core Model:** Conversion-only sheet plant (no paper mill, no corrugator), **Make-to-Order (MTO)** production, **gradual growth** across `2022–2026 H1`, dispatch-level invoicing, deterministic FIFO advance allocation, dated sparse `inventory_adjustments`, and exact direct cash flow (`Opening + OCF + ICF + FCF = Closing Cash`) via `capital_and_financing_events`.
- **Flexible Generation:** 5-layer framework (Fixed Business Rules, Operating Ranges, Soft Targets, Derived Values, Validation Tolerances).

## Documentation Files (13 Total)
- **8 Core Markdown Documents:** `Company_Profile`, `Business_Rule_Book`, `Data_Dictionary`, `Database_Schema`, `KPI_Framework`, `Metadata_Catalog`, `Generation_and_Validation_Framework`, `System_Integration_Architecture`
- **2 Overview/Index Documents:** `README`, `Document_Index_and_Summary`
- **3 Structured JSON Companions:** `Enterprise_Conventions.json`, `Business_Rules_Structured.json`, `Schema_Semantics.json`

*(All filenames begin with `Sidra_Packaging_Industries_` — see `Sidra_Packaging_Industries_Document_Index_and_Summary.md` for the full file-by-file guide.)*

## Current Project Stage
- **Included now:** Complete documentation package and structured JSON companions (audited for syntax and cross-document consistency).
- **Not yet implemented:** Python data generator, CSV datasets, BigQuery dataset/tables, `ground_truth_metrics` rows, and Streamlit integration changes.

## Next Planned Stages
1. Build `sidra_packaging_config.py` and deterministic seeded generator `generate_sidra_packaging_data.py`.
2. Generate and independently validate all 18 operational CSVs + `ground_truth_metrics`.
3. Deploy `portfolio-2-enterprise-ai.sidra_packaging` to BigQuery (`NOT ENFORCED` PK/FKs).
4. Integrate into Project 6 Streamlit (`APPROVED_DATASET_IDS`, starter questions, live UAT across all 3 enterprises).
