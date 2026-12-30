# Sidra Packaging Industries — KPI Framework

**Document ID:** `SIDRA-PACK-DOC-005`  
**Version:** `1.0`  
**Status:** Approved Documentation Baseline  
**Currency:** `INR` | **Final Partial Period:** `2026 H1` (`2026-01-01` to `2026-06-30`, 6 months — never compare raw totals directly against full years).

---

## 1. Financial & Profitability KPIs

| KPI ID | KPI Name | Formula / Calculation | Source Tables | Grain | Unit | Notes / Limitations |
|---|---|---|---|---|---|---|
| `KPI-FIN-01` | **Billed Box-Sales Revenue** | `SUM(dispatch_records.billed_amount)` | `dispatch_records` | Enterprise / Annual / H1 | `CURRENCY` | Recognised **only upon dispatch**. Excludes equity, loans, and `SCRAP_RECOVERY`. |
| `KPI-FIN-02` | **Gross Board & Material Cost** | `SUM(production_material_usage.quantity_used * unit_cost)` *(or procured accepted board/consumables consumed)* | `production_material_usage`, `procurement_records` | Annual / H1 | `CURRENCY` | Shown separately from scrap recovery. |
| `KPI-FIN-03` | **Net Material Cost** | `Gross Material Cost − SUM(ABS(expenses.amount WHERE expense_category = 'SCRAP_RECOVERY'))` | `production_material_usage`, `expenses` | Annual / H1 | `CURRENCY` | Scrap credit reduces cost; never inflates revenue. |
| `KPI-FIN-04` | **Contribution Margin (%)** | `(Billed Revenue − Variable Costs net of scrap) / Billed Revenue × 100` | `dispatch_records`, `production_material_usage`, `expenses` | Annual / Tier / SKU | `PERCENT` | Soft audit flag if `< 20%` portfolio or `< 15%` tier. |
| `KPI-FIN-05` | **EBITDA & EBITDA Margin (%)** | `Billed Revenue − Net Material Cost − Cash Operating Expenses (excl. DEPRECIATION, TAX, SCRAP_RECOVERY)` | `dispatch_records`, `expenses`, `production_material_usage` | Annual / H1 | `CURRENCY` / `PERCENT` | Operating profit before non-cash depreciation, interest, and tax. |
| `KPI-FIN-06` | **EBIT** | `EBITDA − SUM(expenses.amount WHERE expense_category = 'DEPRECIATION')` | `expenses`, etc. | Annual / H1 | `CURRENCY` | Depreciation derived from `CAPEX` events. |
| `KPI-FIN-07` | **PAT & Net Margin (%)** | `EBIT − Interest Paid (FCF) − Tax Expense` | `capital_and_financing_events`, `expenses`, etc. | Annual / H1 | `CURRENCY` / `PERCENT` | Audit flag if `PAT < 0` in mature years (`2023–2025`). |
| `KPI-FIN-08` | **Operating Cash Flow (OCF)** | `Collections − Supplier Paid − Cash OpEx Paid + Scrap Cash − Tax Paid` | `customer_payments`, `procurement_records`, `expenses` | Annual / H1 | `CURRENCY` | Direct method; exact settlement dates. |
| `KPI-FIN-09` | **Closing Cash Balance** | `Opening Cash + OCF + ICF + FCF` | All cash-event tables | Cutoff / Annual | `CURRENCY` | Reconciles exact to `₹0.00` without balancing plugs. |
| `KPI-FIN-10` | **DSCR (CADS / DS)** | `(PAT + Depreciation + Interest) / (Principal + Interest)` | `capital_and_financing_events`, `expenses`, P&L | Annual (`2023–2025`) | `RATIO` | Audit flag if `< 1.25×` in mature years. |
| `KPI-FIN-11` | **Net Working Capital (NWC)** | `Raw Inventory Value + Trade Receivables (AR) − Trade Payables (AP) − Unapplied Customer Advances` | `inventory`, `dispatch_records`, `customer_payments`, `procurement_records` | Period-end | `CURRENCY` | Audit flag if `> 20%` of annualised revenue. |
| `KPI-FIN-12` | **Trade Receivables (AR) & Ageing** | `SUM(invoice_balance_i)` bucketed by `DATE_DIFF(as_of_date, due_date, DAY)` | `dispatch_records`, `customer_payments` | Order / Bucket | `CURRENCY` / `DAYS` | FIFO advance allocation; strictly separate from Unapplied Advances. |

---

## 2. Commercial & Customer KPIs

| KPI ID | KPI Name | Formula | Source Tables | Grain | Unit |
|---|---|---|---|---|---|
| `KPI-COM-01` | **Revenue by Customer Tier** | `SUM(billed_amount)` grouped by `customers.customer_category` | `dispatch_records`, `customer_orders`, `customers` | Tier / Annual | `CURRENCY` |
| `KPI-COM-02` | **Average Discount by Tier (%)** | `SUM(order_items.discount_amount) / SUM(ordered_quantity * list_unit_price) × 100` | `order_items`, `customer_orders`, `customers` | Tier / Annual | `PERCENT` |
| `KPI-COM-03` | **Unbilled Order Backlog** | `SUM(active order_items.line_total) − SUM(active dispatch_records.billed_amount)` | `customer_orders`, `order_items`, `dispatch_records` | Cutoff | `CURRENCY` |
| `KPI-COM-04` | **On-Time Delivery Rate (%)** | `COUNT(dispatches WHERE delivery_date <= required_delivery_date) / COUNT(delivered) × 100` | `dispatch_records`, `customer_orders` | Annual / H1 | `PERCENT` |

---

## 3. Production, Quality & Inventory KPIs

| KPI ID | KPI Name | Formula | Source Tables | Grain | Unit |
|---|---|---|---|---|---|
| `KPI-OPS-01` | **Finished Output (MT)** | `SUM(production_records.accepted_quantity * products.unit_weight_kg) / 1000` | `production_records`, `products` | Monthly / Annual | `MT` |
| `KPI-OPS-02` | **Capacity Utilisation (%)** | `Finished Output MT / (100 × months_in_period) × 100` | `production_records`, `products` | Monthly / Annual | `PERCENT` |
| `KPI-OPS-03` | **First-Pass Acceptance Rate (%)** | `SUM(accepted_quantity) / SUM(actual_quantity) × 100` | `production_records` | Monthly / Annual | `PERCENT` |
| `KPI-OPS-04` | **Pending Rework Quantity** | `SUM(pending_rework_quantity)` | `production_records` | Cutoff | `BOXES` |
| `KPI-OPS-05` | **Raw-Material Balance (as of `D`)** | `opening + SUM(accepted_proc <= D) − SUM(usage <= D) + SUM(adjustments <= D)` | `inventory`, `procurement_records`, `production_material_usage`, `inventory_adjustments` | Material / Date | `UNITS` |
| `KPI-QC-01` | **QC Pass Rate (%)** | `SUM(accepted_quantity) / SUM(inspected_quantity) × 100` | `quality_inspections` | Annual / SKU | `PERCENT` |
| `KPI-QC-02` | **Average Moisture (%)** | `AVG(moisture_pct)` | `quality_inspections` | Monthly / Season | `PERCENT` |

---

## 4. Environmental & Sourcing KPIs

| KPI ID | KPI Name | Formula | Source Tables | Grain | Unit |
|---|---|---|---|---|---|
| `KPI-ENV-01` | **Electricity Intensity** | `SUM(electricity_kwh) / Finished Output MT` | `environmental_readings`, `production_records`, `products` | Monthly / Annual | `KWH_PER_MT` |
| `KPI-ENV-02` | **Direct Water Intensity** | `SUM(water_litres_fresh) / Finished Output MT` | `environmental_readings`, `production_records`, `products` | Monthly / Annual | `LITRES_PER_MT` |
| `KPI-ENV-03` | **Scrap Recovery Rate (%)** | `SUM(scrap_recycled_kg) / SUM(scrap_generated_kg) × 100` | `environmental_readings` | Annual / H1 | `PERCENT` |
| `KPI-ENV-04` | **Recycled-Fibre Board Share (%)** | `SUM(accepted_qty WHERE recycled_content_pct = 100) / SUM(accepted_qty board) × 100` | `procurement_records`, `raw_materials` | Annual / H1 | `PERCENT` |

---

## 5. Reporting-Period Discipline

- Always label `2026-01-01` to `2026-06-30` as **`2026 H1 (6 months)`**.
- Never compare raw `2026 H1` INR/MT/box totals against full-year `2022–2025` totals; use **`2026 H1` vs. `2025 H1`**, ratio KPIs, or clearly marked annualised run-rates.
- `ground_truth_metrics` stores exact `measurement_period_start` and `measurement_period_end` for every benchmark row.
