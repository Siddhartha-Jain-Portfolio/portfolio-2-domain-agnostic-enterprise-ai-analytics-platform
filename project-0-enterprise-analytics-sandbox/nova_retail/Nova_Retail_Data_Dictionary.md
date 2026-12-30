# Nova Retail Ltd. — Enterprise Data Dictionary

**Version:** 9.2 (Aligned with Owner-Approved Reporting Conventions; builds on Version 9.1 reconciled against Live BigQuery `portfolio-2-enterprise-ai.nova_retail`)  
**Status:** FINAL — APPROVED FOR PORTFOLIO USE (Semantic contract for the current Nova Retail 9-table operational database plus documented validation reference table `ground_truth_metrics`).  

This version preserves the approved 92-column operational structure and updates the business meaning, BigQuery type alignment, relationship blocks, section numbering, and validation-table documentation following live BigQuery reconciliation.

## 1. Purpose & Data Dictionary Principles

### 1.1 Purpose

This Data Dictionary defines the business meaning and technical
description of every column in Nova Retail's nine-table operational
database.

It provides a common reference for:

- Table and column meaning
- Data types
- Primary and foreign-key roles
- Nullability
- Business definitions
- Controlled values
- Relevant formulas and derived meanings
- Data relationships
- Example values
- Data ownership

The dictionary contains **92 columns across 9 core operational tables**.

The `ground_truth_metrics` validation table is not part of the nine core
operational tables and is therefore not included in this operational
Data Dictionary.

**Approved Enterprise Reporting Conventions (`Company Profile v1.0`):** Monetary columns (`unit_cost`, `unit_price`, `gross_amount`, `tax_amount`, `net_amount`, `discount_amount`, `line_net_total`, `refund_amount`) and `ground_truth_metrics.unit = 'CURRENCY'` represent Indian Rupee (`INR` / `₹`). Physical BigQuery `TIMESTAMP` fields store UTC instants, while business date reporting follows India Standard Time (`IST`, `Asia/Kolkata`) under the Calendar Year (January–December: `Q1`–`Q4`, `H1`–`H2`). `orders.payment_method` retains `Net Banking` as an approved payment method (`0` live rows).

---

### Principle 1 — Database Schema Alignment

Every column documented here belongs to the approved nine-table
operational database structure.

The table names, column names, data types, keys, and nullability must
match the database schema.

### Principle 2 — Business Meaning

Each column has one defined business meaning so that the same field is
interpreted consistently across the business.

### Principle 3 — Schema Constraints and Business Rules

Technical schema constraints and broader business rules are kept
distinct.

A schema constraint describes what values the database permits.

A business rule describes how the company uses or interprets those
values.

In Google BigQuery (`portfolio-2-enterprise-ai.nova_retail`), Primary Keys and Foreign Keys are declared as `NOT ENFORCED` metadata constraints. Value-range rules (such as `unit_cost > 0`, `1 <= quantity <= 50`, `available_stock >= 0`) and `(store_id, product_id)` uniqueness in `inventory` are **logical / business-rule constraints** and are not declared as `CHECK` or `UNIQUE` constraints in BigQuery DDL.

### Principle 4 — Stored Versus Derived Values

A formula is documented where a stored value has a defined calculation
or where a business metric is derived from stored fields.

A derived calculation is not treated as a physical database column
unless that column exists in the schema.

### Principle 5 — Controlled Values

Where the database schema defines controlled values, only those values
are valid.

---

## 2. Master / Dimension Tables

### 2.1 Stores — `stores`

**Domain:** Retail Operations

**Primary Key:** `store_id` (`NOT ENFORCED`)

**Table Grain:** One record per store or selling channel.

**Purpose:** Stores the identity, location, channel, and operational
status of each retail selling location or digital selling channel.

| Column | Data Type | Key / Constraint | Nullable | Business Definition | Example Value (Illustrative) | Data Steward |
|---|---|---|---|---|---|---|
| `store_id` | STRING | PRIMARY KEY (`NOT ENFORCED`) | No | Unique identifier for the store or selling channel. | STR-001 | Retail Operations |
| `store_name` | STRING | NOT NULL | No | Official name of the store or selling channel. | Central Store | Retail Operations |
| `channel_type` | STRING | NOT NULL | No | Identifies the selling channel. Allowed values: `Physical POS`, `E-Commerce`. | Physical POS | Retail Operations |
| `city` | STRING | NOT NULL | No | City associated with the store or selling operation. | Delhi | Retail Operations |
| `region` | STRING | NOT NULL | No | Geographic region associated with the store or selling operation. Allowed values: North, South, East, West. | North | Retail Operations |
| `status` | STRING | NOT NULL | No | Operational status. Allowed values: `ACTIVE`, `INACTIVE`, `CLOSED`. *(Note: current live BigQuery rows contain `ACTIVE` only; `INACTIVE` and `CLOSED` remain valid permitted business statuses.)* | ACTIVE | Retail Operations |
| `opened_date` | DATE | NOT NULL | No | Date on which the physical store opened or the digital selling channel went live. | 2026-01-15 | Retail Operations |
| `created_at` | TIMESTAMP | NOT NULL | No | Timestamp when the record was created. | 2026-01-15 10:00:00 | Retail Operations |
| `updated_at` | TIMESTAMP | NOT NULL | No | Timestamp when the record was last updated. | 2026-01-15 10:00:00 | Retail Operations |

### Store Relationships

```text
stores.store_id
→ orders.store_id

stores.store_id
→ inventory.store_id
```

---

### 2.2 Products — `products`

**Domain:** Product and Merchandising Management

**Primary Key:** `product_id` (`NOT ENFORCED`)

**Foreign Key:** `vendor_id` → `vendors.vendor_id` (`NOT ENFORCED`)

**Table Grain:** One record per product SKU.

**Purpose:** Stores the product master information used for sales,
inventory, procurement, pricing, tax, and product-status analysis.

| Column | Data Type | Key / Constraint | Nullable | Business Definition | Example Value (Illustrative) | Data Steward |
|---|---|---|---|---|---|---|
| `product_id` | STRING | PRIMARY KEY (`NOT ENFORCED`) | No | Unique identifier for the product SKU. | PRD-001 | Product and Merchandising Management |
| `product_name` | STRING | NOT NULL | No | Commercial name of the product. | Example Product | Product and Merchandising Management |
| `category` | STRING | NOT NULL | No | Top-level product classification. Allowed values: `Electronics`, `Apparel`, `Home Goods`. | Electronics | Product and Merchandising Management |
| `sub_category` | STRING | NOT NULL | No | More specific classification within the product category. | Mobile Accessories | Product and Merchandising Management |
| `unit_cost` | NUMERIC | NOT NULL, Logical: `> 0` | No | Standard acquisition cost of one unit of the product. | 500.00 | Product and Merchandising Management |
| `unit_price` | NUMERIC | NOT NULL, Logical: `>= 1.00` | No | Standard selling price of one unit of the product. | 750.00 | Product and Merchandising Management |
| `tax_rate` | NUMERIC | NOT NULL, Logical: `0–1` | No | Tax rate applied to the product, represented as a decimal. | 0.18 | Product and Merchandising Management |
| `vendor_id` | STRING | FOREIGN KEY (`NOT ENFORCED`), NOT NULL | No | Primary supplier of the product. Must reference `vendors.vendor_id`. | VND-001 | Product and Merchandising Management |
| `is_active` | BOOL | NOT NULL | No | Indicates whether the product is currently active. Allowed values: `TRUE`, `FALSE`. | TRUE | Product and Merchandising Management |
| `created_at` | TIMESTAMP | NOT NULL | No | Timestamp when the product record was created. | 2026-01-15 10:00:00 | Product and Merchandising Management |
| `updated_at` | TIMESTAMP | NOT NULL | No | Timestamp when the product record was last updated. | 2026-01-15 10:00:00 | Product and Merchandising Management |

### Product Relationships

```text
products.vendor_id
→ vendors.vendor_id

products.product_id
→ order_items.product_id

products.product_id
→ returns.product_id

products.product_id
→ inventory.product_id

products.product_id
→ purchase_orders.product_id
```

### Logical Data Constraints (Not Enforced by BigQuery DDL)

```text
unit_cost > 0
unit_price >= 1.00
0 <= tax_rate <= 1
```

---

### 2.3 Customers — `customers`

**Domain:** Customer and CRM Management

**Primary Key:** `customer_id` (`NOT ENFORCED`)

**Table Grain:** One record per registered customer account.

**Purpose:** Stores customer identity, contact information, loyalty
classification, commercial segment, geography, and registration
information.

| Column | Data Type | Key / Constraint | Nullable | Business Definition | Example Value (Illustrative) | Data Steward |
|---|---|---|---|---|---|---|
| `customer_id` | STRING | PRIMARY KEY (`NOT ENFORCED`) | No | Unique identifier for the customer account. | CUS-001 | Customer and CRM Management |
| `first_name` | STRING | NOT NULL | No | Customer first name. | Amit | Customer and CRM Management |
| `last_name` | STRING | NOT NULL | No | Customer last name. | Sharma | Customer and CRM Management |
| `email` | STRING | NOT NULL | No | Customer email address. | customer@example.com | Customer and CRM Management |
| `phone` | STRING | NOT NULL | No | Customer phone number. | 9000000000 | Customer and CRM Management |
| `loyalty_tier` | STRING | NOT NULL | No | Behavior-based customer loyalty classification. For the finalized Project 0 synthetic dataset, qualifying completed order counts determine the tier: 0–7 = BRONZE, 8–14 = SILVER, 15–21 = GOLD, and 22+ = PLATINUM. | GOLD | Customer and CRM Management |
| `customer_segment` | STRING | NOT NULL | No | Customer segment classification. Allowed values: RETAIL. | RETAIL | Customer and CRM Management |
| `city` | STRING | NOT NULL | No | City associated with the customer registered information. | Delhi | Customer and CRM Management |
| `region` | STRING | NOT NULL | No | Geographic region associated with the customer. Allowed values: North, South, East, West. | North | Customer and CRM Management |
| `signup_date` | TIMESTAMP | NOT NULL | No | Date on which the customer registered for the account. | 2026-01-15 10:00:00 | Customer and CRM Management |
| `created_at` | TIMESTAMP | NOT NULL | No | Timestamp when the customer record was created. | 2026-01-15 10:00:00 | Customer and CRM Management |
| `updated_at` | TIMESTAMP | NOT NULL | No | Timestamp of the latest customer-record update. For customers with qualifying purchase activity, the finalized customer process may set this to the latest qualifying order timestamp. | 2026-06-20 14:10:00 | Customer and CRM Management |

### Customer Relationships

```text
customers.customer_id
→ orders.customer_id
```

---

### 2.4 Vendors — `vendors`

**Domain:** Supplier and Procurement Management

**Primary Key:** `vendor_id` (`NOT ENFORCED`)

**Table Grain:** One record per vendor.

**Purpose:** Stores supplier identity, product category, lead time,
reliability, and contract status.

| Column | Data Type | Key / Constraint | Nullable | Business Definition | Example Value (Illustrative) | Data Steward |
|---|---|---|---|---|---|---|
| `vendor_id` | STRING | PRIMARY KEY (`NOT ENFORCED`) | No | Unique identifier for the vendor. | VND-001 | Supplier and Procurement Management |
| `vendor_name` | STRING | NOT NULL | No | Vendor or supplier name. | Example Supplier | Supplier and Procurement Management |
| `primary_category` | STRING | NOT NULL | No | Main product category supplied by the vendor. | Electronics | Supplier and Procurement Management |
| `lead_time_days` | INT64 | NOT NULL, Logical: `>= 0` | No | Standard vendor lead time in calendar days. | 7 | Supplier and Procurement Management |
| `reliability_score` | FLOAT64 | NOT NULL, Logical: `0–1` | No | Vendor reliability score on a normalized scale from 0 to 1. | 0.95 | Supplier and Procurement Management |
| `contract_status` | STRING | NOT NULL | No | Current contractual status of the vendor. Allowed values: ACTIVE. | ACTIVE | Supplier and Procurement Management |
| `created_at` | TIMESTAMP | NOT NULL | No | Timestamp when the vendor record was created. | 2026-01-15 10:00:00 | Supplier and Procurement Management |
| `updated_at` | TIMESTAMP | NOT NULL | No | Timestamp when the vendor record was last updated. | 2026-01-15 10:00:00 | Supplier and Procurement Management |

### Vendor Relationships

```text
vendors.vendor_id
→ products.vendor_id

vendors.vendor_id
→ purchase_orders.vendor_id
```

### Logical Data Constraints (Not Enforced by BigQuery DDL)

```text
lead_time_days >= 0
0 <= reliability_score <= 1
```

---

## 3. Transactional & Current-State Tables

### 3.1 Orders — `orders`

**Domain:** Sales and Revenue Operations

**Primary Key:** `order_id` (`NOT ENFORCED`)

**Foreign Keys (`NOT ENFORCED`):**

```text
customer_id → customers.customer_id
store_id    → stores.store_id
```

**Table Grain:** One record per customer order.

**Purpose:** Stores the order-level information for customer sales
transactions.

| Column | Data Type | Key / Constraint | Nullable | Business Definition | Example Value (Illustrative) | Data Steward |
|---|---|---|---|---|---|---|
| `order_id` | STRING | PRIMARY KEY (`NOT ENFORCED`) | No | Unique identifier for the customer order. | ORD-001 | Sales and Revenue Operations |
| `customer_id` | STRING | FOREIGN KEY (`NOT ENFORCED`), NOT NULL | No | Customer who placed the order. | CUS-001 | Sales and Revenue Operations |
| `store_id` | STRING | FOREIGN KEY (`NOT ENFORCED`), NOT NULL | No | Store or selling channel associated with the order. | STR-001 | Sales and Revenue Operations |
| `order_timestamp` | TIMESTAMP | NOT NULL | No | Date and time at which the order was placed. | 2026-02-01 12:30:00 | Sales and Revenue Operations |
| `order_status` | STRING | NOT NULL | No | Current order lifecycle state. Allowed values: `PENDING`, `PROCESSING`, `DISPATCHED`, `FULFILLED`, `CANCELLED`. | PENDING | Sales and Revenue Operations |
| `payment_status` | STRING | NOT NULL | No | Payment outcome. Allowed values: `APPROVED`, `DECLINED`, `REFUNDED`. | APPROVED | Sales and Revenue Operations |
| `payment_method` | STRING | NOT NULL | No | Payment method used. Allowed values: `Credit Card`, `Debit Card`, `UPI`, `Net Banking`, `Cash`. *(Note: current live BigQuery rows contain `Cash`, `Credit Card`, `Debit Card`, and `UPI`; `Net Banking` has 0 current rows while remaining a valid permitted payment method.)* | UPI | Sales and Revenue Operations |
| `gross_amount` | NUMERIC | NOT NULL, Logical: `>= 0` | No | Final economically recognized gross order value represented by the remaining economically recognized order-item lines after approved-returned lines are excluded. For a declined payment, this value is 0. | 1500.00 | Sales and Revenue Operations |
| `tax_amount` | NUMERIC | NOT NULL, Logical: `>= 0` | No | Tax associated with the final economically recognized order-item lines after approved-returned lines are excluded. For a declined payment, this value is 0. | 270.00 | Sales and Revenue Operations |
| `net_amount` | NUMERIC | NOT NULL, Logical: `>= 0` | No | Final customer amount represented by the remaining economically recognized order-item lines, equal to line net sales value plus applicable tax after approved-returned lines are excluded. For a declined payment, this value is 0. | 1770.00 | Sales and Revenue Operations |
| `created_at` | TIMESTAMP | NOT NULL | No | Timestamp when the order record was created. | 2026-01-15 10:00:00 | Sales and Revenue Operations |
| `updated_at` | TIMESTAMP | NOT NULL | No | Timestamp when the order record was last updated. | 2026-01-15 10:00:00 | Sales and Revenue Operations |

### Order Relationships

```text
orders.customer_id
→ customers.customer_id

orders.store_id
→ stores.store_id

orders.order_id
→ order_items.order_id

orders.order_id
→ returns.order_id
```

### Order-Level Financial Reconciliation

Order-level financial fields represent the recorded financial values of
the customer order.

The product-level transaction values remain represented in `order_items`,
where `line_net_total` is the authoritative line-level net value for
product-level sales analysis.

Where order-level and line-level financial values are compared, the
recorded order values should reconcile with the applicable order-line
values and the enterprise tax and discount rules defined in the Business
Rule Book.

This reconciliation does not create a second financial definition; it
ensures that the order header and its order lines describe the same
transaction.

---

### 3.2 Order Items — `order_items`

**Domain:** Sales and Revenue Operations

**Primary Key:** `order_item_id` (`NOT ENFORCED`)

**Foreign Keys (`NOT ENFORCED`):**

```text
order_id   → orders.order_id
product_id → products.product_id
```

**Table Grain:** One record per product line within an order.

**Purpose:** Stores the product-level details of a customer order,
including quantity, selling price, discount, and net line value.

| Column | Data Type | Key / Constraint | Nullable | Business Definition | Example Value (Illustrative) | Data Steward |
|---|---|---|---|---|---|---|
| `order_item_id` | STRING | PRIMARY KEY (`NOT ENFORCED`) | No | Unique identifier for the order line. | OI-001 | Sales and Revenue Operations |
| `order_id` | STRING | FOREIGN KEY (`NOT ENFORCED`), NOT NULL | No | Parent order containing the product line. | ORD-001 | Sales and Revenue Operations |
| `product_id` | STRING | FOREIGN KEY (`NOT ENFORCED`), NOT NULL | No | Product included in the order line. | PRD-001 | Sales and Revenue Operations |
| `quantity` | INT64 | NOT NULL, Logical: `1–50` | No | Number of units purchased on the order line. | 2 | Sales and Revenue Operations |
| `unit_price` | NUMERIC | NOT NULL, Logical: `>= 1.00` | No | Selling price per unit recorded for the transaction. | 750.00 | Sales and Revenue Operations |
| `discount_amount` | NUMERIC | NOT NULL, Logical: `>= 0` | No | Total discount applied to the order line. | 100.00 | Sales and Revenue Operations |
| `line_net_total` | NUMERIC | NOT NULL, Logical: `>= 0` | No | Original order-line transaction value after the recorded discount. This value is retained as line-level history even when an approved return later reduces the final order-level financial values. | 1400.00 | Sales and Revenue Operations |
| `created_at` | TIMESTAMP | NOT NULL | No | Timestamp when the order-line record was created. | 2026-01-15 10:00:00 | Sales and Revenue Operations |
| `updated_at` | TIMESTAMP | NOT NULL | No | Timestamp when the order-line record was last updated. | 2026-01-15 10:00:00 | Sales and Revenue Operations |

### Order Item Formula

```text
line_net_total =
(quantity × unit_price) - discount_amount
```

The stored `line_net_total` should reconcile with this formula.

---

### 3.3 Returns — `returns`

**Domain:** Returns and Reverse Logistics

**Primary Key:** `return_id` (`NOT ENFORCED`)

**Foreign Keys (`NOT ENFORCED`):**

```text
order_id      → orders.order_id
order_item_id → order_items.order_item_id
product_id    → products.product_id
```

**Table Grain:** One record per returned product item/ticket.

**Purpose:** Stores customer return requests, return decisions,
returned-product condition, and refund amounts.

| Column | Data Type | Key / Constraint | Nullable | Business Definition | Example Value (Illustrative) | Data Steward |
|---|---|---|---|---|---|---|
| `return_id` | STRING | PRIMARY KEY (`NOT ENFORCED`) | No | Unique identifier for the return record. | RET-001 | Returns and Reverse Logistics |
| `order_id` | STRING | FOREIGN KEY (`NOT ENFORCED`), NOT NULL | No | Original customer order associated with the return. | ORD-001 | Returns and Reverse Logistics |
| `order_item_id` | STRING | FOREIGN KEY (`NOT ENFORCED`), NOT NULL | No | Specific order line associated with the returned product. Must reference `order_items.order_item_id`. | OI-001 | Returns and Reverse Logistics |
| `product_id` | STRING | FOREIGN KEY (`NOT ENFORCED`), NOT NULL | No | Product being returned. | PRD-001 | Returns and Reverse Logistics |
| `return_date` | DATE | NOT NULL | No | Date on which the return was requested. Return eligibility is evaluated against the original purchase date derived from `orders.order_timestamp` for the associated order. | 2026-02-10 | Returns and Reverse Logistics |
| `return_reason` | STRING | NOT NULL | No | Recorded reason for the return. Allowed values: `DEFECTIVE_ITEM`, `WRONG_SIZE`, `NOT_AS_DESCRIBED`, `CUSTOMER_REMORSE`. | DEFECTIVE_ITEM | Returns and Reverse Logistics |
| `return_condition` | STRING | NOT NULL | No | Condition of the returned product. Allowed values: `RESTOCKABLE`, `DAMAGED`, `DISCARD`. | RESTOCKABLE | Returns and Reverse Logistics |
| `return_status` | STRING | NOT NULL | No | Return decision status. Allowed values: `APPROVED`, `REJECTED`, `PENDING`. | PENDING | Returns and Reverse Logistics |
| `refund_amount` | NUMERIC | NOT NULL, Logical: `>= 0` | No | Refund amount issued or authorized for the return. For an approved return, the refund equals the original line net value plus applicable line tax; rejected and pending returns carry zero refund. | 700.00 | Returns and Reverse Logistics |
| `created_at` | TIMESTAMP | NOT NULL | No | Timestamp when the return record was created. | 2026-01-15 10:00:00 | Returns and Reverse Logistics |
| `updated_at` | TIMESTAMP | NOT NULL | No | Timestamp when the return record was last updated. | 2026-01-15 10:00:00 | Returns and Reverse Logistics |

---

### 3.4 Inventory — `inventory`

**Domain:** Inventory and Stock Management

**Primary Key:** `inventory_id` (`NOT ENFORCED`)

**Foreign Keys (`NOT ENFORCED`):**

```text
store_id   → stores.store_id
product_id → products.product_id
```

**Table Grain:** One current inventory position per store-product
combination.

**Purpose:** Represents the current stock position of each product at
each store.

This is a **current-position table**, not a historical inventory
movement ledger.

| Column | Data Type | Key / Constraint | Nullable | Business Definition | Example Value (Illustrative) | Data Steward |
|---|---|---|---|---|---|---|
| `inventory_id` | STRING | PRIMARY KEY (`NOT ENFORCED`) | No | Unique identifier for the inventory-position record. | INV-001 | Inventory and Stock Management |
| `store_id` | STRING | FOREIGN KEY (`NOT ENFORCED`), NOT NULL | No | Store holding the inventory. | STR-001 | Inventory and Stock Management |
| `product_id` | STRING | FOREIGN KEY (`NOT ENFORCED`), NOT NULL | No | Product whose inventory position is being tracked. | PRD-001 | Inventory and Stock Management |
| `available_stock` | INT64 | NOT NULL, Logical: `>= 0` | No | Units currently available for sale. | 100 | Inventory and Stock Management |
| `reserved_stock` | INT64 | NOT NULL, Logical: `>= 0` | No | Units reserved for customer orders. | 10 | Inventory and Stock Management |
| `reorder_point` | INT64 | NOT NULL, Logical: `> 0` | No | Stock level at or below which replenishment should be reviewed. | 25 | Inventory and Stock Management |
| `last_restock_date` | DATE | NOT NULL | No | Date on which the latest qualifying procurement receipt became sellable after the required quality-control approval and two-day availability buffer. | 2026-01-28 | Inventory and Stock Management |
| `last_updated` | TIMESTAMP | NOT NULL | No | Timestamp of the latest inventory-position update. | 2026-02-01 09:00:00 | Inventory and Stock Management |
| `created_at` | TIMESTAMP | NOT NULL | No | Timestamp when the inventory record was created. | 2026-01-15 10:00:00 | Inventory and Stock Management |
| `updated_at` | TIMESTAMP | NOT NULL | No | Timestamp when the inventory record was last updated. | 2026-01-15 10:00:00 | Inventory and Stock Management |

#### Logical Inventory Uniqueness (Not Enforced by BigQuery DDL)

The current inventory position is unique for each store-product
combination:

```text
(store_id, product_id) → UNIQUE
```

---

### 3.5 Purchase Orders — `purchase_orders`

**Domain:** Procurement and Inbound Supply Chain

**Primary Key:** `po_id` (`NOT ENFORCED`)

**Foreign Keys (`NOT ENFORCED`):**

```text
vendor_id  → vendors.vendor_id
product_id → products.product_id
```

**Table Grain:** One record per supplier purchase order.

**Purpose:** Records procurement orders, delivery dates, and the quality
control outcome of received products.

| Column | Data Type | Key / Constraint | Nullable | Business Definition | Example Value (Illustrative) | Data Steward |
|---|---|---|---|---|---|---|
| `po_id` | STRING | PRIMARY KEY (`NOT ENFORCED`) | No | Unique purchase-order identifier. | PO-001 | Procurement and Inbound Supply Chain |
| `vendor_id` | STRING | FOREIGN KEY (`NOT ENFORCED`), NOT NULL | No | Vendor receiving the purchase order. | VND-001 | Procurement and Inbound Supply Chain |
| `product_id` | STRING | FOREIGN KEY (`NOT ENFORCED`), NOT NULL | No | Product being procured. | PRD-001 | Procurement and Inbound Supply Chain |
| `order_quantity` | INT64 | NOT NULL, Logical: `> 0` | No | Number of units ordered from the vendor. | 100 | Procurement and Inbound Supply Chain |
| `po_date` | TIMESTAMP | NOT NULL | No | Date and time when the purchase order was issued. | 2026-01-20 10:00:00 | Procurement and Inbound Supply Chain |
| `expected_delivery_date` | DATE | NOT NULL | No | Expected delivery date based on the purchase-order date and vendor lead time. | 2026-01-27 | Procurement and Inbound Supply Chain |
| `actual_delivery_date` | TIMESTAMP | NULLABLE | Yes | Date and time when the purchase order delivery was received. Remains NULL when the delivery has not occurred. | 2026-01-26 15:30:00 | Procurement and Inbound Supply Chain |
| `qc_status` | STRING | NOT NULL | No | Quality-control outcome. Allowed values: `PASS`, `FAIL`, `PENDING`. | PASS | Procurement and Inbound Supply Chain |
| `created_at` | TIMESTAMP | NOT NULL | No | Timestamp when the purchase-order record was created. | 2026-01-15 10:00:00 | Procurement and Inbound Supply Chain |
| `updated_at` | TIMESTAMP | NOT NULL | No | Timestamp when the purchase-order record was last updated. | 2026-01-15 10:00:00 | Procurement and Inbound Supply Chain |

---

## 4. Derived Fields, Controlled Values & Transaction Meanings

The derived fields, controlled values, formulas, and transactional meanings already documented within the approved table definitions remain part of this Data Dictionary. No additional business definitions are introduced in this section.

## 5. Cross-Table Relationship Dictionary

| Parent Table | Child Table | Foreign Key | Business Meaning |
|---|---|---|---|
| `vendors` | `products` | `products.vendor_id` | Identifies the primary supplier of a product. |
| `customers` | `orders` | `orders.customer_id` | Identifies the customer who placed an order. |
| `stores` | `orders` | `orders.store_id` | Identifies the store or selling channel associated with an order. |
| `orders` | `order_items` | `order_items.order_id` | Connects each product line to its parent order. |
| `products` | `order_items` | `order_items.product_id` | Identifies the product sold in the order line. |
| `orders` | `returns` | `returns.order_id` | Connects a return to its original order. |
| `order_items` | `returns` | `returns.order_item_id` | Identifies the exact order line associated with the return. |
| `products` | `returns` | `returns.product_id` | Identifies the returned product. |
| `stores` | `inventory` | `inventory.store_id` | Identifies the store holding the stock. |
| `products` | `inventory` | `inventory.product_id` | Identifies the product whose stock is being tracked. |
| `vendors` | `purchase_orders` | `purchase_orders.vendor_id` | Identifies the vendor receiving the purchase order. |
| `products` | `purchase_orders` | `purchase_orders.product_id` | Identifies the product being procured. |

---

## 6. Finalized Business Meaning Additions

The following meanings are explicitly aligned to the finalized Business Rule Book.

### Order-Level Financial Values

```text
orders.gross_amount =
SUM(quantity × unit_price across economically recognized order-item lines)
```

```text
orders.tax_amount =
SUM(applicable tax across economically recognized order-item lines)
```

```text
orders.net_amount =
SUM(line_net_total across economically recognized order-item lines)
+
orders.tax_amount
```

An order-item line with an approved return is removed from the final
order-level financial calculation.

A declined payment carries:

```text
gross_amount = 0
tax_amount = 0
net_amount = 0
```

### Return and Refund Meaning

Return eligibility is based on the original purchase:

```text
return_date <= DATE(order_timestamp) + 14 days
```

For an approved return:

```text
Original Line Net Value =
(quantity × unit_price) - discount_amount
```

```text
Applicable Line Tax =
Original Line Net Value × Applicable Tax Rate
```

```text
Refund Amount =
Original Line Net Value + Applicable Line Tax
```

Rejected and pending returns carry zero refund amount.

### Customer Loyalty Meaning

A qualifying order for loyalty progression satisfies:

```text
order_status = FULFILLED
AND
payment_status IN (APPROVED, REFUNDED)
AND
net_amount > 0
```

The approved customer-count thresholds are:

```text
0–7   → BRONZE
8–14  → SILVER
15–21 → GOLD
22+   → PLATINUM
```

### Procurement and Sellable Inventory Timing

A qualifying receipt becomes sellable only after:

```text
Actual Delivery
→ QC PASS
→ 2-Day Buffer
→ Product Available for Sale
```

```text
Sellable Date =
DATE(actual_delivery_date) + 2 calendar days
```

QC `FAIL` and `PENDING` receipts do not become normal sellable stock.

---

## 7. Validation Reference Table — `ground_truth_metrics`

The `ground_truth_metrics` table (`portfolio-2-enterprise-ai.nova_retail.ground_truth_metrics`) is a separate validation/reference table outside the nine-table operational model. In BigQuery it has no declared Primary Key, no Foreign Keys, and no audit timestamps (`created_at`/`updated_at`), and carries deployed BigQuery table-level and column-level `OPTIONS(description)` metadata.

**Purpose (BigQuery Table Description):** Reference table containing benchmark KPI values used to validate analytical results. Each record represents an expected KPI value for a defined measurement grain, entity and measurement period.

**Table Grain:** One benchmark metric record per KPI, measurement grain, entity, and period.

| Column | Data Type | Key / Constraint | Nullable | Business Definition | Example Value (Illustrative) | Data Steward |
|---|---|---|---|---|---|---|
| `kpi_id` | STRING | NULLABLE | Yes | Unique identifier of the KPI associated with the benchmark record. | KPI-FIN-01 | Data & Analytics Engineering |
| `kpi_name` | STRING | NULLABLE | Yes | Name of the KPI represented by the benchmark record. | Gross Profit Margin | Data & Analytics Engineering |
| `measurement_grain` | STRING | NULLABLE | Yes | Level at which the benchmark KPI value is measured, such as the relevant business entity or aggregation level. | ENTERPRISE | Data & Analytics Engineering |
| `entity_id` | STRING | NULLABLE | Yes | Identifier of the business entity to which the benchmark measurement applies. Its interpretation depends on the measurement grain. | NULL | Data & Analytics Engineering |
| `measurement_period_start` | DATE | NULLABLE | Yes | Start date of the measurement period covered by the benchmark KPI value. | 2024-01-01 | Data & Analytics Engineering |
| `measurement_period_end` | DATE | NULLABLE | Yes | End date of the measurement period covered by the benchmark KPI value. | 2026-06-30 | Data & Analytics Engineering |
| `benchmark_value` | FLOAT64 | NULLABLE | Yes | Expected reference value of the KPI for the specified entity, measurement grain and measurement period. Used as a benchmark during analytical validation. | 27.7061258 | Data & Analytics Engineering |
| `unit` | STRING | NULLABLE | Yes | Unit in which the benchmark value is expressed, such as currency, percentage, count or another applicable measurement unit. | PERCENT | Data & Analytics Engineering |

---

## 8. Data Dictionary Scope & Boundary

This Data Dictionary documents the business meaning and technical
metadata of the **92 columns across the 9 approved core operational tables**,
as well as the **8 columns of the separate `ground_truth_metrics` validation table** (`100` columns across `10` total deployed BigQuery tables).

This version (`9.2`) is the reconciled semantic contract for the finalized Project 0 database and dataset (`portfolio-2-enterprise-ai.nova_retail`).

