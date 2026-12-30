# Nova Retail Ltd. — Enterprise Database Schema

**Version:** 6.0 (Reconciled against Live BigQuery `portfolio-2-enterprise-ai.nova_retail` and Data Dictionary; supersedes the prior unversioned baseline cited as Schema `(5)` in the Metadata Catalog)  
**Status:** FINAL — APPROVED FOR PORTFOLIO USE (Reconciled Physical & Logical Database Schema for Google BigQuery `portfolio-2-enterprise-ai.nova_retail`)  

## 1. Database Scope & Design Principles

### 1.1 Purpose

This document defines the relational database structure for Nova Retail's
operational data in Google BigQuery (`portfolio-2-enterprise-ai.nova_retail`).

The schema translates the company's business activities, business rules,
and KPI requirements into a structured data model.

The operational model contains **nine core business tables** (92 columns).

A separate **`ground_truth_metrics`** table (8 columns) is deployed in BigQuery for validation
purposes. It is a validation/reference table and is not counted as one of
the nine core operational tables (bringing the total deployed `BASE TABLE`s in `nova_retail` to **10**).

---

## 2.1 One Source of Truth

Each business entity has one authoritative representation.

Examples:

- One store record per store
- One product record per product
- One customer record per customer
- One vendor record per vendor
- One order record per customer order

## 2.2 Primary Keys

Every operational table has a unique primary key.

Primary keys are:

- Required
- Unique
- Stable
- Non-null

In Google BigQuery, all Primary Keys are declared as `PRIMARY KEY (...) NOT ENFORCED` metadata constraints.

## 2.3 Foreign Keys

Foreign keys establish valid relationships between business entities.

Required foreign keys are non-null unless the business process explicitly
allows the relationship to be absent.

In Google BigQuery, all 12 Foreign Keys are declared as `FOREIGN KEY (...) REFERENCES ... NOT ENFORCED` metadata constraints. Referential integrity and delete restrictions (`RESTRICT`) are logical governance rules rather than database-enforced actions.

Value-range checks (such as `unit_cost > 0`, `1 <= quantity <= 50`, `available_stock >= 0`) and business uniqueness rules (such as `(store_id, product_id)` in `inventory`) are **logical / business-rule constraints** defined by the Business Rule Book and Data Dictionary; they are not declared as `CHECK` or `UNIQUE` constraints in BigQuery DDL.

## 2.4 Auditability

Every operational table contains:

```text
created_at
updated_at
```

These fields support record-level auditability and controlled data
maintenance.

## 2.5 Controlled Business Values

Fields representing business states use the controlled values established
by the Business Rule Book and Data Dictionary.

This prevents different parts of the system from representing the same
business state in different ways.

## 2.6 Current Operational Position

The `inventory` table represents the **current inventory position**.

It is not an inventory movement ledger.

Historical inventory movement is not represented as a separate table
because it is not established as a required business entity.

---

## 2. Core Table Architecture

The nine core operational tables are:

1. `stores`
2. `products`
3. `customers`
4. `vendors`
5. `orders`
6. `order_items`
7. `returns`
8. `inventory`
9. `purchase_orders`

Their primary relationships (12 declared Foreign Keys in BigQuery) are:

```text
vendors ─────────────→ products
vendors ─────────────→ purchase_orders
products ────────────→ purchase_orders

customers ───────────→ orders
stores ──────────────→ orders

orders ──────────────→ order_items
products ────────────→ order_items

orders ──────────────→ returns
order_items ─────────→ returns
products ────────────→ returns

stores ──────────────→ inventory
products ────────────→ inventory
```

---

## 3. Table Specifications

### 3.1 `stores`

#### Purpose

Stores the identity, location, channel, and operational status of each retail selling location or digital selling channel.

#### Columns

| Column | Data Type | Constraints | Description |
|---|---|---|---|
| `store_id` | STRING | PK (`NOT ENFORCED`), NOT NULL | Unique identifier for the store or selling channel. |
| `store_name` | STRING | NOT NULL | Official name of the store or selling channel. |
| `channel_type` | STRING | NOT NULL | Identifies the selling channel. Allowed values: `Physical POS`, `E-Commerce`. |
| `city` | STRING | NOT NULL | City associated with the store or selling operation. |
| `region` | STRING | NOT NULL | Geographic region associated with the store or selling operation. Allowed values: North, South, East, West. |
| `status` | STRING | NOT NULL | Operational status. Allowed values: `ACTIVE`, `INACTIVE`, `CLOSED`. |
| `opened_date` | DATE | NOT NULL | Date on which the physical store opened or the digital selling channel went live. |
| `created_at` | TIMESTAMP | NOT NULL | Timestamp when the record was created. |
| `updated_at` | TIMESTAMP | NOT NULL | Timestamp when the record was last updated. |

#### Controlled Values

##### Channel Type

```text
Physical POS
E-Commerce
```

##### Region

```text
North
South
East
West
```

##### Status

```text
ACTIVE
INACTIVE
CLOSED
```

*(Note: Live BigQuery `stores` currently contains only `ACTIVE` across 9 rows; `INACTIVE` and `CLOSED` remain valid permitted business statuses.)*

---

### 3.2 `products`

#### Purpose

Stores the product master information used for sales, inventory, procurement, pricing, tax, and product-status analysis.

#### Columns

| Column | Data Type | Constraints | Description |
|---|---|---|---|
| `product_id` | STRING | PK (`NOT ENFORCED`), NOT NULL | Unique identifier for the product SKU. |
| `product_name` | STRING | NOT NULL | Commercial name of the product. |
| `category` | STRING | NOT NULL | Top-level product classification. Allowed values: `Electronics`, `Apparel`, `Home Goods`. |
| `sub_category` | STRING | NOT NULL | More specific classification within the product category. |
| `unit_cost` | NUMERIC | NOT NULL, Logical: `> 0` | Standard acquisition cost of one unit of the product. |
| `unit_price` | NUMERIC | NOT NULL, Logical: `>= 1.00` | Standard selling price of one unit of the product. |
| `tax_rate` | NUMERIC | NOT NULL, Logical: `0–1` | Tax rate applied to the product, represented as a decimal. |
| `vendor_id` | STRING | FK (`fk_products_vendor`, `NOT ENFORCED`), NOT NULL | Primary supplier of the product. Must reference `vendors.vendor_id`. |
| `is_active` | BOOL | NOT NULL | Indicates whether the product is currently active. Allowed values: `TRUE`, `FALSE`. |
| `created_at` | TIMESTAMP | NOT NULL | Timestamp when the product record was created. |
| `updated_at` | TIMESTAMP | NOT NULL | Timestamp when the product record was last updated. |

#### Controlled Values

##### Category

```text
Electronics
Apparel
Home Goods
```

##### Active Flag (`is_active`)

```text
TRUE
FALSE
```

#### Relationships

```text
products.vendor_id
→ vendors.vendor_id
```

#### Logical Data Constraints (Not Enforced by BigQuery DDL)

```text
unit_cost > 0
unit_price >= 1.00
0 <= tax_rate <= 1
```

---

### 3.3 `customers`

#### Purpose

Stores customer identity, contact information, loyalty classification, commercial segment, geography, and registration information.

#### Columns

| Column | Data Type | Constraints | Description |
|---|---|---|---|
| `customer_id` | STRING | PK (`NOT ENFORCED`), NOT NULL | Unique identifier for the customer account. |
| `first_name` | STRING | NOT NULL | Customer first name. |
| `last_name` | STRING | NOT NULL | Customer last name. |
| `email` | STRING | NOT NULL | Customer email address. |
| `phone` | STRING | NOT NULL | Customer phone number. |
| `loyalty_tier` | STRING | NOT NULL | Behavior-based customer loyalty classification. For the finalized Project 0 synthetic dataset, qualifying completed order counts determine the tier: 0–7 = BRONZE, 8–14 = SILVER, 15–21 = GOLD, and 22+ = PLATINUM. |
| `customer_segment` | STRING | NOT NULL | Customer segment classification. Allowed values: RETAIL. |
| `city` | STRING | NOT NULL | City associated with the customer registered information. |
| `region` | STRING | NOT NULL | Geographic region associated with the customer. Allowed values: North, South, East, West. |
| `signup_date` | TIMESTAMP | NOT NULL | Date on which the customer registered for the account. |
| `created_at` | TIMESTAMP | NOT NULL | Timestamp when the customer record was created. |
| `updated_at` | TIMESTAMP | NOT NULL | Timestamp of the latest customer-record update. For customers with qualifying purchase activity, the finalized customer process may set this to the latest qualifying order timestamp. |

#### Controlled Values

##### Loyalty Tier

```text
BRONZE
SILVER
GOLD
PLATINUM
```

##### Customer Segment

```text
RETAIL
```

##### Region

```text
North
South
East
West
```

---

### 3.4 `vendors`

#### Purpose

Stores supplier identity, product category, lead time, reliability, and contract status.

#### Columns

| Column | Data Type | Constraints | Description |
|---|---|---|---|
| `vendor_id` | STRING | PK (`NOT ENFORCED`), NOT NULL | Unique identifier for the vendor. |
| `vendor_name` | STRING | NOT NULL | Vendor or supplier name. |
| `primary_category` | STRING | NOT NULL | Main product category supplied by the vendor. |
| `lead_time_days` | INT64 | NOT NULL, Logical: `>= 0` | Standard vendor lead time in calendar days. |
| `reliability_score` | FLOAT64 | NOT NULL, Logical: `0–1` | Vendor reliability score on a normalized scale from 0 to 1. |
| `contract_status` | STRING | NOT NULL | Current contractual status of the vendor. Allowed values: ACTIVE. |
| `created_at` | TIMESTAMP | NOT NULL | Timestamp when the vendor record was created. |
| `updated_at` | TIMESTAMP | NOT NULL | Timestamp when the vendor record was last updated. |

#### Controlled Values

##### Contract Status

```text
ACTIVE
```

#### Logical Data Constraints (Not Enforced by BigQuery DDL)

```text
lead_time_days >= 0
0.00 <= reliability_score <= 1.00
```

---

### 3.5 `orders`

#### Purpose

Stores the order-level information for customer sales transactions.

An order represents a customer purchase event and connects the customer,
selling channel, payment outcome, and order-level financial values.

#### Columns

| Column | Data Type | Constraints | Description |
|---|---|---|---|
| `order_id` | STRING | PK (`NOT ENFORCED`), NOT NULL | Unique identifier for the customer order. |
| `customer_id` | STRING | FK (`fk_orders_customer`, `NOT ENFORCED`), NOT NULL | Customer who placed the order. |
| `store_id` | STRING | FK (`fk_orders_store`, `NOT ENFORCED`), NOT NULL | Store or selling channel associated with the order. |
| `order_timestamp` | TIMESTAMP | NOT NULL | Date and time at which the order was placed. |
| `order_status` | STRING | NOT NULL | Current order lifecycle state. Allowed values: `PENDING`, `PROCESSING`, `DISPATCHED`, `FULFILLED`, `CANCELLED`. |
| `payment_status` | STRING | NOT NULL | Payment outcome. Allowed values: `APPROVED`, `DECLINED`, `REFUNDED`. |
| `payment_method` | STRING | NOT NULL | Payment method used. Allowed values: `Credit Card`, `Debit Card`, `UPI`, `Net Banking`, `Cash`. |
| `gross_amount` | NUMERIC | NOT NULL, Logical: `>= 0` | Final economically recognized gross order value represented by the remaining economically recognized order-item lines after approved-returned lines are excluded. For a declined payment, this value is 0. |
| `tax_amount` | NUMERIC | NOT NULL, Logical: `>= 0` | Tax associated with the final economically recognized order-item lines after approved-returned lines are excluded. For a declined payment, this value is 0. |
| `net_amount` | NUMERIC | NOT NULL, Logical: `>= 0` | Final customer amount represented by the remaining economically recognized order-item lines, equal to line net sales value plus applicable tax after approved-returned lines are excluded. For a declined payment, this value is 0. |
| `created_at` | TIMESTAMP | NOT NULL | Timestamp when the order record was created. |
| `updated_at` | TIMESTAMP | NOT NULL | Timestamp when the order record was last updated. |

#### Relationships

```text
orders.customer_id
→ customers.customer_id

orders.store_id
→ stores.store_id
```

#### Controlled Values

##### Order Status

```text
PENDING
PROCESSING
DISPATCHED
FULFILLED
CANCELLED
```

##### Payment Status

```text
APPROVED
DECLINED
REFUNDED
```

##### Payment Method

```text
Credit Card
Debit Card
UPI
Net Banking
Cash
```

*(Note: Live BigQuery `orders` currently contains `Cash`, `Credit Card`, `Debit Card`, and `UPI` across 35,000 rows; `Net Banking` has 0 current rows while remaining a permitted business payment method.)*

---

### 3.6 `order_items`

#### Purpose

Stores the product-level details of a customer order, including quantity, selling price, discount, and net line value.

This table resolves the many-to-many relationship between orders and
products.

One order can contain multiple products, and one product can appear in
many orders.

#### Columns

| Column | Data Type | Constraints | Description |
|---|---|---|---|
| `order_item_id` | STRING | PK (`NOT ENFORCED`), NOT NULL | Unique identifier for the order line. |
| `order_id` | STRING | FK (`fk_order_items_order`, `NOT ENFORCED`), NOT NULL | Parent order containing the product line. |
| `product_id` | STRING | FK (`fk_order_items_product`, `NOT ENFORCED`), NOT NULL | Product included in the order line. |
| `quantity` | INT64 | NOT NULL, Logical: `1–50` | Number of units purchased on the order line. |
| `unit_price` | NUMERIC | NOT NULL, Logical: `>= 1.00` | Selling price per unit recorded for the transaction. |
| `discount_amount` | NUMERIC | NOT NULL, Logical: `>= 0` | Total discount applied to the order line. |
| `line_net_total` | NUMERIC | NOT NULL, Logical: `>= 0` | Original order-line transaction value after the recorded discount. This value is retained as line-level history even when an approved return later reduces the final order-level financial values. |
| `created_at` | TIMESTAMP | NOT NULL | Timestamp when the order-line record was created. |
| `updated_at` | TIMESTAMP | NOT NULL | Timestamp when the order-line record was last updated. |

#### Relationships

```text
order_items.order_id
→ orders.order_id

order_items.product_id
→ products.product_id
```

#### Logical Data Constraints (Not Enforced by BigQuery DDL)

```text
1 <= quantity <= 50
unit_price >= 1.00
discount_amount >= 0
line_net_total >= 0
```

```text
line_net_total =
(quantity × unit_price) - discount_amount
```

---

### 3.7 `returns`

#### Purpose

Stores customer return requests, return decisions, returned-product condition, and refund amounts.

#### Columns

| Column | Data Type | Constraints | Description |
|---|---|---|---|
| `return_id` | STRING | PK (`NOT ENFORCED`), NOT NULL | Unique identifier for the return record. |
| `order_id` | STRING | FK (`fk_returns_order`, `NOT ENFORCED`), NOT NULL | Original customer order associated with the return. |
| `order_item_id` | STRING | FK (`fk_returns_order_item`, `NOT ENFORCED`), NOT NULL | Specific order line associated with the returned product. Must reference `order_items.order_item_id`. |
| `product_id` | STRING | FK (`fk_returns_product`, `NOT ENFORCED`), NOT NULL | Product being returned. |
| `return_date` | DATE | NOT NULL | Date on which the return was requested. Return eligibility is evaluated against the original purchase date derived from `orders.order_timestamp` for the associated order. |
| `return_reason` | STRING | NOT NULL | Recorded reason for the return. Allowed values: `DEFECTIVE_ITEM`, `WRONG_SIZE`, `NOT_AS_DESCRIBED`, `CUSTOMER_REMORSE`. |
| `return_condition` | STRING | NOT NULL | Condition of the returned product. Allowed values: `RESTOCKABLE`, `DAMAGED`, `DISCARD`. |
| `return_status` | STRING | NOT NULL | Return decision status. Allowed values: `APPROVED`, `REJECTED`, `PENDING`. |
| `refund_amount` | NUMERIC | NOT NULL, Logical: `>= 0` | Refund amount issued or authorized for the return. For an approved return, the refund equals the original line net value plus applicable line tax; rejected and pending returns carry zero refund. |
| `created_at` | TIMESTAMP | NOT NULL | Timestamp when the return record was created. |
| `updated_at` | TIMESTAMP | NOT NULL | Timestamp when the return record was last updated. |

#### Relationships

```text
returns.order_id
→ orders.order_id

returns.order_item_id
→ order_items.order_item_id

returns.product_id
→ products.product_id
```

#### Controlled Values

##### Return Reason

```text
DEFECTIVE_ITEM
WRONG_SIZE
NOT_AS_DESCRIBED
CUSTOMER_REMORSE
```

##### Return Condition

```text
RESTOCKABLE
DAMAGED
DISCARD
```

##### Return Status

```text
APPROVED
REJECTED
PENDING
```

---

### 3.8 `inventory`

#### Purpose

Represents the current stock position of each product at each store.

It tracks available stock, reserved stock, replenishment threshold, and
the date of the most recent approved inventory restock.

It is a **current-position table**, not a stock-movement ledger.

#### Columns

| Column | Data Type | Constraints | Description |
|---|---|---|---|
| `inventory_id` | STRING | PK (`NOT ENFORCED`), NOT NULL | Unique identifier for the inventory-position record. |
| `store_id` | STRING | FK (`fk_inventory_store`, `NOT ENFORCED`), NOT NULL | Store holding the inventory. |
| `product_id` | STRING | FK (`fk_inventory_product`, `NOT ENFORCED`), NOT NULL | Product whose inventory position is being tracked. |
| `available_stock` | INT64 | NOT NULL, Logical: `>= 0` | Units currently available for sale. |
| `reserved_stock` | INT64 | NOT NULL, Logical: `>= 0` | Units reserved for customer orders. |
| `reorder_point` | INT64 | NOT NULL, Logical: `> 0` | Stock level at or below which replenishment should be reviewed. |
| `last_restock_date` | DATE | NOT NULL | Date on which the latest qualifying procurement receipt became sellable after the required quality-control approval and two-day availability buffer. |
| `last_updated` | TIMESTAMP | NOT NULL | Timestamp of the latest inventory-position update. |
| `created_at` | TIMESTAMP | NOT NULL | Timestamp when the inventory record was created. |
| `updated_at` | TIMESTAMP | NOT NULL | Timestamp when the inventory record was last updated. |

#### Primary Key

```text
inventory_id
```

#### Logical Business Uniqueness (Not Enforced by BigQuery DDL)

```text
(store_id, product_id)
→ UNIQUE
```

There must be only one current inventory position for each store-product
combination.

#### Relationships

```text
inventory.store_id
→ stores.store_id

inventory.product_id
→ products.product_id
```

#### Logical Data Constraints (Not Enforced by BigQuery DDL)

```text
available_stock >= 0
reserved_stock >= 0
reorder_point > 0
```

---

### 3.9 `purchase_orders`

#### Purpose

Records procurement orders, delivery dates, and the quality control outcome of received products.

#### Columns

| Column | Data Type | Constraints | Description |
|---|---|---|---|
| `po_id` | STRING | PK (`NOT ENFORCED`), NOT NULL | Unique purchase-order identifier. |
| `vendor_id` | STRING | FK (`fk_purchase_orders_vendor`, `NOT ENFORCED`), NOT NULL | Vendor receiving the purchase order. |
| `product_id` | STRING | FK (`fk_purchase_orders_product`, `NOT ENFORCED`), NOT NULL | Product being procured. |
| `order_quantity` | INT64 | NOT NULL, Logical: `> 0` | Number of units ordered from the vendor. |
| `po_date` | TIMESTAMP | NOT NULL | Date and time when the purchase order was issued. |
| `expected_delivery_date` | DATE | NOT NULL | Expected delivery date based on the purchase-order date and vendor lead time. |
| `actual_delivery_date` | TIMESTAMP | NULLABLE | Date and time when the purchase order delivery was received. Remains NULL when the delivery has not occurred. |
| `qc_status` | STRING | NOT NULL | Quality-control outcome. Allowed values: `PASS`, `FAIL`, `PENDING`. |
| `created_at` | TIMESTAMP | NOT NULL | Timestamp when the purchase-order record was created. |
| `updated_at` | TIMESTAMP | NOT NULL | Timestamp when the purchase-order record was last updated. |

#### Relationships

```text
purchase_orders.vendor_id
→ vendors.vendor_id

purchase_orders.product_id
→ products.product_id
```

#### Controlled Values

##### Quality-Control Status

```text
PASS
FAIL
PENDING
```

#### Logical Data Constraints (Not Enforced by BigQuery DDL)

```text
order_quantity > 0
actual_delivery_date >= po_date
```

If a delivery has not occurred, `actual_delivery_date` remains
unavailable (`NULL`).

---

## 4. Relationships & Referential Structure

### 4.1 Relationship Map (12 Declared BigQuery Foreign Keys)

| Parent Table | Child Table | Foreign Key Column | BigQuery Constraint Name | Relationship | Logical Delete Policy |
|---|---|---|---|---|---|
| `vendors` | `products` | `products.vendor_id` | `fk_products_vendor` (`NOT ENFORCED`) | One-to-Many | RESTRICT |
| `customers` | `orders` | `orders.customer_id` | `fk_orders_customer` (`NOT ENFORCED`) | One-to-Many | RESTRICT |
| `stores` | `orders` | `orders.store_id` | `fk_orders_store` (`NOT ENFORCED`) | One-to-Many | RESTRICT |
| `orders` | `order_items` | `order_items.order_id` | `fk_order_items_order` (`NOT ENFORCED`) | One-to-Many | RESTRICT |
| `products` | `order_items` | `order_items.product_id` | `fk_order_items_product` (`NOT ENFORCED`) | One-to-Many | RESTRICT |
| `orders` | `returns` | `returns.order_id` | `fk_returns_order` (`NOT ENFORCED`) | One-to-Many | RESTRICT |
| `order_items` | `returns` | `returns.order_item_id` | `fk_returns_order_item` (`NOT ENFORCED`) | One-to-Many | RESTRICT |
| `products` | `returns` | `returns.product_id` | `fk_returns_product` (`NOT ENFORCED`) | One-to-Many | RESTRICT |
| `stores` | `inventory` | `inventory.store_id` | `fk_inventory_store` (`NOT ENFORCED`) | One-to-Many | RESTRICT |
| `products` | `inventory` | `inventory.product_id` | `fk_inventory_product` (`NOT ENFORCED`) | One-to-Many | RESTRICT |
| `vendors` | `purchase_orders` | `purchase_orders.vendor_id` | `fk_purchase_orders_vendor` (`NOT ENFORCED`) | One-to-Many | RESTRICT |
| `products` | `purchase_orders` | `purchase_orders.product_id` | `fk_purchase_orders_product` (`NOT ENFORCED`) | One-to-Many | RESTRICT |

Important business records should not be deleted while dependent records
exist.

---

### 4.2 Referential Integrity

Every required foreign-key value must reference an existing parent
record.

Operational records should not be physically deleted while dependent
business records exist.

This protects:

- Sales history
- Customer history
- Procurement history
- Return history
- Inventory relationships

---

## 5. Data Integrity, Normalization & Auditability

The existing schema establishes the relational design and preservation principles described in the approved schema specification. In Google BigQuery, declared `PRIMARY KEY` and `FOREIGN KEY` constraints are `NOT ENFORCED` metadata declarations, and value-range / composite uniqueness constraints are enforced logically rather than through BigQuery DDL.

## 6. Performance & Physical Design

The database is intended for analytical use in Google BigQuery and therefore uses
time-based partitioning (`DAY`) and clustering where deployed. For all three partitioned tables (`orders`, `returns`, `purchase_orders`), BigQuery `TABLE_OPTIONS` currently sets `require_partition_filter = false`.

### `orders`

```text
PARTITION BY DATE(order_timestamp)
```

Deployed clustering:

```text
CLUSTER BY store_id, customer_id
```

### `returns`

```text
PARTITION BY return_date
```

Deployed clustering: **None** (not clustered in BigQuery).

### `purchase_orders`

```text
PARTITION BY DATE(po_date)
```

Deployed clustering:

```text
CLUSTER BY vendor_id, product_id
```

### `order_items`

Deployed clustering:

```text
CLUSTER BY order_id, product_id
```

### `inventory`

Deployed clustering:

```text
CLUSTER BY store_id, product_id
```

Other master tables (`stores`, `products`, `customers`, `vendors`) and `ground_truth_metrics` are relatively small and are neither partitioned nor clustered.

## 7. Schema Boundary & Validation Reference (`ground_truth_metrics`)

The `ground_truth_metrics` table is a separate validation/reference artifact and is not part of the nine core operational tables defined by this schema.

**BigQuery Table Description:** Reference table containing benchmark KPI values used to validate analytical results. Each record represents an expected KPI value for a defined measurement grain, entity and measurement period.

In the deployed BigQuery dataset (`portfolio-2-enterprise-ai.nova_retail.ground_truth_metrics`), the table has the following physical structure (`8` columns, all nullable, no Primary Key, no Foreign Keys, no partitioning, no clustering, and no audit timestamps):

| Column | Data Type | Constraints | Description |
|---|---|---|---|
| `kpi_id` | STRING | NULLABLE | Unique identifier of the KPI associated with the benchmark record. |
| `kpi_name` | STRING | NULLABLE | Name of the KPI represented by the benchmark record. |
| `measurement_grain` | STRING | NULLABLE | Level at which the benchmark KPI value is measured, such as the relevant business entity or aggregation level. |
| `entity_id` | STRING | NULLABLE | Identifier of the business entity to which the benchmark measurement applies. Its interpretation depends on the measurement grain. |
| `measurement_period_start` | DATE | NULLABLE | Start date of the measurement period covered by the benchmark KPI value. |
| `measurement_period_end` | DATE | NULLABLE | End date of the measurement period covered by the benchmark KPI value. |
| `benchmark_value` | FLOAT64 | NULLABLE | Expected reference value of the KPI for the specified entity, measurement grain and measurement period. Used as a benchmark during analytical validation. |
| `unit` | STRING | NULLABLE | Unit in which the benchmark value is expressed, such as currency, percentage, count or another applicable measurement unit. |
