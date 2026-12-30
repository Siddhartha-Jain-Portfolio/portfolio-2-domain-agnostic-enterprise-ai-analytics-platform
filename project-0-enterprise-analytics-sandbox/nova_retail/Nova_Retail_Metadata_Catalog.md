# Nova Retail Ltd. — Enterprise Metadata Catalog

**Version:** 1.3 (Finalised KPI/IST alignment and portfolio status update; builds on Version 1.2 aligned with Live BigQuery `portfolio-2-enterprise-ai.nova_retail`, Database Schema v6.0, and Data Dictionary v9.2)  
**Status:** FINAL — APPROVED FOR PORTFOLIO USE (Reconciled Metadata Catalog)  

## 1. Purpose & Catalog Scope

This document defines the structural metadata and governance information
for the approved Nova Retail database.

It records:

- BigQuery dataset properties
- Enterprise table classification
- Primary keys and foreign-key pathways
- Table grain
- Partitioning and clustering
- Runtime metadata discovery
- Data classification and privacy handling
- Role-Based Access Control (RBAC)
- Metadata governance requirements

The catalog works with the following approved documents:

- **Database Schema** — physical database structure
- **Business Rule Book** — operational and validation rules
- **KPI Framework** — analytical metric definitions
- **Data Dictionary** — column-level business definitions

The Metadata Catalog does not redefine those documents. It provides the
structural and governance metadata needed to understand the database.

---

# 2. BigQuery Dataset Properties & Environment

| Property | Specification |
|---|---|
| GCP Project ID (Current Sandbox) | `portfolio-2-enterprise-ai` |
| Dataset ID | `nova_retail` (`portfolio-2-enterprise-ai:nova_retail`) |
| Dataset Location (Current Sandbox) | `US` |
| Dataset Type | `DEFAULT` |
| Platform | Google BigQuery |
| Environment | BigQuery Sandbox |
| Case Sensitivity | Case-sensitive (`isCaseInsensitive = false`) |
| Time Travel Window | `168` hours (7 days) |
| Storage Optimization | Partitioned and clustered where defined in the Database Schema |
| Core Operational Tables | 9 |
| Master Tables | 4 |
| Sales & Transaction Tables | 3 |
| Supply Chain & Logistics Tables | 2 (`order`/`return`-adjacent: `inventory`, `purchase_orders`) |
| Validation / Benchmark Tables | 1 (`ground_truth_metrics`) |
| Total Deployed `BASE TABLE`s | 10 (`9` core operational + `1` validation; `0` views) |
| Schema Design | Relational / 3NF (core operational tables) |
| Primary Identifier Standard | STRING-based business keys (core operational tables) |
| Audit Timestamp Standard | `created_at`, `updated_at` on all 9 core operational tables (absent on `ground_truth_metrics`) |
| Reporting Currency (Approved) | Indian Rupee (`INR` / `₹`) |
| Business Timezone (Approved) | India Standard Time (`IST`), `Asia/Kolkata` (`TIMESTAMP` storage in BigQuery is UTC) |
| Fiscal Calendar (Approved) | Calendar Year (January–December: `Q1` Jan–Mar, `Q2` Apr–Jun, `Q3` Jul–Sep, `Q4` Oct–Dec; `H1` Jan–Jun, `H2` Jul–Dec) |

### Dataset Location

The verified location for the deployed sandbox dataset `portfolio-2-enterprise-ai:nova_retail` is **`US`**. For cross-environment portability, deployments in other environments should still verify the physical dataset location and project ID at runtime rather than assuming them across environments.

---

# 3. Enterprise Entity Classification & Table Registry

| Table | Entity Classification | Primary Key (`NOT ENFORCED`) | Partition Field | Clustering Fields | Table Grain |
|---|---|---|---|---|---|
| `stores` | Master | `store_id` | None | None | One record per store or selling channel |
| `products` | Master | `product_id` | None | None | One record per product SKU |
| `customers` | Master | `customer_id` | None | None | One record per registered customer account |
| `vendors` | Master | `vendor_id` | None | None | One record per vendor |
| `orders` | Transaction | `order_id` | `DATE(order_timestamp)` | `store_id`, `customer_id` | One record per customer order |
| `order_items` | Transaction | `order_item_id` | None | `order_id`, `product_id` | One record per product line within an order |
| `returns` | Transaction | `return_id` | `return_date` | None | One record per returned product-item/ticket |
| `inventory` | Current Operational Position | `inventory_id` | None | `store_id`, `product_id` | One current inventory position per store-product combination |
| `purchase_orders` | Transaction | `po_id` | `DATE(po_date)` | `vendor_id`, `product_id` | One record per supplier purchase order |
| `ground_truth_metrics` | Validation / Benchmark (Outside 9-table operational core) | None | None | None | One benchmark metric record per KPI, measurement grain, entity, and period |

The registry follows the approved Database Schema and verified BigQuery deployment. In BigQuery `TABLE_OPTIONS` and `COLUMN_FIELD_PATHS`, all 10 deployed `BASE TABLE`s (the 9 core operational tables and `ground_truth_metrics`) and all 100 columns carry deployed table-level and column-level `description` metadata. For `ground_truth_metrics`, the BigQuery table description states: *"Reference table containing benchmark KPI values used to validate analytical results. Each record represents an expected KPI value for a defined measurement grain, entity and measurement period."*

---

# 4. Relational Join Matrix

The following foreign-key pathways are the approved relationships for
multi-table analysis.

| Source / Child Table | Foreign Key | Target / Parent Table | Target Primary Key | Cardinality | Business Relationship |
|---|---|---|---|---|---|
| `products` | `vendor_id` | `vendors` | `vendor_id` | N : 1 | Links each product to its primary supplier |
| `orders` | `customer_id` | `customers` | `customer_id` | N : 1 | Links an order to its customer |
| `orders` | `store_id` | `stores` | `store_id` | N : 1 | Links an order to its store or selling channel |
| `order_items` | `order_id` | `orders` | `order_id` | N : 1 | Links an order line to its parent order |
| `order_items` | `product_id` | `products` | `product_id` | N : 1 | Links an order line to its product |
| `returns` | `order_id` | `orders` | `order_id` | N : 1 | Links a return to its original order |
| `returns` | `order_item_id` | `order_items` | `order_item_id` | N : 1 | Links a return to the specific order line being returned |
| `returns` | `product_id` | `products` | `product_id` | N : 1 | Identifies the returned product |
| `inventory` | `store_id` | `stores` | `store_id` | N : 1 | Identifies the inventory location |
| `inventory` | `product_id` | `products` | `product_id` | N : 1 | Identifies the inventory product |
| `purchase_orders` | `vendor_id` | `vendors` | `vendor_id` | N : 1 | Links procurement to the supplier |
| `purchase_orders` | `product_id` | `products` | `product_id` | N : 1 | Links procurement to the ordered product |

## Common Navigation Paths

### Sales

```text
customers
    ↓
orders
    ↓
order_items
    ↓
products
```

### Sales Channel

```text
orders
    ↓
stores
    ↓
channel_type / region / city
```

### Supplier

```text
products
    ↓
vendors
```

### Returns

```text
returns
    ↓
orders
    ↓
customers / stores
```

and:

```text
returns
    ↓
order_items
    ↓
products
```

The `returns.order_item_id` relationship identifies the specific
purchased order line associated with the return.

### Inventory

```text
inventory
    ↓
stores
```

and:

```text
inventory
    ↓
products
    ↓
vendors
```

### Procurement

```text
purchase_orders
    ↓
vendors
```

and:

```text
purchase_orders
    ↓
products
```

---

# 5. Partitioning Strategy

Partitioning is applied to transaction tables with meaningful date
fields (`DAY` granularity in BigQuery).

| Table | Partition Expression | `require_partition_filter` | Purpose |
|---|---|---|---|
| `orders` | `DATE(order_timestamp)` | `false` | Time-based sales analysis |
| `returns` | `return_date` | `false` | Time-based return analysis |
| `purchase_orders` | `DATE(po_date)` | `false` | Time-based procurement analysis |

Master tables, the current inventory-position table, and `ground_truth_metrics` are not
partitioned under the approved Database Schema. Although `require_partition_filter` is currently `false` in BigQuery `TABLE_OPTIONS` (unfiltered queries are permitted), analytical queries should still filter on the partition expressions above where appropriate. Note that BigQuery `TIMESTAMP` partition expressions (`DATE(order_timestamp)`, `DATE(po_date)`) evaluate in `UTC` by default, whereas Nova Retail's approved business reporting date rule uses `IST` (`Asia/Kolkata`, e.g., `DATE(order_timestamp, 'Asia/Kolkata')`, `DATE(actual_delivery_date, 'Asia/Kolkata')`). Queries slicing business dates in `IST` should include adjacent `UTC` partition days because `10,710` orders shift calendar date (`25` orders on `2026-07-01` IST) and `77` completed PO deliveries shift date (`6` on `2026-07-01` IST).

---

# 6. Clustering Strategy

The approved clustering configuration is:

| Table | Clustering Fields | Primary Access Path |
|---|---|---|
| `orders` | `store_id`, `customer_id` | Store, channel, and customer sales analysis |
| `order_items` | `order_id`, `product_id` | Order-level and product-level line analysis |
| `inventory` | `store_id`, `product_id` | Store-product inventory analysis |
| `purchase_orders` | `vendor_id`, `product_id` | Vendor and product procurement analysis |

Clustering is intended to improve access to commonly filtered and joined
dimensions.

---

# 7. Primary Key & Uniqueness Standards

Every core operational table has one declared primary identifier (`PRIMARY KEY (...) NOT ENFORCED`). The separate `ground_truth_metrics` validation table has no declared Primary Key.

| Table | Primary Key |
|---|---|
| `stores` | `store_id` |
| `products` | `product_id` |
| `customers` | `customer_id` |
| `vendors` | `vendor_id` |
| `orders` | `order_id` |
| `order_items` | `order_item_id` |
| `returns` | `return_id` |
| `inventory` | `inventory_id` |
| `purchase_orders` | `po_id` |

Primary identifiers are intended to be:

- Unique
- Non-null
- Stable after record creation
- Not reused for another business entity

### BigQuery Constraint Note

Primary and foreign keys are metadata constraints in BigQuery and are not
automatically enforced. Data owners remain responsible for maintaining
data that conforms to the declared constraints.

---

# 8. Referential Integrity Governance

The approved logical delete policy is **RESTRICT** for all relationships.

| Child Table | Foreign Key | Parent Table | Logical Delete Policy |
|---|---|---|---|
| `products` | `vendor_id` | `vendors` | RESTRICT |
| `orders` | `customer_id` | `customers` | RESTRICT |
| `orders` | `store_id` | `stores` | RESTRICT |
| `order_items` | `order_id` | `orders` | RESTRICT |
| `order_items` | `product_id` | `products` | RESTRICT |
| `returns` | `order_id` | `orders` | RESTRICT |
| `returns` | `order_item_id` | `order_items` | RESTRICT |
| `returns` | `product_id` | `products` | RESTRICT |
| `inventory` | `store_id` | `stores` | RESTRICT |
| `inventory` | `product_id` | `products` | RESTRICT |
| `purchase_orders` | `vendor_id` | `vendors` | RESTRICT |
| `purchase_orders` | `product_id` | `products` | RESTRICT |

`RESTRICT` means the governed data workflow should prevent deletion of a
parent record while dependent business records still exist.

These are logical governance policies, not automatic `ON DELETE` actions
performed by BigQuery.

---

# 9. Runtime Metadata Discovery (`INFORMATION_SCHEMA`)

BigQuery `INFORMATION_SCHEMA` views provide the runtime metadata needed to
inspect the deployed database structure.

The examples below use `PROJECT_ID` as a placeholder for the actual
Google Cloud project ID.

## 9.1 Discover Tables

```sql
SELECT
  table_name,
  table_type
FROM
  `PROJECT_ID.nova_retail.INFORMATION_SCHEMA.TABLES`
ORDER BY
  table_name;
```

## 9.2 Discover Columns

```sql
SELECT
  table_name,
  column_name,
  data_type,
  is_nullable,
  ordinal_position
FROM
  `PROJECT_ID.nova_retail.INFORMATION_SCHEMA.COLUMNS`
ORDER BY
  table_name,
  ordinal_position;
```

## 9.3 Discover Partition Information

```sql
SELECT
  table_name,
  column_name
FROM
  `PROJECT_ID.nova_retail.INFORMATION_SCHEMA.COLUMNS`
WHERE
  is_partitioning_column = 'YES'
ORDER BY
  table_name;
```

## 9.4 Discover Table Options

```sql
SELECT
  table_name,
  option_name,
  option_value
FROM
  `PROJECT_ID.nova_retail.INFORMATION_SCHEMA.TABLE_OPTIONS`
ORDER BY
  table_name,
  option_name;
```

## 9.5 Discover Primary and Foreign Key Constraints

```sql
SELECT
  table_name,
  constraint_name,
  constraint_type,
  enforced
FROM
  `PROJECT_ID.nova_retail.INFORMATION_SCHEMA.TABLE_CONSTRAINTS`
ORDER BY
  table_name,
  constraint_type,
  constraint_name;
```

## 9.6 Discover Key Columns

```sql
SELECT
  table_name,
  constraint_name,
  column_name,
  ordinal_position,
  position_in_unique_constraint
FROM
  `PROJECT_ID.nova_retail.INFORMATION_SCHEMA.KEY_COLUMN_USAGE`
ORDER BY
  table_name,
  constraint_name,
  ordinal_position;
```

## 9.7 Discover Referenced Columns

```sql
SELECT
  constraint_name,
  table_name,
  column_name
FROM
  `PROJECT_ID.nova_retail.INFORMATION_SCHEMA.CONSTRAINT_COLUMN_USAGE`
ORDER BY
  table_name,
  constraint_name,
  column_name;
```

These views provide runtime visibility into tables, columns, table
options, partitioning, primary keys, foreign keys, and referenced key
columns.

---

# 10. Data Classification & Privacy Metadata

Customer contact information receives restricted handling.

| Table | Field | Classification | Governance Treatment |
|---|---|---|---|
| `customers` | `first_name` | PII | Restricted access |
| `customers` | `last_name` | PII | Restricted access |
| `customers` | `email` | Sensitive PII | Mask in general analytics |
| `customers` | `phone` | Sensitive PII | Mask in general analytics |
| `customers` | `city` | Business / Geographic | Controlled access |
| `customers` | `region` | Business / Geographic | Standard analytical access |

### Privacy Principle

Raw customer contact information should not be exposed unnecessarily.

Where possible, analytical use should rely on:

- Aggregated customer metrics
- Masked identifiers
- Approved views
- Non-identifying dimensions

### Current BigQuery Sandbox Implementation Status

As verified in `portfolio-2-enterprise-ai.nova_retail`:
- **Column Policy Tags / Data Masking:** None deployed (`customers` PII columns carry no `policyTags`, and `INFORMATION_SCHEMA.ROUTINES` contains `0` masking UDFs).
- **Authorized Views:** None deployed (`0` views in `nova_retail`).

Because BigQuery does not automatically mask `first_name`, `last_name`, `email`, or `phone` in the current sandbox, AI analytical workflows must enforce PII exclusion or masking in SQL planning and query generation.

---

# 11. Role-Based Access Control (RBAC)

The RBAC model defines intended access scope. It does not itself grant
permissions.

| Stakeholder | Primary Data Scope | Restricted Areas | Permission Tier |
|---|---|---|---|
| Executive Leadership | Enterprise KPI views and approved aggregated data | Raw customer PII and unnecessary transaction detail | Executive Read-Only |
| Supply Chain & Procurement | `vendors`, `inventory`, `purchase_orders`, `products` | Customer PII and restricted finance data | Departmental |
| Finance & Accounting | `orders`, `order_items`, `returns`, `products`, `stores` | Raw customer contact PII | Finance Analytical |
| Sales & Retail Operations | Store-level `orders`, `order_items`, `inventory`, customer-facing operations | Other stores and restricted vendor/customer details | Operational |
| Data & Analytics Engineering | Database and metadata required for analytical work | Access governed by least-privilege and audit controls | Admin / Architecture |

Actual permissions should be implemented through the applicable BigQuery
IAM, dataset/table permissions, authorized views, row-level controls,
column-level controls, and audit logging.

### Current BigQuery Sandbox Access & Enforcement Status

As verified in `portfolio-2-enterprise-ai.nova_retail`:
- **Row-Access Policies:** `0` rows in `INFORMATION_SCHEMA.ROW_ACCESS_POLICIES`.
- **Views / Column Controls:** `0` views and `0` policy tags deployed.
- **Dataset ACLs:** Standard project-level roles (`projectOwners`, `projectWriters`, `projectReaders`) plus dataset `OWNER` (`siddharthajain956@gmail.com`).

Accordingly, the RBAC tiers above are **governance policy requirements** not yet enforced at the BigQuery table/row/column level in the current sandbox; AI workflows must respect role scope boundaries when generating or presenting results.

---

# 12. Metadata Governance Standards

## 12.1 Schema Changes

Any structural change should update:

1. Database Schema
2. Data Dictionary
3. Metadata Catalog
4. ER Diagram

Relevant downstream KPI or business-rule definitions should be reviewed
when the structural change affects them.

## 12.2 Column Changes

Adding, removing, renaming, or changing a column requires:

- Business justification
- Schema review
- Dependency review
- Data Dictionary update
- Metadata Catalog update

## 12.3 Relationship Changes

A foreign-key change requires updates to:

- Relational join matrix
- ER Diagram
- Affected Data Dictionary definitions
- Any affected analytical dependencies

---

# 13. Metadata Consistency Contract

The approved documentation has clear responsibilities:

```text
Database Schema
        ↓
Physical Database Structure

Data Dictionary
        ↓
Column-Level Meaning

Business Rule Book
        ↓
Operational and Validation Rules

KPI Framework
        ↓
Analytical Measurement Definitions

Metadata Catalog
        ↓
Structural Metadata and Governance
```

The Metadata Catalog does not redefine column meanings, business rules,
or KPI formulas.

The current catalog (`Version 1.3`) is aligned with the finalised Project 0 semantic contract and live BigQuery state (`portfolio-2-enterprise-ai.nova_retail`):

```text
Company Profile (1.0 Baseline)
        ↓
Enterprise Identity & Reporting Conventions (INR/₹, IST Asia/Kolkata, Calendar Year)

Stakeholder Registry (1.0 Baseline)
        ↓
Roles, Scope & Decision Ownership

Database Schema (6.0)
        ↓
Physical Database Structure

Data Dictionary (9.2)
        ↓
Column-Level Meaning

Business Rule Book (1.0 Baseline; unversioned on disk, cited informally as 10 in prior contract)
        ↓
Operational and Validation Rules

KPI Framework (4.3)
        ↓
Analytical Measurement Definitions (Approved B1/B2/B3 & IST Alignment)

Ground Truth Reports (1.1)
        ↓
Project 0 Audit, UTC/IST Dataset Coverage & Benchmark Record

Metadata Catalog (1.3)
        ↓
Structural Metadata and Governance
```

The final order-level financial meanings remain defined by the Data Dictionary,
while this catalog records the structural locations and discovery paths for
those fields. In particular, `orders.gross_amount`, `orders.tax_amount`, and
`orders.net_amount` remain business-defined in the Data Dictionary and are not
redefined here.

The catalog also recognizes the finalized `returns.order_item_id →
order_items.order_item_id` relationship, all 12 BigQuery-declared foreign keys (including `orders.customer_id → customers.customer_id`), the finalized `Physical POS` /
`E-Commerce` channel values and payment-method labels, and the finalized Title Case region values (`North`, `South`, `East`, `West`) across BigQuery metadata, live records, and enterprise documentation.


It records where data exists, how entities connect, how tables are
organized, how runtime metadata can be discovered, and how access and
governance are intended to operate.

---

# 14. Metadata Catalog Status

**Document:** Enterprise Metadata Catalog  
**Version:** 1.3  
**GCP Project / Dataset:** `portfolio-2-enterprise-ai.nova_retail` (`US`)  
**Database:** Nova Retail operational database  
**Core Operational Tables:** 9 (plus `1` separate validation table `ground_truth_metrics` = `10` total deployed `BASE TABLE`s)  
**Database Platform:** Google BigQuery  
**Primary Purpose:** Structural metadata, relationship discovery,
runtime metadata, privacy classification, RBAC, and governance  
**Status:** FINAL — APPROVED FOR PORTFOLIO USE (Reconciled Metadata Catalog aligned with Live BigQuery, Database Schema v6.0, Data Dictionary v9.2, KPI Framework v4.3, Ground Truth Reports v1.1, and owner-approved IST reporting conventions)

The catalog is aligned with the approved nine-table Database Schema,
including the `returns.order_item_id → order_items.order_item_id`
foreign-key relationship.

Column-level business definitions remain the responsibility of the Data
Dictionary.

Business interpretation and operational validation rules remain the
responsibility of the Business Rule Book.

Analytical metric definitions remain the responsibility of the KPI
Framework.
