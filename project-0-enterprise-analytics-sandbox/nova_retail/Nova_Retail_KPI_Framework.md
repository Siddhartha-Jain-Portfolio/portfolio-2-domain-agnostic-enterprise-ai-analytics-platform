# Nova Retail Ltd. — Enterprise KPI Framework

**Version:** 4.3  
**Status:** FINAL — APPROVED FOR PORTFOLIO USE (Reconciled KPI benchmark definition incorporating final B1/B2/B3 KPI decisions, IST reporting alignment, Database Schema v6.0, Data Dictionary v9.2, Metadata Catalog v1.3, Business Rule Book v1.0, and live BigQuery `portfolio-2-enterprise-ai.nova_retail`).

## 1. Purpose

The Enterprise KPI Framework defines the core measures Nova Retail uses
to evaluate financial performance, operational efficiency, supplier
performance, customer outcomes, and digital-channel performance.

Each KPI provides:

- A defined business question
- A mathematical formula
- Defined source information
- A measurement population
- A measurement period
- A measurement grain
- A stakeholder use
- A clear interpretation

The framework provides one consistent measurement definition for each
core KPI.

---

# 2. KPI Design Principles

### 2.1 Clear Calculation

Every KPI must have a defined formula, source information, measurement
population, measurement period, and interpretation.

### 2.2 Direct Business Measurement

KPIs should be based on measurable business events such as completed
sales, customer orders, inventory positions, vendor deliveries, and
customer returns.

### 2.3 Consistent Roll-Up

Ratio KPIs should be recalculated from their underlying numerator and
denominator when moving to a broader level.

For example:

```text
Enterprise Rate =
Total Numerator
/
Total Denominator
× 100
```

Store-level or regional percentages should not simply be averaged when
the underlying populations differ.

### 2.4 Current-State vs Period-Based Measures

Current-state KPIs represent the position at a specific measurement time.

Period-based KPIs measure activity or performance over a defined period.

### 2.5 Approved Reporting & Calendar Conventions

All KPIs follow the owner-approved conventions established in `Nova_Retail_Company_Profile.md` (`v1.0`):

- **Reporting Currency:** Indian Rupee (`INR` / `₹`) for all monetary KPIs (`KPI-FIN-02`, `KPI-OPS-01`) and financial inputs.
- **Business Timezone:** India Standard Time (`IST`, `Asia/Kolkata`, `UTC+05:30`). Physical BigQuery `TIMESTAMP` values are stored in `UTC` (`DATE(order_timestamp)`, `DATE(actual_delivery_date)` partition/timestamp defaults), whereas all approved business reporting-period boundaries and date comparisons use `IST` (`DATE(..., 'Asia/Kolkata')`). Converting to `IST` shifts `10,710` `orders` (`25` orders onto `2026-07-01` `Q3 2026`) and `77` `purchase_orders.actual_delivery_date` rows (`6` deliveries onto `2026-07-01` `Q3 2026`), changing `KPI-OPS-02` full-span compliance from `72.458485216686924%` (`UTC`) to `72.29647630619684%` (`IST`). Pending BigQuery SQL updates to `ground_truth_metrics` are tracked in `Nova_Retail_Ground_Truth_Reports.md` (`v1.1`).
- **Fiscal Calendar:** Calendar Year (`January–December`), with `Q1` (Jan–Mar), `Q2` (Apr–Jun), `Q3` (Jul–Sep), `Q4` (Oct–Dec), `H1` (Jan–Jun), and `H2` (Jul–Dec).

---

# 3. KPI Directory

| KPI ID | KPI Name | Domain | Primary Owner |
|---|---|---|---|
| `KPI-FIN-01` | Gross Profit Margin | Finance | Finance & Accounting |
| `KPI-FIN-02` | Average Order Value | Finance / Sales | Finance & Accounting |
| `KPI-FIN-03` | Net Revenue Realization Rate | Finance | Finance & Accounting |
| `KPI-OPS-01` | Inventory Stock Value | Operations | Supply Chain & Procurement |
| `KPI-OPS-02` | Vendor Lead-Time Compliance Rate | Operations | Supply Chain & Procurement |
| `KPI-OPS-03` | Current Stockout Rate | Operations | Sales & Retail Operations |
| `KPI-CUST-01` | Approved Product Return Record Rate | Customer | Sales & Retail Operations |
| `KPI-CUST-02` | E-Commerce Order Fulfillment Rate | Customer / Digital | Sales & Retail Operations |

---

# 4. Financial KPIs

## KPI-FIN-01 — Gross Profit Margin

### Business Question

How much gross profit does Nova Retail generate from completed sales
after accounting for the cost of products sold?

### Formula

```text
Gross Profit Margin (%) =
(Net Revenue - Cost of Goods Sold)
/
Net Revenue
× 100
```

### Source Information

**Net Revenue**

```text
SUM(order_items.line_net_total)
```

**Cost of Goods Sold**

```text
SUM(order_items.quantity × products.unit_cost)
```

### Source Fields

| Business Element | Source |
|---|---|
| Completed sale | `orders.order_status` |
| Order | `orders.order_id` |
| Product-level sale | `order_items.order_id` |
| Product | `order_items.product_id` |
| Quantity sold | `order_items.quantity` |
| Net line revenue | `order_items.line_net_total` |
| Unit product cost | `products.unit_cost` |
| Order date / timestamp | `orders.order_timestamp` |

### Measurement Population

Only completed customer orders are included. Do not exclude `APPROVED` returns or orders with `payment_status = 'REFUNDED'`; `KPI-FIN-01` is intentionally calculated on a **gross-of-returns** basis using original fulfilled `order_items.line_net_total` (`orders.order_status = 'FULFILLED'`, covering both `payment_status = 'APPROVED'` and `payment_status = 'REFUNDED'`).

```text
orders.order_status = 'FULFILLED'
```

### Measurement Period

Selected reporting period based on the fulfilled order date, using **`DATE(orders.order_timestamp, 'Asia/Kolkata')`** filtered by `orders.order_status = 'FULFILLED'`. Because a dedicated `fulfilled_date` column does not exist in `orders`, `DATE(orders.order_timestamp, 'Asia/Kolkata')` is the approved operational reporting proxy (no new database column is created).

### Measurement Grain

- **Operational:** Daily / Store / Product
- **Tactical:** Weekly / Category / Region
- **Strategic:** Monthly / Enterprise

### Stakeholder Use

**Primary:** Finance & Accounting

**Also Used By:** Executive Leadership, Sales & Retail Operations

### Interpretation

A higher margin indicates that Nova Retail retains more gross profit
from completed sales after product costs.

A lower margin may indicate higher product costs, heavier discounting,
pricing pressure, or a change in product mix.

---

## KPI-FIN-02 — Average Order Value

### Business Question

What is the average gross value of a completed customer order?

### Formula

```text
Average Order Value =
SUM(orders.gross_amount)
/
COUNT(DISTINCT orders.order_id)
```

### Source Fields

| Business Element | Source |
|---|---|
| Order | `orders.order_id` |
| Completed order | `orders.order_status` |
| Gross order value | `orders.gross_amount` |
| Store / channel | `orders.store_id` |
| Channel | `stores.channel_type` |
| Order date / timestamp | `orders.order_timestamp` |

### Measurement Population

Only completed customer orders are included (`orders.order_status = 'FULFILLED'`). Under Business Rule `BR-SALES-06`, the numerator `orders.gross_amount` excludes line value for `APPROVED` returns, while the denominator `COUNT(DISTINCT orders.order_id)` retains **all** `FULFILLED` orders—including orders with `payment_status = 'REFUNDED'` and fully-returned orders whose `orders.gross_amount = ₹0` (`200` orders in current data).

```text
orders.order_status = 'FULFILLED'
```

### Measurement Period

Selected reporting period based on the fulfilled order date, using **`DATE(orders.order_timestamp, 'Asia/Kolkata')`** filtered by `orders.order_status = 'FULFILLED'`. Because a dedicated `fulfilled_date` column does not exist in `orders`, `DATE(orders.order_timestamp, 'Asia/Kolkata')` is the approved operational reporting proxy (no new database column is created).

### Measurement Grain

- **Operational:** Daily / Store / Channel
- **Tactical:** Weekly / Channel
- **Strategic:** Monthly / Enterprise

### Stakeholder Use

**Primary:** Finance & Accounting

**Also Used By:** Executive Leadership, Sales & Retail Operations

### Interpretation

A higher AOV means customers are spending more per completed order on
average.

A lower AOV may indicate smaller baskets, lower-value purchases, or
changes in customer buying behaviour.

---

## KPI-FIN-03 — Net Revenue Realization Rate

### Business Question

How much of completed gross sales value remains after discounts and the
pre-tax sales value of approved customer returns?

### Formula

```text
Net Revenue Realization Rate (%) =
(Gross Revenue - Discounts - Approved Return Sales Value)
/
Gross Revenue
× 100
```

### Source Information

**Gross Revenue**

```text
SUM(order_items.quantity × order_items.unit_price)
```

for fulfilled customer orders.

**Discounts**

```text
SUM(order_items.discount_amount)
```

for fulfilled customer orders.

**Approved Return Sales Value**

```text
SUM(order_items.line_net_total)
```

for order items associated with approved returns:

```text
returns.return_status = 'APPROVED'
```

This uses the original pre-tax sales value of the returned order item.
It does not use `returns.refund_amount` directly because the finalized
refund includes applicable tax, while Gross Revenue and Discounts are
measured on a pre-tax sales basis.

### Source Fields

| Business Element | Source |
|---|---|
| Completed order | `orders.order_status` |
| Order | `orders.order_id` |
| Order date / timestamp | `orders.order_timestamp` |
| Product-level sale | `order_items.order_id` |
| Quantity | `order_items.quantity` |
| Unit selling price | `order_items.unit_price` |
| Discount | `order_items.discount_amount` |
| Line net sales value | `order_items.line_net_total` |
| Return | `returns.return_id` |
| Return order | `returns.order_id` |
| Return order item | `returns.order_item_id` |
| Return date | `returns.return_date` |
| Return status | `returns.return_status` |

### Measurement Population

Sales components are based on completed customer orders.
Approved return sales value is based on approved return records associated
with the same reporting population.

```text
orders.order_status = 'FULFILLED'
```

```text
returns.return_status = 'APPROVED'
```

### Measurement Period

Gross revenue, discounts, and approved return sales value must be
measured within the same IST reporting period:

- **Fulfilled Order Date (`Gross Revenue` and `Discounts`):** Use **`DATE(orders.order_timestamp, 'Asia/Kolkata')`** filtered by `orders.order_status = 'FULFILLED'`. Because a dedicated `fulfilled_date` column does not exist, this is the approved operational reporting proxy.
- **Approved Return Date (`Approved Return Sales Value`):** Use **`returns.return_date`** filtered by `returns.return_status = 'APPROVED'`. Because a dedicated approval timestamp does not exist, this is the available return-event `DATE` column used as the operational reporting date.

### Measurement Grain

- **Operational:** Daily / Store
- **Tactical:** Monthly / Region
- **Strategic:** Quarterly / Enterprise

### Stakeholder Use

**Primary:** Finance & Accounting

**Also Used By:** Executive Leadership

### Interpretation

A higher realization rate indicates that a larger share of completed gross
sales value remains after discounts and approved returned-line sales value.

Because the KPI is defined on a pre-tax sales basis, it should not be
interpreted as a cash refund rate or a tax-inclusive revenue rate.

### Measurement Boundary

This KPI is a **pre-tax sales realization measure**.

It is distinct from the actual tax-inclusive `returns.refund_amount`.


# 5. Operations KPIs

## KPI-OPS-01 — Inventory Stock Value

### Business Question

What is the current financial value of sellable inventory held across
the retail operation?

### Formula

```text
Inventory Stock Value =
SUM(inventory.available_stock × products.unit_cost)
```

### Source Fields

| Business Element | Source |
|---|---|
| Inventory location | `inventory.store_id` |
| Product | `inventory.product_id` |
| Available stock | `inventory.available_stock` |
| Unit product cost | `products.unit_cost` |

### Measurement Population

Currently available sellable inventory is included.

### Measurement Period

Point-in-time measurement at the inventory observation time.

### Measurement Grain

- **Operational:** Current / Store / Product
- **Tactical:** Current / Region / Category
- **Strategic:** Current / Enterprise

### Stakeholder Use

**Primary:** Supply Chain & Procurement

**Also Used By:** Executive Leadership, Sales & Retail Operations,
Finance & Accounting

### Interpretation

This KPI measures the current cost value of available inventory.

A higher value is not automatically better. Excess inventory may tie up
capital, while very low inventory may increase stockout risk.

### Measurement Boundary

This is a **current-state KPI**.

It should not be presented as:

- Inventory turnover
- Average inventory value
- Historical inventory trend

unless historical inventory observations are available.

---

## KPI-OPS-02 — Vendor Lead-Time Compliance Rate

### Business Question

What percentage of completed vendor deliveries arrived on or before the
expected delivery date?

### Formula

```text
Vendor Lead-Time Compliance Rate (%) =
On-Time Completed Deliveries
/
Total Completed Deliveries
× 100
```

### Source Fields

| Business Element | Source |
|---|---|
| Purchase order | `purchase_orders.po_id` |
| Vendor | `purchase_orders.vendor_id` |
| Purchase order date | `purchase_orders.po_date` |
| Expected delivery | `purchase_orders.expected_delivery_date` |
| Actual delivery | `purchase_orders.actual_delivery_date` |
| Vendor lead time | `vendors.lead_time_days` |

### Measurement Population

A purchase order is included as a completed delivery when:

```text
purchase_orders.actual_delivery_date IS NOT NULL
```

An on-time delivery is:

```text
DATE(actual_delivery_date, 'Asia/Kolkata') <= expected_delivery_date
```

A significant delay is:

```text
DATE(actual_delivery_date, 'Asia/Kolkata') >
expected_delivery_date + 10 calendar days
```

### Measurement Period

Selected reporting period based on **`DATE(purchase_orders.actual_delivery_date, 'Asia/Kolkata')`** (evaluated in `IST`, `Asia/Kolkata`, vs. BigQuery UTC storage of `actual_delivery_date`).

### Measurement Grain

- **Operational:** Individual Delivery / Vendor
- **Tactical:** Monthly / Vendor
- **Strategic:** Quarterly / Supply Chain

### Stakeholder Use

**Primary:** Supply Chain & Procurement

**Also Used By:** Executive Leadership, Finance & Accounting

### Interpretation

A higher rate indicates stronger vendor delivery reliability.

A lower rate may indicate supplier capacity problems, delivery
disruptions, procurement planning issues, or vendor reliability
concerns.

---

## KPI-OPS-03 — Current Stockout Rate

### Business Question

What percentage of active product-location positions currently have no
available sellable stock?

### Formula

```text
Current Stockout Rate (%) =
Active Product-Location Positions
with Available Stock = 0
/
Total Active Product-Location Positions
× 100
```

### Source Fields

| Business Element | Source |
|---|---|
| Inventory location | `inventory.store_id` |
| Product | `inventory.product_id` |
| Available stock | `inventory.available_stock` |
| Active product | `products.is_active` |
| Product category | `products.category` |
| Store | `stores.store_id` |
| Store status | `stores.status` |
| Region | `stores.region` |

### Measurement Population

The calculation focuses on active products and active operating stores.

```text
products.is_active = TRUE
```

```text
stores.status = 'ACTIVE'
```

### Measurement Period

Point-in-time measurement at the inventory observation time.

### Measurement Grain

- **Operational:** Current / Store / Product
- **Tactical:** Current / Region / Category
- **Strategic:** Current / Enterprise

### Stakeholder Use

**Primary:** Sales & Retail Operations

**Also Used By:** Supply Chain & Procurement, Executive Leadership

### Interpretation

A higher stockout rate indicates greater current product-availability
risk.

### Measurement Boundary

This is a **current-state stockout measure**.

It does not measure historical stockout events or the duration of
stockouts.

---

# 6. Customer & Digital KPIs

## KPI-CUST-01 — Approved Product Return Record Rate

### Business Question

What proportion of fulfilled order-item records is associated with an
approved customer return?

### Definition

This KPI measures approved return records against fulfilled order-item
records.

Because a returned-unit quantity is not defined as a business measure,
this is a **return-record rate**, not a returned-unit rate.

### Formula

```text
Approved Product Return Record Rate (%) =
Approved Return Records
/
Fulfilled Order-Item Records
× 100
```

### Source Fields

| Business Element | Source |
|---|---|
| Return | `returns.return_id` |
| Return order | `returns.order_id` |
| Return order item | `returns.order_item_id` |
| Return date | `returns.return_date` |
| Returned product | `returns.product_id` |
| Return status | `returns.return_status` |
| Order item | `order_items.order_item_id` |
| Order item order | `order_items.order_id` |
| Order item product | `order_items.product_id` |
| Completed order | `orders.order_status` |
| Order date / timestamp | `orders.order_timestamp` |

### Measurement Population

Numerator:

```text
returns.return_status = 'APPROVED'
```

Denominator:

Fulfilled order-item records associated with completed customer orders (joined via `returns.order_item_id = order_items.order_item_id` per `BR-CUST-02`).

```text
orders.order_status = 'FULFILLED'
```

### Measurement Period

This KPI is an **event-date reporting measure** (not an order-cohort measure) within the selected IST reporting period:

- **Numerator (`Approved Return Records`):** Filter `returns.return_status = 'APPROVED'` using **`returns.return_date`** within the reporting period.
- **Denominator (`Fulfilled Order-Item Records`):** Filter `orders.order_status = 'FULFILLED'` using **`DATE(orders.order_timestamp, 'Asia/Kolkata')`** within the same reporting period.

### Measurement Grain

- **Operational:** Daily / Store / Product
- **Tactical:** Weekly / Region / Category
- **Strategic:** Monthly / Enterprise

### Stakeholder Use

**Primary:** Sales & Retail Operations

**Also Used By:** Executive Leadership, Finance & Accounting

### Interpretation

A higher return-record rate may indicate product-quality issues,
expectation gaps, sizing or description problems, or customer
dissatisfaction.

Return reasons should be considered alongside the KPI.

### Measurement Boundary

This KPI is a **return-record rate**.

It should not be described as a returned-unit rate because returned
quantity is not part of the defined business measure.

---

## KPI-CUST-02 — E-Commerce Order Fulfillment Rate

### Business Question

What percentage of e-commerce customer orders reach the completed
fulfillment state?

### Formula

```text
E-Commerce Order Fulfillment Rate (%) =
Fulfilled E-Commerce Orders
/
Total E-Commerce Orders
× 100
```

### Source Fields

| Business Element | Source |
|---|---|
| Order | `orders.order_id` |
| Order date / timestamp | `orders.order_timestamp` |
| Selling location / channel source | `orders.store_id` |
| Order status | `orders.order_status` |
| Store | `stores.store_id` |
| Channel | `stores.channel_type` |

### Measurement Population

E-commerce orders are identified through the digital selling channel:

```text
stores.channel_type = 'E-Commerce'
```

Fulfilled orders are identified through:

```text
orders.order_status = 'FULFILLED'
```

### Measurement Period

Selected reporting period based on **`DATE(orders.order_timestamp, 'Asia/Kolkata')`** (evaluated in `IST`, `Asia/Kolkata`).

### Measurement Grain

- **Operational:** Daily / E-Commerce
- **Tactical:** Weekly / Digital Channel
- **Strategic:** Monthly / Enterprise

### Stakeholder Use

**Primary:** Sales & Retail Operations

**Also Used By:** Executive Leadership, Data & Analytics Engineering

### Interpretation

A higher rate indicates stronger completion of digital customer orders.

A lower rate may indicate fulfillment delays, processing problems,
operational capacity issues, or order cancellations.

### Measurement Boundary

This KPI measures **order fulfillment**.

It is not a cart-abandonment measure because cart activity is a separate
business event.

---

# 7. Metric Granularity & Aggregation Rules

## 7.1 Measurement Hierarchy

KPIs may be viewed across the following levels:

```text
Store
  ↓
Region
  ↓
Enterprise
```

and across relevant time periods:

```text
Daily
  ↓
Weekly
  ↓
Monthly
  ↓
Quarterly
```

The available grain depends on the KPI's underlying business event and
source information.

---

## 7.2 Ratio KPIs

Ratio-based KPIs must be recalculated from the underlying numerator and
denominator when moving to a broader level.

```text
Broader-Level KPI =
Total Numerator
/
Total Denominator
× 100
```

Store-level or regional percentages should not simply be averaged when
the underlying populations differ.

---

## 7.3 Average Order Value

When moving to a broader level:

```text
AOV =
Total Gross Order Value
/
Total Completed Orders
```

Store-level AOVs should not simply be averaged when stores have different
numbers of orders.

---

## 7.4 Vendor Compliance

When moving from individual vendors to a broader supply-chain view:

```text
Vendor Compliance Rate =
Total On-Time Completed Deliveries
/
Total Completed Deliveries
× 100
```

---

## 7.5 Current-State KPIs

Current-state KPIs such as:

- Inventory Stock Value
- Current Stockout Rate

represent the position at the measurement time.

They should not be combined across different dates as though each
observation represented an independent period.

---

# 8. KPI Validation Notes

The KPI calculations must follow the applicable business rules.

The following business boundaries are particularly relevant:

| Area | Required Boundary |
|---|---|
| Selling Price | `Unit Selling Price ≥ 1.00` |
| Discount | `Discount ≤ 50%` absolute maximum |
| Quantity | `1 ≤ Quantity ≤ 50` |
| Available Stock | `Available Stock ≥ 0` |
| Reserved Stock | `Reserved Stock ≥ 0` |
| Reorder Point | `Reorder Point > 0` |
| Purchase Quantity | `Purchase Quantity > 0` |
| Delivery Timing | `Actual Delivery Date ≥ Purchase Order Date` |
| Vendor Reliability | `0.00 ≤ Reliability Score ≤ 1.00` |
| Return Window | `Return Date ≤ Purchase Date + 14 days` |
| Refund | `Refund Amount ≤ Original Line Net Value + Applicable Line Tax` |

These are validation boundaries rather than new KPI definitions. The
Business Rule Book remains the authoritative source for the underlying
business rules.

---

# 9. Ground-Truth Benchmark Scope

The framework contains **8 approved KPIs**. All eight KPIs are eligible for
inclusion in the Project 0 `ground_truth_metrics` benchmark layer, subject
to the KPI calculation definitions and measurement boundaries documented in
this framework.

The ground-truth benchmark table should preserve the KPI ID, KPI name,
source tables, source fields, measurement grain, measurement period, and
calculated benchmark value so that later AI-generated results can be
compared against the same approved definitions.
