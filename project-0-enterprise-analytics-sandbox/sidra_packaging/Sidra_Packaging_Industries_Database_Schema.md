# Sidra Packaging Industries — Database Schema

**Document ID:** `SIDRA-PACK-DOC-004`  
**Version:** `1.0`  
**Status:** Approved Documentation Baseline  
**Target BigQuery Dataset:** `portfolio-2-enterprise-ai.sidra_packaging` (`location=US`)  
**Total Tables:** **`19`** (`18` operational/financial + `1` standalone `ground_truth_metrics`)

---

## 1. Logical Table Groups

| Group | Tables | Count |
|---|---|---:|
| **Master Data** | `suppliers`, `raw_materials`, `employees`, `customers`, `products` | 5 |
| **Procurement & Inventory** | `procurement_records`, `inventory`, `inventory_adjustments` | 3 |
| **Orders & Fulfilment** | `customer_orders`, `order_items`, `dispatch_records`, `customer_payments` | 4 |
| **Production & Quality** | `production_records`, `production_material_usage`, `quality_inspections` | 3 |
| **Financial & Environmental** | `expenses`, `capital_and_financing_events`, `environmental_readings` | 3 |
| **Standalone Reference** | `ground_truth_metrics` *(no PK/FK; exact 8-column parity)* | 1 |
| **Total** | | **19** |

---

## 2. Entity-Relationship Diagram

```mermaid
erDiagram
    suppliers ||--o{ procurement_records : "supplies"
    raw_materials ||--o{ procurement_records : "purchased in"
    raw_materials ||--o| inventory : "raw stock balance"
    products ||--o| inventory : "showcase sample only"
    inventory ||--o{ inventory_adjustments : "dated adjustments"

    customers ||--o{ customer_orders : "places"
    employees ||--o{ customer_orders : "handles"
    customer_orders ||--|{ order_items : "contains"
    products ||--o{ order_items : "ordered as"

    order_items ||--o{ production_records : "drives (MTO)"
    customer_orders ||--o{ production_records : "linked to"
    products ||--o{ production_records : "manufactures"
    production_records ||--o{ production_material_usage : "consumes"
    raw_materials ||--o{ production_material_usage : "used in"
    production_records ||--o{ quality_inspections : "inspected by"

    customer_orders ||--o{ dispatch_records : "dispatched in"
    order_items ||--o{ dispatch_records : "fulfils line"
    employees ||--o{ dispatch_records : "coordinates"

    customer_orders ||--o{ customer_payments : "paid by"
    dispatch_records ||--o{ customer_payments : "settled by (nullable for ADVANCE)"

    employees ||--o{ expenses : "incurred / approved"
    employees ||--o{ inventory_adjustments : "records"
```

*(Note: `environmental_readings`, `capital_and_financing_events`, and `ground_truth_metrics` are intentionally independent monthly/event/reference tables with zero FK coupling to operational line items.)*

---

## 3. Primary Keys (`18` `NOT ENFORCED` in BigQuery)

| Table | Primary Key |
|---|---|
| `suppliers` | `supplier_id` |
| `raw_materials` | `material_id` |
| `employees` | `employee_id` |
| `customers` | `customer_id` |
| `products` | `product_id` |
| `procurement_records` | `procurement_id` |
| `inventory` | `inventory_id` |
| `inventory_adjustments` | `adjustment_id` |
| `customer_orders` | `order_id` |
| `order_items` | `order_item_id` |
| `production_records` | `production_id` |
| `production_material_usage` | `usage_id` |
| `quality_inspections` | `inspection_id` |
| `dispatch_records` | `dispatch_id` |
| `customer_payments` | `payment_id` |
| `expenses` | `expense_id` |
| `environmental_readings` | `reading_id` |
| `capital_and_financing_events` | `event_id` |

*(No PK/FK on `ground_truth_metrics`, matching `nova_retail` and `sidra_bank`.)*

---

## 4. Foreign Keys (`23` `NOT ENFORCED` in BigQuery)

| # | Child Table | Foreign Key Column | Parent Table & Key | Nullable? | Cardinality |
|---:|---|---|---|---|---|
| 1 | `procurement_records` | `supplier_id` | `suppliers.supplier_id` | No | N:1 |
| 2 | `procurement_records` | `material_id` | `raw_materials.material_id` | No | N:1 |
| 3 | `inventory` | `material_id` | `raw_materials.material_id` | Yes | 1:1 (mutually exclusive) |
| 4 | `inventory` | `product_id` | `products.product_id` | Yes | 1:1 (mutually exclusive) |
| 5 | `inventory_adjustments` | `inventory_id` | `inventory.inventory_id` | No | N:1 |
| 6 | `inventory_adjustments` | `recorded_by_employee_id` | `employees.employee_id` | Yes | N:1 |
| 7 | `customer_orders` | `customer_id` | `customers.customer_id` | No | N:1 |
| 8 | `customer_orders` | `handled_by_employee_id` | `employees.employee_id` | No | N:1 |
| 9 | `order_items` | `order_id` | `customer_orders.order_id` | No | N:1 |
| 10 | `order_items` | `product_id` | `products.product_id` | No | N:1 |
| 11 | `production_records` | `product_id` | `products.product_id` | No | N:1 |
| 12 | `production_records` | `order_id` | `customer_orders.order_id` | Yes | N:1 (`NULL` = showcase) |
| 13 | `production_records` | `order_item_id` | `order_items.order_item_id` | Yes | N:1 (`NULL` = showcase) |
| 14 | `production_material_usage` | `production_id` | `production_records.production_id` | No | N:1 |
| 15 | `production_material_usage` | `material_id` | `raw_materials.material_id` | No | N:1 |
| 16 | `quality_inspections` | `production_id` | `production_records.production_id` | No | N:1 |
| 17 | `dispatch_records` | `order_id` | `customer_orders.order_id` | No | N:1 |
| 18 | `dispatch_records` | `order_item_id` | `order_items.order_item_id` | No | N:1 |
| 19 | `dispatch_records` | `handled_by_employee_id` | `employees.employee_id` | No | N:1 |
| 20 | `customer_payments` | `order_id` | `customer_orders.order_id` | No | N:1 |
| 21 | `customer_payments` | `dispatch_id` | `dispatch_records.dispatch_id` | Yes | N:1 (`NULL` = `ADVANCE`) |
| 22 | `expenses` | `incurred_by_employee_id` | `employees.employee_id` | Yes | N:1 |
| 23 | `expenses` | `approved_by_employee_id` | `employees.employee_id` | Yes | N:1 |

---

## 5. Key Structural & Integrity Constraints

- **BigQuery Deployment Rule:** Explicit schemas (`autodetect=False`), `null_markers=[""]`, `WRITE_EMPTY`, `max_bad_records=0`. All `18` PKs and `23` FKs (`41` total constraints) registered via `ALTER TABLE ... ADD PRIMARY KEY / FOREIGN KEY ... NOT ENFORCED`.
- **Cross-Column Rules (enforced by generator & validator):**
  - `inventory`: exactly one of `material_id` or `product_id` is non-null.
  - `dispatch_records.order_id` must match `order_items.order_id` for `dispatch_records.order_item_id`.
  - `customer_payments.order_id` must match `dispatch_records.order_id` whenever `dispatch_id IS NOT NULL`.
  - `production_records.actual_quantity == accepted_quantity + rejected_quantity + pending_rework_quantity`.
  - `environmental_readings.scrap_recycled_kg <= scrap_generated_kg`.
