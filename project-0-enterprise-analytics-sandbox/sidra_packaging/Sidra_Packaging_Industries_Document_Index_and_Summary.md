# Sidra Packaging Industries — Document Index and Summary

**Document ID:** `SIDRA-PACK-DOC-010`  
**Version:** `1.0`  
**Status:** Approved Documentation Baseline  
**Location:** `02 Enterprise Documents (Sidra Packaging)/`

Complete file-by-file guide to all **13 files** in this documentation package.

---

| # | Exact Filename | Purpose | Key Contents / Sections | Related Documents | When to Refer To It |
|---:|---|---|---|---|---|
| 1 | `Sidra_Packaging_Industries_README.md` | High-level entry point | Project overview, 19-table summary, observation period, current stage, next steps | All documents | First stop for anyone new to the package |
| 2 | `Sidra_Packaging_Industries_Document_Index_and_Summary.md` | File-by-file navigation guide | Detailed table covering every file, purpose, scope, and cross-links | All documents | Finding exactly which file holds a definition or rule |
| 3 | `Sidra_Packaging_Industries_Company_Profile.md` | Authoritative business story | Sheet-plant model, Noida location, conversion workflow, machinery, customer tiers, gradual growth, financial & environmental posture | Rule Book, KPI Framework, Metadata Catalog | Understanding what the company does and does not do |
| 4 | `Sidra_Packaging_Industries_Business_Rule_Book.md` | Operational & accounting rulebook | Procurement, inventory adjustments, orders/pricing, MTO scheduling, rework, dispatch invoicing, FIFO advances, expenses, scrap, cash flow, H1 2026 | Data Dictionary, Generation Framework, Business Rules JSON | Designing generator logic, validations, or auditing business compliance |
| 5 | `Sidra_Packaging_Industries_Data_Dictionary.md` | Field-level schema specification | All 19 tables, exact columns, types, nullability, PK/FK, allowed enum values, meanings | Database Schema, Schema Semantics JSON, Metadata Catalog | Building CSVs, BigQuery DDL, or writing SQL queries |
| 6 | `Sidra_Packaging_Industries_Database_Schema.md` | Structural architecture & ER model | Table groups, Mermaid ER diagram, 18 PKs, 23 FKs, cross-column constraints, BigQuery load standards | Data Dictionary, Schema Semantics JSON, Integration Architecture | Creating BigQuery tables/constraints or verifying joins |
| 7 | `Sidra_Packaging_Industries_KPI_Framework.md` | Metric & formula definitions | Financial, commercial, operational, quality, inventory, and environmental KPIs, grains, units, H1 2026 rule | Rule Book, Data Dictionary, Ground Truth (`ground_truth_metrics`) | Computing KPIs, writing analytical SQL, or building ground-truth benchmarks |
| 8 | `Sidra_Packaging_Industries_Metadata_Catalog.md` | Dataset & catalog metadata | Project/dataset ID, row-count target bands, tags, quality expectations, v1 limitations | Data Dictionary, Company Profile, Integration Architecture | Configuring catalog discovery, governance, and AI retrieval |
| 9 | `Sidra_Packaging_Industries_Generation_and_Validation_Framework.md` | Synthetic data generation blueprint | Seeded determinism, 5-layer parameter framework, monthly ramp-up loop, hard vs. soft validation checks | Rule Book, Data Dictionary, KPI Framework | Implementing `sidra_packaging_config.py` and `generate_sidra_packaging_data.py` |
| 10 | `Sidra_Packaging_Industries_System_Integration_Architecture.md` | Platform & deployment blueprint | Flow from CSVs → BigQuery → Project 6 Streamlit, auto-discovery naming, safeguards, integration checklist | Metadata Catalog, Database Schema, Enterprise Conventions JSON | Deploying BigQuery and enabling `sidra_packaging` in Streamlit |
| 11 | `Sidra_Packaging_Industries_Enterprise_Conventions.json` | Machine-readable enterprise conventions | Currency (`INR`), timezone (`Asia/Kolkata`), capacity, H1 2026 flag, scrap & FSC rules, dataset metadata | Company Profile, Rule Book, Integration Architecture | Programmatic loading by Project 6's `structured_knowledge.py` |
| 12 | `Sidra_Packaging_Industries_Business_Rules_Structured.json` | Machine-readable rule-alignment rules | Narrowly scoped `applies_when_keywords`, SQL tokens, mandatory/checkable flags for deterministic checks | Business Rule Book, KPI Framework | Automated SQL rule alignment inside `validation/rule_alignment.py` |
| 13 | `Sidra_Packaging_Industries_Schema_Semantics.json` | Machine-readable table & join semantics | All 19 tables, grains, PK/FK join definitions, descriptions | Database Schema, Data Dictionary | Dynamic context selection & Streamlit **Understanding the Enterprise** panel |
