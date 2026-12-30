# Nova Retail Ltd. --- Enterprise Business Rule Book

**Version:** 1.0 (Newly established baseline; unversioned on disk, previously cited informally as `10` in Metadata Catalog)  
**Status:** FINAL — APPROVED FOR PORTFOLIO USE (Version 1.0 Baseline established for Project 6 portfolio; unversioned on disk, previously cited informally as `10` in Metadata Catalog)  

## Purpose

The Enterprise Business Rule Book defines the rules and constraints that
govern Nova Retail's day-to-day business operations. The rules apply
across Nova Retail's retail operations unless a rule explicitly states
otherwise. Under owner-approved enterprise reporting conventions (`Company Profile v1.0`), monetary thresholds and amounts are expressed in Indian Rupee (`INR` / `₹`), business dates follow India Standard Time (`IST`, `Asia/Kolkata`), and the fiscal calendar is the Calendar Year (January–December).

## 1. Commercial & Pricing Rules

## BR-COMM-01 --- Promotional Discount Ceiling

### Rule

A standard promotional discount cannot exceed **30%** of the gross value
of the affected product line.

The absolute maximum discount is **50%**.

### Calculation

``` text
Discount % =
Discount Amount / Gross Line Value
```

where:

``` text
Gross Line Value =
Quantity × Unit Selling Price
```

### Limits

``` text
Standard Discount ≤ 30%
Absolute Maximum Discount ≤ 50%
```

A discount above 30% is treated as an exceptional transaction and should
be reviewed.

A discount above 50% is not permitted.

------------------------------------------------------------------------

## BR-COMM-02 --- Cost Basis & Positive Margin Safeguard

### Rule

Under normal selling conditions, the effective selling price after
discount should not be below the product's unit cost.

### Calculation

``` text
Effective Net Unit Selling Price =
((Quantity × Unit Selling Price) - Discount Amount) / Quantity
```

### Constraint

``` text
Effective Net Unit Selling Price ≥ Unit Cost
```

Any exceptional pricing arrangement must be handled through an approved
business process rather than being assumed automatically.

------------------------------------------------------------------------

## BR-COMM-03 --- Taxation Application Standard

### Rule

Applicable sales tax is calculated after the applicable promotional
discount has been considered.

### Calculation

``` text
Taxable Sales Value =
Gross Sales Value - Applicable Discount
```

``` text
Expected Tax =
Taxable Sales Value × Applicable Tax Rate
```

### Standard Category Rates

  Product Category     Standard Tax Rate
  ------------------ -------------------
  Electronics                        18%
  Apparel                            12%
  Home Goods                         12%

The applicable rate should be determined consistently for the product
category.

------------------------------------------------------------------------

## 2. Sales, Order & Payment Rules

## BR-SALES-01 --- Payment Approval Before Fulfillment

### Rule

A customer order must have an approved payment before it can proceed to
fulfillment.

### Operational Logic

``` text
Payment Approved
→ Order may proceed to fulfillment
```

``` text
Payment Not Approved
→ Order cannot proceed to fulfillment
```

A declined payment may be retried according to the sales process.

------------------------------------------------------------------------

## BR-SALES-02 --- Purchased Products Must Belong to the Customer Order

### Rule

Every product included in a customer purchase must be associated with
the corresponding customer order.

The products, quantities, selling prices, and applicable discounts used
for the purchase must be recorded as part of the transaction.

------------------------------------------------------------------------

## BR-SALES-03 --- Order-Line Quantity Boundary

### Rule

A standard retail transaction line must contain at least one unit and
should not exceed **50 units**.

### Constraint

``` text
1 ≤ Quantity ≤ 50
```

Transactions above the standard limit should be treated as exceptional
and reviewed according to the applicable business process.

------------------------------------------------------------------------

## BR-SALES-04 --- Line Net Value Calculation

### Rule

The net value of a product line is calculated after the applicable
discount.

### Calculation

``` text
Line Net Value =
(Quantity × Unit Selling Price) - Discount Amount
```

The resulting value must not be negative.

### Constraint

``` text
Line Net Value ≥ 0
```

## BR-SALES-05 --- Order-Level Financial Reconciliation

### Rule

Order-level financial values must represent the same customer
transaction as the associated order lines.

The order-line representation remains the detailed product-level source:

``` text
line_net_total =
(quantity × unit_price) - discount_amount
```

Order-level financial values should reconcile with the applicable
order-line values and the enterprise discount and tax rules.

This rule ensures that the order header and its order lines do not
represent conflicting financial values for the same transaction.

## BR-SALES-06 --- Final Order-Level Financial Calculation

### Rule

Order-level financial values represent the final economically recognized
value of the customer order.

The calculation uses the associated order-item values, applicable
discounts, applicable tax, and approved returned order-item lines.

An order line that has an approved return is removed from the final
order-level financial calculation.

A declined payment does not represent a completed customer payment and
therefore contributes no final order-level financial value.

### Operational Logic

``` text
Approved Payment
→ Order may carry final financial value

Approved Return
→ Returned order-item line is removed from final order economics
→ Order-level financial values are recalculated

Declined Payment
→ No completed customer payment
→ Gross Amount = 0
→ Tax Amount = 0
→ Net Amount = 0
```

### Calculation

``` text
Gross Order Value =
SUM(Quantity × Unit Selling Price)

Net Sales Value =
SUM(Order Item Line Net Value)

Order Discount =
SUM(Discount Amount)

Order Tax =
SUM(Applicable Tax across economically recognized order lines)

Final Customer Amount =
Net Sales Value + Order Tax

orders.tax_amount =
SUM(Applicable Tax across economically recognized order lines)

orders.gross_amount
=
SUM(order_items.quantity × order_items.unit_price)

orders.net_amount =
SUM(line_net_total across economically recognized order lines)
+
orders.tax_amount

order_items.line_net_total =
(order_items.quantity × order_items.unit_price)
- order_items.discount_amount
```

------------------------------------------------------------------------

## 3. Supply Chain, Procurement & Inventory Rules

## BR-SUPP-01 --- Inbound Quality & Quantity Inspection Gate

### Rule

Products received from a vendor must undergo quality and quantity
inspection before they are treated as available sellable stock.

### Inspection Outcomes

``` text
PASS
FAIL
PENDING
```

### Operational Logic

``` text
Inspection Passed
→ Approve Receipt
→ Update Inventory
→ Product Available for Sale
```

``` text
Inspection Failed
→ Record Quality Issue
→ Reject / Hold Delivery
```

``` text
Inspection Pending
→ Do Not Treat Received Stock as Sellable
```

------------------------------------------------------------------------

## BR-SUPP-02 --- Inventory Replenishment Threshold

### Rule

Replenishment should be reviewed when available stock reaches or falls
below the defined reorder threshold.

### Constraint

``` text
Available Stock ≤ Reorder Point
→ Replenishment Condition
```

``` text
Available Stock > Reorder Point
→ Normal Stock Condition
```

The reorder threshold is the authoritative operational trigger for
replenishment.

------------------------------------------------------------------------

## BR-SUPP-03 --- Vendor Lead-Time Compliance

### Rule

A purchase delivery is considered on time when it arrives on or before
the expected delivery date.

### Classification

  Condition                                        Interpretation
  ------------------------------------------------ ----------------
  Actual Delivery ≤ Expected Delivery              On time
  Actual Delivery \> Expected Delivery             Late
  Actual Delivery \> Expected Delivery + 10 days   Severe delay

A delay of more than 10 calendar days beyond the expected date should be
treated as a significant vendor-performance issue.

------------------------------------------------------------------------

## BR-SUPP-04 --- Expected Delivery Based on Vendor Lead Time

### Rule

The expected delivery date is determined using the vendor's agreed lead
time.

### Calculation

``` text
Expected Delivery Date =
Purchase Order Date + Vendor Lead Time
```

------------------------------------------------------------------------

## BR-SUPP-05 --- Positive Purchase Quantity

### Rule

Every purchase order must request a positive quantity of products.

### Constraint

``` text
Order Quantity > 0
```

------------------------------------------------------------------------

## BR-SUPP-06 --- Valid Delivery Timing

### Rule

A product cannot be recorded as delivered before the corresponding
purchase order was issued.

### Constraint

``` text
Actual Delivery Date ≥ Purchase Order Date
```

If no actual delivery has occurred, the actual delivery date remains
unavailable rather than being replaced with an assumed date.

------------------------------------------------------------------------

## BR-INV-01 --- Non-Negative Available Stock

### Rule

Available sellable stock cannot be negative.

### Constraint

``` text
Available Stock ≥ 0
```

------------------------------------------------------------------------

## BR-INV-02 --- Non-Negative Reserved Stock

### Rule

Reserved stock cannot be negative.

### Constraint

``` text
Reserved Stock ≥ 0
```

------------------------------------------------------------------------

## BR-INV-03 --- Positive Reorder Point

### Rule

Every managed inventory position must have a positive reorder threshold.

### Constraint

``` text
Reorder Point > 0
```

------------------------------------------------------------------------

## BR-INV-04 --- Sales and Inventory Consistency

### Rule

When a completed sale reduces available product stock, the resulting
inventory position must remain valid.

### Operational Logic

``` text
Completed Sale
→ Reduce Available Stock
→ Available Stock must remain ≥ 0
```

If sufficient available stock does not exist, the transaction should not
be treated as a normal completed stock deduction.

------------------------------------------------------------------------

## BR-INV-05 --- Approved Receipt and Sellable Stock Availability

### Rule

Products received through procurement become available for sale only
after the required quality and quantity inspection has passed and the
required two-day availability buffer has been completed.

### Operational Logic

``` text
Actual Delivery
→ Quality & Quantity Inspection
→ QC PASS
→ 2-Day Buffer
→ Product Available for Sale

QC FAIL
→ Product must not become normal sellable stock

QC PENDING
→ Product must not become normal sellable stock

Sellable Date =
Actual Delivery Date + 2 calendar days
```

------------------------------------------------------------------------

## 4. Customer Return & Refund Rules

## BR-CUST-01 --- Return Eligibility Window

### Rule

Customers should normally request a return within **14 calendar days**
of the original purchase.

The same return window applies across Nova Retail's retail operations.

### Constraint

``` text
Return Date ≤ Purchase Date + 14 days
```

For this rule:

``` text
Purchase Date = DATE(orders.order_timestamp)
```

The purchase date is obtained from the original order associated with
the return.

### Operational Logic

``` text
Within 14 days
→ Return may be reviewed
```

``` text
After 14 days
→ Return is normally rejected
```

The 14-day period is measured from the original customer purchase
because the current business process does not define a separate delivery
date as the return reference point.

------------------------------------------------------------------------

## BR-CUST-02 --- Proof of Purchase

### Rule

A return must be connected to a valid original customer purchase.

### Operational Logic

``` text
Valid Original Purchase
→ Return can be processed
```

``` text
No Valid Original Purchase
→ Return cannot be processed
```

The return must also reference the specific purchased order line through
`returns.order_item_id → order_items.order_item_id`.

------------------------------------------------------------------------

## BR-CUST-03 --- Return Condition Assessment

### Rule

Returned merchandise must be assessed before a decision is made about
refund and inventory treatment.

### Return Conditions

-   `RESTOCKABLE`
-   `DAMAGED`
-   `DISCARD`

### Operational Logic

``` text
RESTOCKABLE
→ May return to sellable inventory after approval
```

``` text
DAMAGED
→ Must not return to normal sellable inventory
```

``` text
DISCARD
→ Must not return to inventory
```

------------------------------------------------------------------------

## BR-CUST-04 --- Return Approval

### Rule

A return must be approved before a refund is issued.

### Operational Logic

``` text
Return Approved
→ Refund may be issued
```

``` text
Return Rejected
→ Refund must not be issued
```

------------------------------------------------------------------------

## BR-CUST-05 --- Refund Calculation

### Rule

A refund is issued only after a return has been approved.

For an approved return, the refund represents the full amount originally
charged for the returned order item, including the applicable tax.

### Calculation

``` text
Original Line Net Value =
(Quantity × Unit Selling Price) - Discount Amount

Applicable Line Tax =
Original Line Net Value × Applicable Tax Rate

Refund Amount =
Original Line Net Value + Applicable Line Tax
```

### Operational Logic

``` text
APPROVED
→ Refund Amount = Original Line Net Value + Applicable Line Tax

REJECTED
→ Refund Amount = 0

PENDING
→ Refund Amount = 0
```

## BR-CUST-06 --- Behavior-Based Customer Loyalty

### Rule

Customer loyalty is behavior-driven and may be updated using qualifying
completed customer purchase activity.

A qualifying customer order must satisfy:

``` text
Order Status = FULFILLED
AND
Payment Status IN (APPROVED, REFUNDED)
AND
Net Amount > 0
```

### Operational Logic

``` text
0–7 qualifying orders
→ BRONZE

8–14 qualifying orders
→ SILVER

15–21 qualifying orders
→ GOLD

22+ qualifying orders
→ PLATINUM
```

------------------------------------------------------------------------

## 5. Data Quality Boundaries & Operational Guardrails

The following boundaries provide formal validation checks for business
data. They do not replace the underlying business rules.

  -----------------------------------------------------------------------
  Error Code              Validation Boundary     Validation Action
  ----------------------- ----------------------- -----------------------
  `ERR-PRC-01`            Unit selling price is   Reject / review
                          missing or below 1.00   

  `ERR-DIS-01`            Discount exceeds 30%    Review

  `ERR-DIS-02`            Discount exceeds 50%    Reject

  `ERR-QTY-01`            Quantity is below 1 or  Reject / review
                          above 50                

  `ERR-RET-01`            Return is requested     Reject
                          after 14 days           

  `ERR-RET-02`            Refund exceeds original Reject
                          line net value plus     
                          applicable tax          

  `ERR-INV-01`            Available stock is      Reject
                          below 0                 

  `ERR-INV-02`            Reserved stock is below Reject
                          0                       

  `ERR-SCM-01`            Actual delivery date is Reject
                          before purchase order   
                          date                    

  `ERR-INV-03`            Reorder point is 0 or   Reject
                          below                   

  `ERR-VND-01`            Vendor reliability      Reject
                          score is outside 0--1   
  -----------------------------------------------------------------------

### Contextual Data Completeness Review

A period with no recorded sales activity should be reviewed when the
business context indicates that sales activity should have occurred.

A missing period should not automatically be treated as an error because
it may represent:

-   Missing data
-   Delayed data capture
-   A genuine operational closure
-   A period with no transactions

### Contextual Anomaly Review

An unusually large sales value or transaction volume should be reviewed
using business context before it is classified as an error.

Relevant context may include:

-   Store operating history
-   Historical sales pattern
-   Transaction volume
-   Product activity
-   Promotional activity
-   Known business events

``` text
Unusual Activity
→ Contextual Review
→ Genuine Business Event OR Possible Data Anomaly
```

A genuine business event should not be rejected merely because it is
unusual.

------------------------------------------------------------------------
