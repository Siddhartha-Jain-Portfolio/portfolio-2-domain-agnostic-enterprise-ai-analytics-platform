# Sidra Bank — Enterprise KPI Framework

**Version:** `1.0`  
**Status:** `GENERATED BASELINE — READY FOR INDEPENDENT VALIDATION`

## 1. Core Financial & Sustainability KPIs
| KPI ID | KPI Name | Formula | Basis / Notes |
|---|---|---|---|
| `KPI-FIN-01` | Collected Loan Interest Income | `SUM(loan_repayments.interest_component_paid)` where `payment_date IS NOT NULL` | Cash basis through `2026-06-30`; excludes principal |
| `KPI-FIN-02` | Total Interest Expense | `SUM(account_transactions.amount WHERE txn_type='SAVINGS_INTEREST_CREDIT') + debt_interest_expense` | Debt interest: `8.00% p.a.` on `₹2.0 Cr` from `2023-07-01` (`₹48,00,000`) |
| `KPI-FIN-03` | Net Interest Income (NII) | `KPI-FIN-01 - KPI-FIN-02` | Core banking spread |
| `KPI-FIN-04` | Operating Profit Before Provisions | `NII - SUM(expenses.amount)` | Exact cash-basis pre-provision result |
| `KPI-FIN-05` | Net Profit After Illustrative Provisions | `KPI-FIN-04 - Illustrative Provisions` | Management assumption only (not statutory) |

## 2. Portfolio Quality & Risk KPIs
| KPI ID | KPI Name | Formula | Target / Notes |
|---|---|---|---|
| `KPI-RSK-01` | Gross NPA Ratio (%) | `(SUM(outstanding_principal_cutoff WHERE npa_flag='TRUE') / SUM(outstanding_principal_cutoff)) × 100` | Internal: `<=5%` preferred, `10%` warning |
| `KPI-RSK-02` | Borrower Default Rate (%) | `(COUNT(DISTINCT customer_id WHERE npa_flag='TRUE') / COUNT(DISTINCT customer_id in loans)) × 100` | Distinct from principal-weighted NPA ratio |
| `KPI-RSK-03` | Unpaid Loan Interest | `SUM(loan_repayments.unpaid_interest)` | Tracked separately; never in income |

## 3. Loan-Loss Provisioning (Illustrative Management Assumption)
- **Standard / SMA loans (`<=90` DPD):** `0.40%` of `outstanding_principal_cutoff`.
- **NPA loans (`>90` DPD):** `15.00%` of `outstanding_principal_cutoff`.
- Reported **alongside** `KPI-FIN-04` (pre-provision operating profit); clearly labelled as synthetic assumptions, **not** statutory RBI provisioning rates.

## 4. Growth & Outcomes KPIs
- **Total Actual Customers:** `COUNT(DISTINCT customers.customer_id)`
- **Savings Deposit Base:** `SUM(savings_accounts.current_balance_cutoff)`
- **Small Business Expansion Rate:** Share of `SMALL_BUSINESS` outcomes with `business_status = 'EXPANDED'` (non-causal)
- **Average Customer Satisfaction:** `AVG(loan_outcomes.satisfaction_score)` (`1–5`)
