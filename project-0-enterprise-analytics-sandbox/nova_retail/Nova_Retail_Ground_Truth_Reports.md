# Nova Retail Ltd. — Project 0 Ground-Truth & Final Audit Report

**Version:** 1.2 (Updated for executed Option A `IST` `Asia/Kolkata` `ground_truth_metrics` benchmarks in BigQuery; builds on Version 1.1)  
**Status:** FINAL — APPROVED FOR PORTFOLIO USE (BigQuery `ground_truth_metrics` Option A IST benchmarks executed and verified)  

## 1. Purpose

This report records the final validation of the Nova Retail Project 0
analytical sandbox before release to the next stage of the Enterprise AI
Analytics Platform.

The audit confirms that the deployed BigQuery environment, enterprise data,
metadata, business rules, KPI framework, and ground-truth benchmarks remain
consistent with the approved Project 0 design.

## 2. Final Reference Set

The final audit is based on the approved Project 0 artifacts:

- Company Profile
- Stakeholder Registry
- Database Schema
- Data Dictionary
- Business Rule Book
- KPI Framework
- Metadata Catalog
- Final Enterprise CSV Dataset
- `nova_retail.ground_truth_metrics`

## 3. Final Sandbox Components

### BigQuery Operational Database

The deployed operational sandbox contains the nine approved enterprise
tables:

```text
stores
products
customers
vendors
orders
order_items
returns
inventory
purchase_orders
```

### Ground-Truth Benchmark Table

The deployed sandbox also contains:

```text
ground_truth_metrics
```

This table stores the eight approved enterprise-level KPI benchmark results.

## 4. Final Expected Row Counts

| Table | Expected Rows |
|---|---:|
| `stores` | 9 |
| `products` | 45 |
| `customers` | 5,000 |
| `vendors` | 20 |
| `orders` | 35,000 |
| `order_items` | 95,000 |
| `returns` | 6,641 |
| `inventory` | 405 |
| `purchase_orders` | 2,500 |
| `ground_truth_metrics` | 8 |

### Verified BigQuery Environment & Dataset Date Coverage

Reconciled against live BigQuery dataset `portfolio-2-enterprise-ai.nova_retail` (location: `US`). Physical `TIMESTAMP` columns store `UTC` instants, while business reporting dates follow India Standard Time (`IST`, `Asia/Kolkata`, `UTC+05:30`):

| Table | Date / Timestamp Field | UTC Min Date | UTC Max Date | IST (`Asia/Kolkata`) Min Date | IST (`Asia/Kolkata`) Max Date | Coverage Notes |
|---|---|---:|---:|---:|---:|---|
| `customers` | `signup_date` (`TIMESTAMP`) | `2024-01-01` | `2026-06-30` | `2024-01-01` | `2026-07-01` | All `5,000` customer records |
| `orders` | `order_timestamp` (`TIMESTAMP`) | `2024-01-01` | `2026-06-30` | `2024-01-01` | `2026-07-01` | Partitioned by `UTC` `DATE(order_timestamp)`; `10,710` orders shift date in `IST`, including `25` orders (`20` `FULFILLED`) on `2026-07-01` `IST` |
| `returns` | `return_date` (`DATE`) | `2024-01-04` | `2026-06-30` | `2024-01-04` | `2026-06-30` | Pure `DATE` column across `6,641` returns (not timezone-shifted) |
| `purchase_orders` | `po_date` (`TIMESTAMP`) | `2023-12-15` | `2026-06-30` | `2023-12-15` | `2026-06-30` | Partitioned by `UTC` `DATE(po_date)` across `2,500` POs |
| `purchase_orders` | `expected_delivery_date` (`DATE`) | `2023-12-24` | `2026-07-16` | `2023-12-24` | `2026-07-16` | Pure `DATE` column (scheduled delivery window) |
| `purchase_orders` | `actual_delivery_date` (`TIMESTAMP`) | `2023-12-23` | `2026-06-30` | `2023-12-23` | `2026-07-01` | Completed deliveries; `77` shift date in `IST` (`6` on `2026-07-01` `IST`) |
| `inventory` | `last_restock_date` (`DATE`) | `2026-05-03` | `2026-06-30` | `2026-05-03` | `2026-06-30` | Pure `DATE` snapshot as of `2026-06-30` (`405` rows) |

## 5. Ground-Truth Benchmark Set

The deployed ground-truth table (`portfolio-2-enterprise-ai.nova_retail.ground_truth_metrics`, 8 columns) holds the eight enterprise-level KPI records (`entity_id = NULL`) calculated under the approved **IST (`Asia/Kolkata`)** Option A Full-Dataset KPI definitions (`Nova_Retail_KPI_Framework.md v4.3`). The approved BigQuery `UPDATE` statements were executed and verified against live recalculations (`abs_diff = 0.0` across all 8 rows), and the deployed benchmark values and measurement periods are recorded below alongside the fixed-cutoff (`… to 2026-06-30` IST) sensitivity comparison:

| KPI ID | KPI Name | Deployed IST Full-Dataset Period | Deployed BigQuery Value (IST) | Pre-IST Baseline Period (UTC) | Pre-IST Baseline Value (UTC) | IST Fixed-Cutoff Reference (`… to 2026-06-30` IST) | Unit |
|---|---|---|---|---|---:|---:|---|
| `KPI-FIN-01` | Gross Profit Margin | `2024-01-01` to `2026-07-01` | `27.7061258` | `2024-01-01` to `2026-06-30` | `27.7061258` | `27.7060108` | PERCENT |
| `KPI-FIN-02` | Average Order Value | `2024-01-01` to `2026-07-01` | `21077.520420924` | `2024-01-01` to `2026-06-30` | `21077.520420924` | `21069.929728457` | CURRENCY |
| `KPI-FIN-03` | Net Revenue Realization Rate | `2024-01-01` to `2026-07-01` | `93.300169` | `2024-01-01` to `2026-06-30` | `93.300169` | `93.294629` | PERCENT |
| `KPI-OPS-01` | Inventory Stock Value | `2026-06-30` to `2026-06-30` | `117201087.39` | `2026-06-30` to `2026-06-30` | `117201087.39` | `117201087.39` | CURRENCY |
| `KPI-OPS-02` | Vendor Lead-Time Compliance Rate | `2023-12-23` to `2026-07-01` | `72.296476306196837` | `2023-12-23` to `2026-06-30` | `72.458485216686924` | `72.31019082419813` | PERCENT |
| `KPI-OPS-03` | Current Stockout Rate | `2026-06-30` to `2026-06-30` | `0.0` | `2026-06-30` to `2026-06-30` | `0.0` | `0.0` | PERCENT |
| `KPI-CUST-01` | Approved Product Return Record Rate | `2024-01-01` to `2026-07-01` | `5.9771474896199646` | `2024-01-01` to `2026-06-30` | `5.9771474896199646` | `5.981734659196808` | PERCENT |
| `KPI-CUST-02` | E-Commerce Order Fulfillment Rate | `2024-01-01` to `2026-07-01` | `92.514124293785315` | `2024-01-01` to `2026-06-30` | `92.514124293785315` | `92.53403141361257` | PERCENT |

> **Approved Reporting & KPI Conventions:** All `CURRENCY` benchmarks (`KPI-FIN-02`, `KPI-OPS-01`) are denominated in Indian Rupee (`INR` / `₹`). Approved business timezone is India Standard Time (`IST`, `Asia/Kolkata`), and the fiscal calendar is Calendar Year (January–December: `Q1` Jan–Mar, `Q2` Apr–Jun, `Q3` Jul–Sep, `Q4` Oct–Dec; `H1` Jan–Jun, `H2` Jul–Dec). `Net Banking` is retained as a valid documented payment method (`0` live rows). All KPI date proxies (`B1`), event-date `KPI-CUST-01` basis (`B2`), and gross-of-returns/`BR-SALES-06` return treatments (`B3`) are finalised in `Nova_Retail_KPI_Framework.md` (`v4.3`). The Option A `IST` Full-Dataset `UPDATE` on `ground_truth_metrics` has been executed and verified in BigQuery (see `AI_Facing_Source_Document_Inventory.md`, Section 10).

The benchmark values are stored permanently in
`nova_retail.ground_truth_metrics` and can be used by later AI systems as
known-correct reference results.

## 6. Final Audit Method

The final Project 0 audit was performed through a read-only BigQuery SQL
audit script:

```text
nova_retail_audit_queries.sql
```

The SQL audit checks the deployed environment across the following areas:

```text
Table existence and row counts
Schema parity
Primary-key uniqueness
Foreign-key integrity
Controlled business values
Business-rule boundaries
Financial reconciliation
Approved-return refund reconciliation
Ground-truth KPI reconciliation
Metadata presence
```

The SQL audit was executed successfully in the deployed BigQuery sandbox.

No database tables or business data are modified by the audit queries.

## 7. Audit Result

### Overall Status

```text
PASS — FINAL SQL AUDIT EXECUTED SUCCESSFULLY
```

The BigQuery audit completed successfully with all audit statements executing
without SQL errors.

The final audit therefore provides the SQL-based evidence for Project 0
readiness.

## 8. Final Readiness Position

Project 0 is considered ready for the next platform stage because:

```text
Approved enterprise tables are deployed
+
Final CSV data is loaded
+
Schema and metadata are deployed
+
Business rules are documented
+
KPI framework is finalized
+
Ground-truth benchmarks are stored
+
Final SQL audit has executed successfully
```

The final sandbox is therefore ready to serve as the governed enterprise
environment for Project 1 and the later AI analytics systems.

## 9. Final Project 0 Audit Deliverables

```text
Project-0/
├── docs/
│   └── Ground_Truth_Reports.md
│
└── sql/
    └── nova_retail_audit_queries.sql
```

The Python audit script is intentionally excluded from the final Project 0
deliverables. The final readiness audit is represented by the BigQuery SQL
audit and this ground-truth report.

## 10. Interpretation

The purpose of the final audit is not to redesign the Nova Retail database.

It is to establish that the deployed sandbox still represents the approved
enterprise structure and that the trusted ground-truth benchmark layer is
available for later AI validation.

This completes the Project 0 final audit and ground-truth release stage.
