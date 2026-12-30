# Sidra Packaging Industries — Data Dictionary

**Document ID:** `SIDRA-PACK-DOC-003`  
**Version:** `1.0`  
**Status:** Approved Documentation Baseline  
**Total Tables:** `19` (`18` operational/financial + `1` standalone `ground_truth_metrics`)

---

## 1. `suppliers`
Master list of corrugated board sheet and consumable suppliers.

| Column | Type | Mode | Key | Allowed Values / Business Meaning |
|---|---|---|---|---|
| `supplier_id` | `STRING` | `REQUIRED` | PK | Unique supplier ID (e.g., `SUP-001`). |
| `supplier_name` | `STRING` | `REQUIRED` | | Registered supplier business name. |
| `contact_person` | `STRING` | `NULLABLE` | | Primary contact name. |
| `phone` | `STRING` | `NULLABLE` | | Synthetic contact number. |
| `email` | `STRING` | `NULLABLE` | | Synthetic contact email. |
| `address` | `STRING` | `NULLABLE` | | Supplier city/industrial address. |
| `supplier_category` | `STRING` | `REQUIRED` | | `BOARD_SHEETS`, `ADHESIVE`, `INK`, `STITCHING_WIRE`, `PACKAGING_CONSUMABLES`. |
| `registration_date` | `DATE` | `REQUIRED` | | Date onboarded (staggered over growth period). |
| `supplier_status` | `STRING` | `REQUIRED` | | `ACTIVE`, `INACTIVE`. |

---

## 2. `raw_materials`
Corrugated board sheets and conversion consumables.

| Column | Type | Mode | Key | Allowed Values / Business Meaning |
|---|---|---|---|---|
| `material_id` | `STRING` | `REQUIRED` | PK | Unique material ID (`MAT-001`). |
| `material_name` | `STRING` | `REQUIRED` | | Material display name. |
| `material_category` | `STRING` | `REQUIRED` | | `CORRUGATED_BOARD`, `ADHESIVE`, `INK`, `STITCHING_WIRE`, `STRAPPING`. |
| `material_description` | `STRING` | `NULLABLE` | | Brief material description. |
| `unit_of_measure` | `STRING` | `REQUIRED` | | `SHEETS`, `KG`, `LITRES`, `ROLLS`. |
| `material_specification` | `STRING` | `NULLABLE` | | Sheet size (`mm`), ply, GSM/BF, or grade. |
| `recycled_content_pct` | `FLOAT64` | `NULLABLE` | | Supplier-declared recovered-fibre % (e.g., `100.0` for target board). |
| `evidence_doc_ref` | `STRING` | `NULLABLE` | | Supplier declaration/certificate reference (no FSC CoC claim). |
| `material_status` | `STRING` | `REQUIRED` | | `ACTIVE`, `INACTIVE`. |

---

## 3. `employees`
Workforce master with staggered joining dates reflecting gradual growth.

| Column | Type | Mode | Key | Allowed Values / Business Meaning |
|---|---|---|---|---|
| `employee_id` | `STRING` | `REQUIRED` | PK | Unique employee ID (`EMP-001`). |
| `employee_name` | `STRING` | `REQUIRED` | | Synthetic employee name. |
| `department` | `STRING` | `REQUIRED` | | `PRODUCTION`, `QUALITY`, `STORE`, `SALES`, `DISPATCH`, `ACCOUNTS`, `ADMIN`. |
| `designation` | `STRING` | `REQUIRED` | | Job title (e.g., Machine Operator, QC Inspector, Plant Supervisor). |
| `employment_type` | `STRING` | `REQUIRED` | | `PERMANENT`, `TEMPORARY`, `CONTRACT`. |
| `joining_date` | `DATE` | `REQUIRED` | | Staggered joining date (`2022-01-01` onward). |
| `phone` | `STRING` | `NULLABLE` | | Synthetic contact number. |
| `employee_status` | `STRING` | `REQUIRED` | | `ACTIVE`, `INACTIVE`. |

---

## 4. `customers`
Business customers across internal commercial pricing tiers.

| Column | Type | Mode | Key | Allowed Values / Business Meaning |
|---|---|---|---|---|
| `customer_id` | `STRING` | `REQUIRED` | PK | Unique customer ID (`CUST-001`). |
| `customer_name` | `STRING` | `REQUIRED` | | Synthetic business name. |
| `customer_category` | `STRING` | `REQUIRED` | | `SMALL_LOCAL`, `MEDIUM`, `LARGE_COMMERCIAL` (internal tier, not statutory MSME). |
| `contact_person` | `STRING` | `NULLABLE` | | Primary buyer contact. |
| `phone` | `STRING` | `NULLABLE` | | Synthetic contact number. |
| `email` | `STRING` | `NULLABLE` | | Synthetic contact email. |
| `address` | `STRING` | `NULLABLE` | | Business address. |
| `registration_date` | `DATE` | `REQUIRED` | | Staggered onboarding date. |
| `customer_status` | `STRING` | `REQUIRED` | | `ACTIVE`, `INACTIVE`. |

---

## 5. `products`
Corrugated cardboard box catalogue with consistent weight metadata for MT scheduling.

| Column | Type | Mode | Key | Allowed Values / Business Meaning |
|---|---|---|---|---|
| `product_id` | `STRING` | `REQUIRED` | PK | Unique SKU ID (`PROD-001`). |
| `product_name` | `STRING` | `REQUIRED` | | Box design name. |
| `product_description` | `STRING` | `NULLABLE` | | Brief box description. |
| `length_mm` | `FLOAT64` | `REQUIRED` | | Inner box length (`mm`). |
| `width_mm` | `FLOAT64` | `REQUIRED` | | Inner box width (`mm`). |
| `height_mm` | `FLOAT64` | `REQUIRED` | | Inner box height (`mm`). |
| `ply_type` | `STRING` | `REQUIRED` | | `3_PLY`, `5_PLY`. |
| `thickness_mm` | `FLOAT64` | `REQUIRED` | | Board thickness (`mm`). |
| `strength_grade` | `STRING` | `REQUIRED` | | E.g., `18_BF`, `22_BF`, `ECT_32`. |
| `unit_weight_kg` | `FLOAT64` | `REQUIRED` | | Finished box weight (`kg`) — drives MT capacity calculations. |
| `printing_required` | `BOOL` | `REQUIRED` | | `TRUE` if flexographic printing required. |
| `product_status` | `STRING` | `REQUIRED` | | `ACTIVE`, `INACTIVE`. |

---

## 6. `procurement_records`
Individual raw-material purchase lines with receipt inspection and single-settlement `paid_date`.

| Column | Type | Mode | Key | Allowed Values / Business Meaning |
|---|---|---|---|---|
| `procurement_id` | `STRING` | `REQUIRED` | PK | Unique purchase-line ID. |
| `supplier_id` | `STRING` | `REQUIRED` | FK | References `suppliers.supplier_id`. |
| `material_id` | `STRING` | `REQUIRED` | FK | References `raw_materials.material_id`. |
| `purchase_reference` | `STRING` | `REQUIRED` | | PO/invoice reference (shared across lines of one PO). |
| `order_date` | `DATE` | `REQUIRED` | | PO issue date. |
| `expected_delivery_date` | `DATE` | `REQUIRED` | | Agreed delivery date. |
| `received_date` | `DATE` | `NULLABLE` | | Actual receipt date. |
| `paid_date` | `DATE` | `NULLABLE` | | Single-settlement cash outflow date (`NULL` = unpaid payable). |
| `ordered_quantity` | `FLOAT64` | `REQUIRED` | | Ordered quantity (`> 0`). |
| `received_quantity` | `FLOAT64` | `REQUIRED` | | Quantity received (`<= ordered_quantity`). |
| `accepted_quantity` | `FLOAT64` | `REQUIRED` | | Quantity accepted into usable stock. |
| `rejected_quantity` | `FLOAT64` | `REQUIRED` | | Rejected at receipt (never enters stock). |
| `unit_purchase_price` | `FLOAT64` | `REQUIRED` | | Purchase price per unit (`INR`). |
| `total_purchase_cost` | `FLOAT64` | `REQUIRED` | | Total line cost (`INR`). |
| `procurement_status` | `STRING` | `REQUIRED` | | `PENDING`, `PARTIALLY_RECEIVED`, `COMPLETED`, `CANCELLED`. |

---

## 7. `inventory`
Narrow opening/current balance table for **raw materials** and rare **marketing/showcase samples** (never MTO customer-order pools).

| Column | Type | Mode | Key | Allowed Values / Business Meaning |
|---|---|---|---|---|
| `inventory_id` | `STRING` | `REQUIRED` | PK | Unique inventory record ID. |
| `material_id` | `STRING` | `NULLABLE` | FK | References `raw_materials.material_id` (mutually exclusive with `product_id`). |
| `product_id` | `STRING` | `NULLABLE` | FK | References `products.product_id` (only for `MARKETING`/`SHOWCASE`). |
| `inventory_type` | `STRING` | `REQUIRED` | | `RAW_MATERIAL`, `FINISHED_SAMPLE`. |
| `inventory_purpose` | `STRING` | `REQUIRED` | | `PRODUCTION`, `MARKETING`, `SHOWCASE`. |
| `opening_quantity` | `FLOAT64` | `REQUIRED` | | Baseline quantity on `opening_balance_date`. |
| `opening_balance_date` | `DATE` | `REQUIRED` | | Baseline date (e.g., `2022-01-01`). |
| `available_quantity` | `FLOAT64` | `REQUIRED` | | Current usable quantity (`>= 0`). |
| `reserved_quantity` | `FLOAT64` | `REQUIRED` | | Quantity reserved (`>= 0`). |
| `last_updated` | `DATE` | `REQUIRED` | | Latest update date. |

---

## 8. `inventory_adjustments`
Sparse dated table for post-receipt damage, shrinkage, count corrections, and showcase issues.

| Column | Type | Mode | Key | Allowed Values / Business Meaning |
|---|---|---|---|---|
| `adjustment_id` | `STRING` | `REQUIRED` | PK | Unique adjustment ID. |
| `inventory_id` | `STRING` | `REQUIRED` | FK | References `inventory.inventory_id`. |
| `adjustment_date` | `DATE` | `REQUIRED` | | Exact date of adjustment. |
| `adjustment_type` | `STRING` | `REQUIRED` | | `DAMAGE`, `SHRINKAGE`, `COUNT_CORRECTION`, `SHOWCASE_ISSUE`. |
| `quantity_delta` | `FLOAT64` | `REQUIRED` | | Signed change (negative for damage/loss). |
| `reason` | `STRING` | `REQUIRED` | | Brief audit justification. |
| `recorded_by_employee_id` | `STRING` | `NULLABLE` | FK | References `employees.employee_id`. |

---

## 9. `customer_orders`
Commercial order header with priority and credit terms.

| Column | Type | Mode | Key | Allowed Values / Business Meaning |
|---|---|---|---|---|
| `order_id` | `STRING` | `REQUIRED` | PK | Unique order ID (`ORD-0001`). |
| `customer_id` | `STRING` | `REQUIRED` | FK | References `customers.customer_id`. |
| `handled_by_employee_id` | `STRING` | `REQUIRED` | FK | References `employees.employee_id`. |
| `order_date` | `DATE` | `REQUIRED` | | Order placement date. |
| `required_delivery_date` | `DATE` | `REQUIRED` | | Requested delivery date. |
| `priority_tier` | `STRING` | `REQUIRED` | | `URGENT`, `STANDARD`. |
| `credit_days` | `INT64` | `REQUIRED` | | Agreed credit window (`0`, `15`, `30`, `45`, `60`). |
| `order_status` | `STRING` | `REQUIRED` | | `PENDING`, `CONFIRMED`, `IN_PRODUCTION`, `PARTIALLY_DISPATCHED`, `COMPLETED`, `CANCELLED`. |
| `subtotal` | `FLOAT64` | `REQUIRED` | | Gross order value before discount (`INR`). |
| `discount_amount` | `FLOAT64` | `REQUIRED` | | Total discount (`INR`). |
| `total_order_value` | `FLOAT64` | `REQUIRED` | | Net order value (`SUM(order_items.line_total)`). |
| `payment_status` | `STRING` | `REQUIRED` | | `PENDING`, `PARTIAL`, `PAID`. |
| `order_notes` | `STRING` | `NULLABLE` | | Optional notes. |

---

## 10. `order_items`
Individual box lines within a customer order.

| Column | Type | Mode | Key | Allowed Values / Business Meaning |
|---|---|---|---|---|
| `order_item_id` | `STRING` | `REQUIRED` | PK | Unique order line ID. |
| `order_id` | `STRING` | `REQUIRED` | FK | References `customer_orders.order_id`. |
| `product_id` | `STRING` | `REQUIRED` | FK | References `products.product_id`. |
| `ordered_quantity` | `INT64` | `REQUIRED` | | Boxes ordered (`> 0`). |
| `list_unit_price` | `FLOAT64` | `REQUIRED` | | Base commercial list price (`INR`/box). |
| `discount_amount` | `FLOAT64` | `REQUIRED` | | Line-level discount (`INR`). |
| `net_unit_price` | `FLOAT64` | `REQUIRED` | | Effective agreed price per box (`INR`). |
| `line_total` | `FLOAT64` | `REQUIRED` | | `ROUND(ordered_quantity * net_unit_price, 2)`. |

---

## 11. `production_records`
Manufacturing runs linked to `order_item_id` (MTO) with non-overlapping rework tracking.

| Column | Type | Mode | Key | Allowed Values / Business Meaning |
|---|---|---|---|---|
| `production_id` | `STRING` | `REQUIRED` | PK | Unique production run ID. |
| `product_id` | `STRING` | `REQUIRED` | FK | References `products.product_id`. |
| `order_id` | `STRING` | `NULLABLE` | FK | References `customer_orders.order_id` (`NULL` only for showcase runs). |
| `order_item_id` | `STRING` | `NULLABLE` | FK | References `order_items.order_item_id` (`NULL` only for showcase runs). |
| `production_date` | `DATE` | `REQUIRED` | | Date of production run. |
| `planned_quantity` | `INT64` | `REQUIRED` | | Planned box output (`> 0`). |
| `actual_quantity` | `INT64` | `REQUIRED` | | Total output before acceptance/rejection. |
| `accepted_quantity` | `INT64` | `REQUIRED` | | Passed final QC (`>= 0`). |
| `rejected_quantity` | `INT64` | `REQUIRED` | | Scrapped output (`>= 0`). |
| `pending_rework_quantity` | `INT64` | `REQUIRED` | | Awaiting re-inspection (`actual = accepted + rejected + pending_rework`). |
| `production_status` | `STRING` | `REQUIRED` | | `PLANNED`, `IN_PROGRESS`, `COMPLETED`. |
| `production_notes` | `STRING` | `NULLABLE` | | Optional run notes. |

---

## 12. `production_material_usage`
Actual raw materials consumed per production run.

| Column | Type | Mode | Key | Allowed Values / Business Meaning |
|---|---|---|---|---|
| `usage_id` | `STRING` | `REQUIRED` | PK | Unique usage record ID. |
| `production_id` | `STRING` | `REQUIRED` | FK | References `production_records.production_id`. |
| `material_id` | `STRING` | `REQUIRED` | FK | References `raw_materials.material_id`. |
| `quantity_used` | `FLOAT64` | `REQUIRED` | | Actual quantity consumed (`> 0`). |
| `unit_of_measure` | `STRING` | `REQUIRED` | | Matches `raw_materials.unit_of_measure`. |
| `usage_date` | `DATE` | `REQUIRED` | | Date consumed. |

---

## 13. `quality_inspections`
Quality inspection events and corrugated-box test results.

| Column | Type | Mode | Key | Allowed Values / Business Meaning |
|---|---|---|---|---|
| `inspection_id` | `STRING` | `REQUIRED` | PK | Unique inspection ID. |
| `production_id` | `STRING` | `REQUIRED` | FK | References `production_records.production_id`. |
| `inspection_date` | `DATE` | `REQUIRED` | | Date inspected. |
| `inspected_quantity` | `INT64` | `REQUIRED` | | Boxes inspected (`> 0`). |
| `accepted_quantity` | `INT64` | `REQUIRED` | | Passed boxes. |
| `rejected_quantity` | `INT64` | `REQUIRED` | | Failed boxes. |
| `moisture_pct` | `FLOAT64` | `NULLABLE` | | Measured board moisture % (`6%–9%` typical). |
| `strength_test_value` | `FLOAT64` | `NULLABLE` | | Periodic outsourced ECT/BF result where tested. |
| `strength_test_unit` | `STRING` | `NULLABLE` | | `KN_PER_M`, `BF`, `KGF`. |
| `inspection_result` | `STRING` | `REQUIRED` | | `PASS`, `FAIL`, `PARTIAL_ACCEPTANCE`. |
| `defect_description` | `STRING` | `NULLABLE` | | Observed defect (e.g., crease crack, glue lift, print smudge). |
| `corrective_action` | `STRING` | `NULLABLE` | | Rework/adjustment action taken. |

---

## 14. `dispatch_records`
Dispatch events with **dispatch-level invoicing** and exact `order_item_id` link.

| Column | Type | Mode | Key | Allowed Values / Business Meaning |
|---|---|---|---|---|
| `dispatch_id` | `STRING` | `REQUIRED` | PK | Unique dispatch ID. |
| `order_id` | `STRING` | `REQUIRED` | FK | References `customer_orders.order_id`. |
| `order_item_id` | `STRING` | `REQUIRED` | FK | References `order_items.order_item_id`. |
| `handled_by_employee_id` | `STRING` | `REQUIRED` | FK | References `employees.employee_id`. |
| `dispatch_date` | `DATE` | `REQUIRED` | | Actual dispatch date. |
| `delivery_reference` | `STRING` | `REQUIRED` | | LR / delivery challan reference. |
| `invoice_ref` | `STRING` | `REQUIRED` | | Dispatch invoice number. |
| `invoice_date` | `DATE` | `REQUIRED` | | Date invoice recognised (`>= dispatch_date`). |
| `due_date` | `DATE` | `REQUIRED` | | `invoice_date + credit_days`. |
| `dispatched_quantity` | `INT64` | `REQUIRED` | | Boxes dispatched (`> 0`). |
| `billed_amount` | `FLOAT64` | `REQUIRED` | | `ROUND(dispatched_quantity * net_unit_price, 2)`. |
| `delivery_status` | `STRING` | `REQUIRED` | | `IN_TRANSIT`, `DELIVERED`, `FAILED`. |
| `delivery_date` | `DATE` | `NULLABLE` | | Actual delivery date. |
| `dispatch_notes` | `STRING` | `NULLABLE` | | Optional notes. |

---

## 15. `customer_payments`
Cash collections supporting advances, partial payments, and final settlements.

| Column | Type | Mode | Key | Allowed Values / Business Meaning |
|---|---|---|---|---|
| `payment_id` | `STRING` | `REQUIRED` | PK | Unique payment ID. |
| `order_id` | `STRING` | `REQUIRED` | FK | References `customer_orders.order_id`. |
| `dispatch_id` | `STRING` | `NULLABLE` | FK | References `dispatch_records.dispatch_id` (`NULL` only for `ADVANCE`). |
| `payment_date` | `DATE` | `REQUIRED` | | Actual cash collection date. |
| `amount_paid` | `FLOAT64` | `REQUIRED` | | Cash collected (`> 0`, `INR`). |
| `payment_type` | `STRING` | `REQUIRED` | | `ADVANCE`, `PARTIAL`, `FINAL_SETTLEMENT`. |
| `payment_method` | `STRING` | `REQUIRED` | | `UPI`, `NEFT_RTGS`, `BANK_TRANSFER`, `CHEQUE`, `CASH`. |
| `payment_reference` | `STRING` | `REQUIRED` | | Bank/UTR/receipt reference. |

---

## 16. `expenses`
Pure operating expenses, non-cash `DEPRECIATION`, `TAX`, and `SCRAP_RECOVERY` credit tag.

| Column | Type | Mode | Key | Allowed Values / Business Meaning |
|---|---|---|---|---|
| `expense_id` | `STRING` | `REQUIRED` | PK | Unique expense ID. |
| `expense_category` | `STRING` | `REQUIRED` | | `LABOUR`, `RENT`, `ELECTRICITY`, `WATER`, `MAINTENANCE`, `TRANSPORT`, `ADMIN`, `QUALITY_TESTING`, `DEPRECIATION`, `TAX`, `SCRAP_RECOVERY`. |
| `expense_description` | `STRING` | `REQUIRED` | | Description of line item. |
| `expense_date` | `DATE` | `REQUIRED` | | Accrual/incurred date. |
| `paid_date` | `DATE` | `NULLABLE` | | Single-settlement cash date (`NULL` = unpaid or non-cash `DEPRECIATION`). |
| `amount` | `FLOAT64` | `REQUIRED` | | Positive `INR` for expenses; **negative** `INR` credit for `SCRAP_RECOVERY`. |
| `incurred_by_employee_id` | `STRING` | `NULLABLE` | FK | References `employees.employee_id`. |
| `approved_by_employee_id` | `STRING` | `NULLABLE` | FK | References `employees.employee_id`. |
| `payment_status` | `STRING` | `REQUIRED` | | `PAID`, `PENDING`, `NON_CASH`. |
| `payment_method` | `STRING` | `NULLABLE` | | `BANK_TRANSFER`, `UPI`, `CASH`, `CHEQUE`, `NONE`. |
| `expense_reference` | `STRING` | `REQUIRED` | | Bill/voucher reference. |

---

## 17. `environmental_readings`
Monthly physical resource & waste measurements (`54` rows for `2022-01` to `2026-06`).

| Column | Type | Mode | Key | Allowed Values / Business Meaning |
|---|---|---|---|---|
| `reading_id` | `STRING` | `REQUIRED` | PK | Unique monthly reading ID. |
| `reading_month` | `DATE` | `REQUIRED` | | First day of month (`YYYY-MM-01`). |
| `electricity_kwh` | `FLOAT64` | `REQUIRED` | | Total electricity consumed (`kWh`). |
| `water_litres_fresh` | `FLOAT64` | `REQUIRED` | | Direct municipal/freshwater used (`litres`). |
| `scrap_generated_kg` | `FLOAT64` | `REQUIRED` | | Total conversion trim & reject scrap (`kg`). |
| `scrap_recycled_kg` | `FLOAT64` | `REQUIRED` | | Scrap baled/sent for paper-mill recycling (`<= scrap_generated_kg`). |
| `notes` | `STRING` | `NULLABLE` | | Seasonal or maintenance context. |

---

## 18. `capital_and_financing_events`
Dated opening cash, equity, CapEx, loan proceeds, principal repayments, and interest payments.

| Column | Type | Mode | Key | Allowed Values / Business Meaning |
|---|---|---|---|---|
| `event_id` | `STRING` | `REQUIRED` | PK | Unique event ID. |
| `event_date` | `DATE` | `REQUIRED` | | Exact cash event date. |
| `event_type` | `STRING` | `REQUIRED` | | `OPENING_CASH`, `EQUITY_INFUSION`, `LOAN_DISBURSEMENT`, `CAPEX`, `LOAN_PRINCIPAL_REPAYMENT`, `LOAN_INTEREST_PAYMENT`. |
| `cash_flow_section` | `STRING` | `REQUIRED` | | `OPENING`, `INVESTING`, `FINANCING`. |
| `cash_direction` | `STRING` | `REQUIRED` | | `INFLOW`, `OUTFLOW`. |
| `amount` | `FLOAT64` | `REQUIRED` | | Strictly positive `INR` amount. |
| `reference` | `STRING` | `REQUIRED` | | Bank/invoice/loan reference. |
| `description` | `STRING` | `REQUIRED` | | Event summary. |

---

## 19. `ground_truth_metrics` *(Standalone Reference Table — Exact 8-Column Parity)*
Matches `nova_retail.ground_truth_metrics` and `sidra_bank.ground_truth_metrics` identically.

| Column | Type | Mode | Key | Allowed Values / Business Meaning |
|---|---|---|---|---|
| `kpi_id` | `STRING` | `NULLABLE` | | KPI identifier (e.g., `KPI-FIN-01`, `KPI-OPS-01`, `KPI-ENV-01`). |
| `kpi_name` | `STRING` | `NULLABLE` | | Approved KPI name from KPI Framework. |
| `measurement_grain` | `STRING` | `NULLABLE` | | `ENTERPRISE`, `ANNUAL`, `HALF_YEAR`. |
| `entity_id` | `STRING` | `NULLABLE` | | Entity ID (`NULL` at enterprise grain). |
| `measurement_period_start` | `DATE` | `NULLABLE` | | Start date of benchmark window. |
| `measurement_period_end` | `DATE` | `NULLABLE` | | End date of benchmark window. |
| `benchmark_value` | `FLOAT64` | `NULLABLE` | | Verified value computed from generated CSVs/BigQuery. |
| `unit` | `STRING` | `NULLABLE` | | `CURRENCY`, `PERCENT`, `MT`, `KWH_PER_MT`, `LITRES_PER_MT`, `DAYS`, `RATIO`. |
