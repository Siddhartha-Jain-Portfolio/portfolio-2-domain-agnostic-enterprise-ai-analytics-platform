# Sidra Packaging Industries — Metadata Catalog

**Document ID:** `SIDRA-PACK-DOC-006`  
**Version:** `1.0`  
**Status:** Approved Documentation Baseline

---

## 1. Dataset Overview

| Property | Value |
|---|---|
| **Enterprise Name** | Sidra Packaging Industries |
| **Industry** | Manufacturing — Corrugated Cardboard Box Conversion (Sheet Plant) |
| **BigQuery Project** | `portfolio-2-enterprise-ai` |
| **Target Dataset ID** | `sidra_packaging` *(location: `US`)* |
| **Observation Period** | `2022-01-01` to `2026-06-30` (`54` months; final period `2026 H1` = 6 months) |
| **Table Count** | `19` (`18` operational/financial + `1` standalone `ground_truth_metrics`) |
| **Currency / Timezone** | `INR` / `Asia/Kolkata` (`IST`, UTC+05:30) |
| **Data Source** | Planned deterministic synthetic generator (`random.Random` + `Faker("en_IN")`) |
| **PII Policy** | Zero real customer, employee, or supplier personal identities |

---

## 2. Table Catalog

| # | Table | Category | Grain | Primary Key | Expected Approx. Rows *(target band)* | Key Analytical Tags |
|---:|---|---|---|---|---:|---|
| 1 | `suppliers` | Master | 1 row / supplier | `supplier_id` | ~8–12 | procurement, sourcing, onboarding |
| 2 | `raw_materials` | Master | 1 row / material SKU | `material_id` | ~12–16 | board, recycled fibre, BOM, consumables |
| 3 | `employees` | Master | 1 row / employee | `employee_id` | ~20–26 | workforce, growth, departments |
| 4 | `customers` | Master | 1 row / customer | `customer_id` | ~130–170 | tiers, pricing, acquisition |
| 5 | `products` | Master | 1 row / box SKU | `product_id` | ~20–28 | dimensions, ply, `unit_weight_kg` |
| 6 | `procurement_records` | Transaction | 1 row / PO material line | `procurement_id` | ~650–900 | receipts, inspection, payables, `paid_date` |
| 7 | `inventory` | Snapshot/Baseline | 1 row / raw material or sample | `inventory_id` | ~16–22 | opening balance, raw stock, showcase |
| 8 | `inventory_adjustments` | Event (Sparse) | 1 row / adjustment event | `adjustment_id` | ~20–60 | damage, shrinkage, count correction |
| 9 | `customer_orders` | Transaction Header | 1 row / order | `order_id` | ~2,000–2,800 | orders, priority, credit terms, backlog |
| 10 | `order_items` | Transaction Line | 1 row / order SKU line | `order_item_id` | ~4,000–5,600 | line qty, list/net price, discount |
| 11 | `production_records` | Transaction | 1 row / production run | `production_id` | ~3,000–4,200 | MTO, MT capacity, rework, yield |
| 12 | `production_material_usage` | Transaction | 1 row / material consumed per run | `usage_id` | ~9,000–12,500 | BOM depletion, material cost |
| 13 | `quality_inspections` | Transaction | 1 row / inspection event | `inspection_id` | ~3,000–4,200 | QC, moisture, ECT/BF, defects |
| 14 | `dispatch_records` | Transaction | 1 row / dispatch invoice line | `dispatch_id` | ~4,500–6,200 | partial dispatch, invoicing, revenue |
| 15 | `customer_payments` | Transaction | 1 row / cash receipt | `payment_id` | ~4,500–6,800 | advances, FIFO, collections, AR |
| 16 | `expenses` | Transaction | 1 row / expense or credit | `expense_id` | ~950–1,300 | opex, depreciation, tax, `SCRAP_RECOVERY` |
| 17 | `environmental_readings` | Monthly Log | 1 row / month | `reading_id` | `54` | electricity kWh, water litres, scrap kg |
| 18 | `capital_and_financing_events` | Cash Event | 1 row / capital/debt event | `event_id` | ~65–75 | opening cash, equity, loan, CapEx, ICF/FCF |
| 19 | `ground_truth_metrics` | Reference | 1 row / KPI benchmark | *(none)* | ~10–14 | validation benchmarks, 8-column parity |

---

## 3. Data Quality Expectations

- **Referential Integrity:** `0` orphan foreign keys across all `23` FK relationships; `0` PK nulls or duplicates across all `18` operational tables.
- **Cross-Table Consistency:** Exact match on `order_id` between `dispatch_records` / `order_items` and `customer_payments` / `dispatch_records`.
- **Non-Negative Stock:** Zero negative usable raw-material balances at any historical date `D`.
- **Cash Reconciliation:** `Closing Cash = Opening Cash + OCF + ICF + FCF` exact to `₹0.00`.
- **Reporting Hygiene:** `2026 H1` explicitly labelled as a 6-month partial year.

---

## 4. Key Limitations & Assumptions

- Fictional Indian sheet plant; all numerical planning bands are estimates, not audited industry statistics.
- Single-settlement supplier and expense payments in v1 (no partial supplier/expense instalments).
- Deterministic FIFO advance allocation assumes advances apply chronologically to the same order's dispatches.
- Recycled-fibre data represents **supplier-declared** content, not Sidra Packaging FSC CoC certification.
- Direct water is freshwater-only in v1 (no treated-water reuse stream).
