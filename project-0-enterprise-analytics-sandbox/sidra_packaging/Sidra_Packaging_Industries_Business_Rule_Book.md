# Sidra Packaging Industries — Business Rule Book

**Document ID:** `SIDRA-PACK-DOC-002`  
**Version:** `1.0`  
**Status:** Approved Documentation Baseline  
**Scope:** Authoritative operational, accounting, and data-integrity rules for deterministic data generation and analytical validation.

---

## 1. Procurement & Supplier Rules

- **BR-PROC-01 — Valid Supplier & Material:** Every procurement record must reference an existing `supplier_id` and `material_id`, with `ordered_quantity > 0`.
- **BR-PROC-02 — Receipt & Inspection Bounds:** `received_quantity <= ordered_quantity` (unless amended). Once inspection is complete, **`accepted_quantity + rejected_quantity == received_quantity`** (`<=` only while inspection is pending).
- **BR-PROC-03 — Reject Exclusion:** Rejected/damaged materials at receipt **never enter usable `inventory`**; they remain recorded solely in `procurement_records.rejected_quantity`.
- **BR-PROC-04 — Single-Settlement v1:** Each procurement record uses one nullable `paid_date`. `paid_date IS NULL` indicates unpaid Trade Payable; `paid_date IS NOT NULL` indicates full settlement on that date (no partial supplier instalments in v1).
- **BR-PROC-05 — Recycled-Fibre Evidence:** `recycled_content_pct` and `evidence_doc_ref` reflect supplier-declared documentation only. Never claim Sidra Packaging itself holds FSC CoC certification.

---

## 2. Inventory & Historical Adjustment Rules

- **BR-INV-01 — Narrow Scope of `inventory`:** Stores **raw-material stock balances** (plus rare `MARKETING`/`SHOWCASE` sample boxes). Speculative MTO finished-goods pools are **prohibited**; customer-order finished stock awaiting dispatch is derived from `production_records` minus `dispatch_records`.
- **BR-INV-02 — Opening Baseline:** Each `inventory` row stores `opening_quantity` and `opening_balance_date` (`2022-01-01` or onboarding date).
- **BR-INV-03 — Sparse Dated Adjustments:** Post-receipt damage, shrinkage, count corrections, and showcase issues are recorded as dated signed deltas in `inventory_adjustments` (`quantity_delta`). Single overwrite fields must never be used to represent multiple historical adjustments.
- **BR-INV-04 — Historical Balance Formula (as of date `D`):**
  `usable_raw_stock(D) = opening_quantity + SUM(procurement.accepted_quantity WHERE received_date <= D) − SUM(production_material_usage.quantity_used WHERE usage_date <= D) + SUM(inventory_adjustments.quantity_delta WHERE adjustment_date <= D)`
- **BR-INV-05 — Non-Negative Stock:** `usable_raw_stock(D) >= 0` on every date `D`. Employees are never linked directly to `inventory` records.

---

## 3. Customer Orders & Pricing Rules

- **BR-ORD-01 — Multi-Product Orders:** Every order has a `customer_orders` header and 1+ `order_items` lines (`ordered_quantity > 0`).
- **BR-ORD-02 — Active Pricing & Discounts:** Commercial tiers follow approved soft bands: `SMALL_LOCAL` (`8%–10%` off base list), `MEDIUM` (`3%–6%`), `LARGE_COMMERCIAL` (`0%–2%`). Every active tier must remain above variable cost (no charity/loss-leader defaults).
- **BR-ORD-03 — Order Totals:** `order_items.line_total = ROUND(ordered_quantity * net_unit_price, 2)` and `customer_orders.total_order_value = SUM(order_items.line_total)` for active lines.
- **BR-ORD-04 — Cancellations:** Cancelled orders (`order_status = 'CANCELLED'`) must not trigger new production, must not consume raw stock, and are **excluded** from unbilled backlog.

---

## 4. Production, Scheduling, Quality & Rework Rules

- **BR-PROD-01 — Make-to-Order Link:** `production_records.order_item_id` is populated for all customer-order runs and `NULL` **only** for approved `MARKETING`/`SHOWCASE` runs.
- **BR-PROD-02 — Practical Capacity Ceiling (`100 MT/month` finished-product MT):**
  Production is strictly capped, never forced:
  `run_boxes = min(pending_qty, max_boxes_by_BOM_material, floor(remaining_monthly_capacity_mt * 1000 / unit_weight_kg))`
  Queue priority: `(1) priority_tier` (`URGENT` > `STANDARD`), `(2) required_delivery_date ASC`, `(3) order_date ASC`. Excess demand stays open in `order_items` backlog.
- **BR-PROD-03 — Non-Overlapping Production Equation:**
  **`actual_quantity == accepted_quantity + rejected_quantity + pending_rework_quantity`**
  Reworked units move *out* of `pending_rework_quantity` into `accepted_quantity` or `rejected_quantity` only after re-inspection — **zero double counting**.
- **BR-PROD-04 — Material Usage:** Every production run logs actual BOM consumption in `production_material_usage` using consistent units per `material_id` (`sheets`, `kg`, `litres`), reducing raw-material stock identically.
- **BR-QC-01 — Quality Inspections:** Inspections link to valid `production_records.production_id`, tracking in-house checks (dimensions `±1–2 mm`, moisture `6%–9%`, print, joint integrity) and periodic outsourced ECT/BCT/BF tests. Rejected boxes never enter dispatchable stock.

---

## 5. Dispatch, Invoicing & Payment Rules

- **BR-DISP-01 — Order-Item Dispatch Link:** Every `dispatch_records` row links to both `order_id` and `order_item_id` (matching the same order) with `dispatched_quantity > 0`.
- **BR-DISP-02 — Dispatch Cap:** Per `order_item_id`:
  `SUM(dispatch_records.dispatched_quantity) <= SUM(production_records.accepted_quantity) <= order_items.ordered_quantity`
- **BR-DISP-03 — Dispatch-Level Invoicing:** Revenue is recognised **only upon dispatch**, using `dispatch_records.billed_amount = ROUND(dispatched_quantity * order_item.net_unit_price, 2)`, with `invoice_ref`, `invoice_date`, and `due_date = invoice_date + credit_days`.
- **BR-PAY-01 — Order-Dispatch Payment Integrity:** Whenever `customer_payments.dispatch_id IS NOT NULL`, `customer_payments.order_id` **must equal** `dispatch_records.order_id`.
- **BR-PAY-02 — Payment Date Sequencing:**
  - `ADVANCE`: `payment_date >= customer_orders.order_date` (`dispatch_id IS NULL`).
  - `PARTIAL` / `FINAL_SETTLEMENT`: `payment_date >= dispatch_records.invoice_date` (`dispatch_id IS NOT NULL`).
- **BR-PAY-03 — Deterministic FIFO Advance Allocation:**
  For each order, sort dispatches by `(invoice_date, dispatch_id)`. Apply available `ADVANCE` pool chronologically:
  - `applied_advance_i = MIN(remaining_advance_pool, dispatch_i.billed_amount)`
  - `invoice_balance_i = MAX(0, dispatch_i.billed_amount − applied_advance_i − SUM(non_advance_payments_for_dispatch_i))`
  - Unapplied remainder stays **Customer Advances (Contract Liability)**, strictly separate from **Trade Receivables (AR)**.

---

## 6. Expenses, Scrap Recovery, Capital & Cash-Flow Rules

- **BR-EXP-01 — Pure `expenses` Table:** Contains operating expenses (`LABOUR`, `RENT`, `ELECTRICITY`, `WATER`, `MAINTENANCE`, `TRANSPORT`, `ADMIN`, `QUALITY_TESTING`), non-cash `DEPRECIATION`, `TAX`, and negative credit tag `SCRAP_RECOVERY`. **Never** store equity, loans, principal repayments, interest payments, or CapEx in `expenses`.
- **BR-EXP-02 — Single-Settlement v1:** Nullable `paid_date` (`NULL` = unpaid accrued expense; non-null = fully settled).
- **BR-FIN-01 — Scrap Recovery Treatment:** Baled trim scrap sold to paper mills is tagged `SCRAP_RECOVERY` (cost-reduction credit, **excluded** from box-sales revenue). KPI reports expose both Gross Board Cost and Net Material Cost.
- **BR-FIN-02 — Capital & Financing Events:** All opening cash (`OPENING_CASH`), `EQUITY_INFUSION`, `LOAN_DISBURSEMENT`, `CAPEX`, `LOAN_PRINCIPAL_REPAYMENT`, and `LOAN_INTEREST_PAYMENT` rows live exclusively in `capital_and_financing_events`.
- **BR-CF-01 — Direct Cash-Flow Identity (Exact to ₹0.00):**
  - `OCF` = Customer collections (`customer_payments`) − Supplier paid (`procurement_records`) − Operating expenses paid (`expenses`, excl. `TAX`/`DEPRECIATION`/`SCRAP_RECOVERY`) + `SCRAP_RECOVERY` cash − `TAX` paid.
  - `ICF` = `− CAPEX` (`capital_and_financing_events`).
  - `FCF` = Equity + Loan disbursements − Principal − Interest (`capital_and_financing_events`).
  - **`Closing Cash = Opening Cash + OCF + ICF + FCF`** (FIFO advance allocation is non-cash; every cash item counted exactly once).

---

## 7. Environmental & Reporting Period Rules

- **BR-ENV-01 — Physical vs. Financial Separation:** `environmental_readings` records monthly physical units (`electricity_kwh`, `water_litres_fresh`, `scrap_generated_kg`, `scrap_recycled_kg`) independently from INR bills in `expenses`.
- **BR-REP-01 — H1 2026 Partial Period:** `2026-01-01` to `2026-06-30` is **`2026 H1 (6 months)`**. Never compare its raw totals directly against full-year `2022–2025` totals; use `H1 2025`, ratios, or clearly labelled annualised run-rates.
