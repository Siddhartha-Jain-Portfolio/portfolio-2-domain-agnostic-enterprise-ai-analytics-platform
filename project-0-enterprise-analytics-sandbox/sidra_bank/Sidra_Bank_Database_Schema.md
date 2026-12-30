# Sidra Bank — Database Schema

**Version:** `1.0`  
**Status:** `GENERATED BASELINE — MATCHES EXPORTED CSV FILES`  
**Tables:** `12` relational CSV tables (`91,254` total rows; local synthetic package, BigQuery not yet deployed)

## 1. Table Inventory & Primary Keys
| # | Table / CSV File | Primary Key | Actual Rows | Grain |
|---:|---|---|---:|---|
| 1 | `sidra_bank_branches.csv` (`branches`) | `branch_id` | `5` | One row per district branch |
| 2 | `sidra_bank_employees.csv` (`employees`) | `employee_id` | `30` | One row per employee |
| 3 | `sidra_bank_customers.csv` (`customers`) | `customer_id` | `2,800` | One row per actual customer (`>=1` account) |
| 4 | `sidra_bank_savings_accounts.csv` (`savings_accounts`) | `account_id` | `2,550` | One row per basic savings account |
| 5 | `sidra_bank_account_transactions.csv` (`account_transactions`) | `txn_id` | `63,407` | One row per deposit, withdrawal, or quarterly interest credit |
| 6 | `sidra_bank_loan_applications.csv` (`loan_applications`) | `application_id` | `2,200` | One row per loan application (includes rejected non-customers) |
| 7 | `sidra_bank_credit_assessments.csv` (`credit_assessments`) | `assessment_id` | `2,200` | One row per application (`1:1`) |
| 8 | `sidra_bank_loans.csv` (`loans`) | `loan_id` | `1,450` | One row per approved & disbursed loan (cutoff `2026-06-30`) |
| 9 | `sidra_bank_loan_repayments.csv` (`loan_repayments`) | `repayment_id` | `14,773` | One row per due monthly installment through `2026-06-30` |
| 10 | `sidra_bank_expenses.csv` (`expenses`) | `expense_id` | `1,186` | One row per central, branch, or employee-linked expense |
| 11 | `sidra_bank_funding_sources.csv` (`funding_sources`) | `funding_id` | `3` | One row per equity or debt funding tranche |
| 12 | `sidra_bank_loan_outcomes.csv` (`loan_outcomes`) | `outcome_id` | `650` | One periodic observation per loan (`1:N`) |

## 2. Exact Columns by Table
1. **`branches`**: `branch_id`, `branch_name`, `district`, `state`, `opening_date`, `status`
2. **`employees`**: `employee_id`, `full_name`, `branch_id`, `role`, `joining_date`, `departure_date`, `employment_status`, `monthly_salary`
3. **`customers`**: `customer_id`, `full_name`, `district`, `branch_id`, `occupation`, `monthly_net_income`, `credit_history_type`, `registration_date`, `phone_synthetic`
4. **`savings_accounts`**: `account_id`, `customer_id`, `branch_id`, `product_type`, `opened_date`, `opening_balance`, `current_balance_cutoff`, `interest_rate_pct`, `min_balance_required`, `account_status`
5. **`account_transactions`**: `txn_id`, `account_id`, `transaction_date`, `txn_type`, `amount`, `balance_after`
6. **`loan_applications`**: `application_id`, `customer_id` *(nullable for rejected non-customers)*, `applicant_ref`, `branch_id`, `district`, `loan_type`, `requested_amount`, `tenure_months`, `application_date`, `decision_date`, `application_status`
7. **`credit_assessments`**: `assessment_id`, `application_id`, `customer_id` *(nullable)*, `branch_id`, `assessed_by_employee_id`, `assessment_date`, `assessment_route`, `cibil_score` *(nullable)*, `alt_behaviour_score` *(nullable)*, `alt_questionnaire_score` *(nullable)*, `alt_total_score` *(nullable)*, `emi_to_income_ratio`, `assessment_outcome`
8. **`loans`**: `loan_id`, `application_id`, `customer_id`, `branch_id`, `loan_type`, `principal_amount`, `interest_rate_pct`, `tenure_months`, `monthly_emi`, `disbursement_date`, `total_principal_paid_cutoff`, `total_interest_paid_cutoff`, `outstanding_principal_cutoff`, `dpd_cutoff`, `asset_classification`, `npa_flag`, `loan_status`
9. **`loan_repayments`**: `repayment_id`, `loan_id`, `installment_no`, `due_date`, `payment_date` *(nullable if MISSED)*, `scheduled_amount`, `amount_paid`, `principal_component_paid`, `interest_component_paid`, `unpaid_interest`, `payment_status`, `outstanding_principal_after`
10. **`expenses`**: `expense_id`, `expense_date`, `branch_id` *(nullable for central)*, `category`, `amount`, `incurred_by_employee_id` *(nullable)*, `approved_by_employee_id`, `description`
11. **`funding_sources`**: `funding_id`, `source_type`, `source_name`, `amount`, `received_date`, `interest_rate_pct`, `repayable_flag`
12. **`loan_outcomes`**: `outcome_id`, `loan_id`, `loan_type`, `observation_date`, `business_status` *(nullable for PERSONAL)*, `added_workers` *(nullable)*, `sales_change_band` *(nullable)*, `satisfaction_score`, `feedback_theme`

## 3. Foreign-Key Relationships (Logical — CSV Export)
- `employees.branch_id -> branches.branch_id`
- `customers.branch_id -> branches.branch_id`
- `savings_accounts.customer_id -> customers.customer_id`; `savings_accounts.branch_id -> branches.branch_id`
- `account_transactions.account_id -> savings_accounts.account_id`
- `loan_applications.customer_id -> customers.customer_id` *(nullable)*; `loan_applications.branch_id -> branches.branch_id`
- `credit_assessments.application_id -> loan_applications.application_id`; `assessed_by_employee_id -> employees.employee_id`
- `loans.application_id -> loan_applications.application_id`; `customer_id -> customers.customer_id`; `branch_id -> branches.branch_id`
- `loan_repayments.loan_id -> loans.loan_id`
- `expenses.branch_id -> branches.branch_id` *(nullable)*; `incurred_by_employee_id -> employees.employee_id` *(nullable)*; `approved_by_employee_id -> employees.employee_id`
- `loan_outcomes.loan_id -> loans.loan_id`
