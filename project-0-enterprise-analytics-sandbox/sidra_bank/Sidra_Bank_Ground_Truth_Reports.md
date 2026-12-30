# Sidra Bank — Ground Truth & Generation Report

**Version:** `1.0`  
**Status:** `GENERATED BASELINE — READY FOR INDEPENDENT VALIDATION`  
**Random Seed:** `20220101` | **Observation Period:** `2022-01-01` to `2026-06-30`

## 1. Actual Generated Row Counts (`91,254` Total Rows)
| Table | Target Range | Actual Rows | Note |
|---|---:|---:|---|
| `branches` | `5` | **`5`** | Exact match |
| `employees` | `25–35` | **`30`** | Within range (6 per branch) |
| `customers` | `2,500–3,200` | **`2,800`** | Within range |
| `savings_accounts` | `2,300–3,000` | **`2,550`** | Within range (`250` loan-only customers) |
| `account_transactions` | `55,000–75,000` | **`63,407`** | Within range |
| `loan_applications` | `2,000–2,500` | **`2,200`** | Within range (includes `260` rejected non-customers) |
| `credit_assessments` | `2,000–2,500` | **`2,200`** | Exact `1:1` with applications |
| `loans` | `1,300–1,600` | **`1,450`** | Within range |
| `loan_repayments` | `25,000–35,000` | **`14,773`** | Lower than target — includes only due installments `<= 2026-06-30` (active loans extend beyond cutoff) |
| `expenses` | `2,500–3,500` | **`1,186`** | Lower than target — monthly payroll aggregated per branch (not 1 row per employee) |
| `funding_sources` | `3–5` | **`3`** | Exact match (`₹4.0 Cr` equity + `₹2.0 Cr` term debt) |
| `loan_outcomes` | `500–800` | **`650`** | Within range |

## 2. Actual Financial Outcomes (INR, Cash Basis through `2026-06-30`)
| Metric | Value (`₹`) | Notes |
|---|---:|---|
| Total Equity Capital (`PROMOTER` + `MEMBER`) | `40,000,000.00` | `₹4.00 Cr` (not operating revenue) |
| Total Term Debt (`TERM_DEBT`, `8.00% p.a.`) | `20,000,000.00` | `₹2.00 Cr` (drawn `2023-07-01`, not operating revenue) |
| Ending Savings Deposits | `177,773,010.79` | `₹17.78 Cr` |
| Total Disbursed Loan Principal | `351,856,000.00` | `₹35.19 Cr` |
| Collected Loan Principal | `70,912,643.08` | **Not** interest income |
| **Collected Loan Interest Income (`KPI-FIN-01`)** | **`30,811,626.98`** | Cash basis |
| Unpaid Loan Interest at Cutoff (`KPI-RSK-03`) | `862,953.25` | Excluded from cash-basis income |
| Savings Interest Expense | `9,552,139.86` | Quarterly `4.00% p.a.` credits |
| Term Debt Interest Expense (est.) | `4,800,000.00` | `8% × ₹2 Cr × 3.0 years` |
| **Net Interest Income (`KPI-FIN-03`)** | **`16,459,487.12`** | Positive core spread (`₹1.65 Cr`) |
| Total Operating Expenses | `53,746,613.44` | `₹5.37 Cr` |
| **Operating Profit Before Provisions (`KPI-FIN-04`)** | **`-37,287,126.32`** | Young 5-branch bank scaling past fixed OpEx |
| Gross Outstanding Principal at Cutoff | `280,943,356.92` | `₹28.09 Cr` |
| NPA Outstanding Principal (`>90` DPD) | `6,862,229.94` | `₹0.69 Cr` |
| **Gross NPA Ratio (`KPI-RSK-01`)** | **`2.44%`** | Within `<= 5.0%` preferred internal target |
| Illustrative Loan-Loss Provisions (`0.40%`/`15%`) | `2,125,659.00` | Synthetic management assumption |
| **Net Profit After Illustrative Provisions (`KPI-FIN-05`)** | **`-39,412,785.32`** | Reflects realistic early-stage bank trajectory |

## 3. Basic Generation-Check Results
- `customers_without_any_account`: **`0`**
- `rejected_non_customers_leaked`: **`0`**
- `personal_loans_over_100k`: **`0`**
- `business_loans_out_of_range`: **`0`**
- `negative_savings_balances`: **`0`**

*Note: These are generation checks only — independent cross-referenced validation is the next separate stage.*
