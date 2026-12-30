# Sidra Bank — Enterprise Business Rule Book

**Version:** `1.0`  
**Status:** `GENERATED BASELINE — READY FOR INDEPENDENT VALIDATION`

## BR-BRCH-01 — Branch Opening & District Mapping
Five district-based branches open sequentially (`Fatehpur` `2022-01-01`, `Bahraich` `2022-07-01`, `Siddharthnagar` `2023-01-01`, `Chitrakoot` `2023-07-01`, `Balrampur` `2024-01-01`). No employee, customer, account, loan, transaction, or expense may precede its branch's opening date.

## BR-CUST-01 — Customer Must Hold At Least One Account
Every actual record in `customers` must hold at least one savings account or one loan. A customer may hold savings only, loan only, or both. Rejected loan applicants without another account remain in `loan_applications` (`customer_id` blank, `applicant_ref` populated) and must **not** appear in `customers`. No real Aadhaar numbers are stored.

## BR-SAV-01 — Basic Savings Account Terms
- Single basic product (`BASIC_SAVINGS`), zero minimum balance (`min_balance_required = 0.00`).
- Uniform **`4.00% p.a.`** interest rate credited **quarterly** as `txn_type = 'SAVINGS_INTEREST_CREDIT'`.
- Zero minimum-balance penalties, zero routine maintenance charges, zero overdraft (`balance_after >= 0`).
- Savings interest credits represent **bank interest expense**, distinct from ordinary deposits.

## BR-LOAN-01 — Personal Loan Ceiling & Tenure
- Maximum amount: **`₹1,00,000`** (generated range `₹10,000–₹1,00,000`).
- Fixed tenure: **`24` months**; uniform **`14.00% p.a.`** reducing-balance monthly EMI.

## BR-LOAN-02 — Small Business Loan Limits & Tenure
- Range: **`₹3,00,000–₹10,00,000`**.
- Tenure: **`36` months** (`₹3L–₹5L`) or **`60` months** (`>₹5L–₹10L`).
- Uniform **`12.00% p.a.`** reducing-balance monthly EMI.

## BR-CRED-01 — Dual Credit Assessment & Repayment Capacity
- **Established (`CIBIL`):** `>= 650` standard review (`ELIGIBLE`); `600–649` manual review (`MANUAL_REVIEW_APPROVED`); `< 600` normally declined (`DECLINED`).
- **First-Time (`ALTERNATIVE`, 0–100):** Financial/savings behaviour (`50 pts`) + practical money/business questionnaire (`50 pts`). **`>= 60/100`** eligible for review. **Zero formal education points.**
- **Mandatory in both routes:** `EMI / monthly_net_income <= 45%` (`0.45`) for approved standard loans.

## BR-FIN-01 — Cash-Basis Interest Income & Capital Separation
- Loan interest income = `SUM(loan_repayments.interest_component_paid)` where `payment_date IS NOT NULL AND payment_date <= '2026-06-30'`.
- Loan principal repayments (`principal_component_paid`) and `funding_sources` (`PROMOTER_EQUITY`, `MEMBER_EQUITY`, `TERM_DEBT`) are **never** operating income.
- Unpaid interest is tracked separately in `loan_repayments.unpaid_interest`.
- Partial repayments follow standard waterfall: **interest first, then principal**.

## BR-NPA-01 — 90-Day Overdue NPA Classification
Aligned to RBI IRAC norms (synthetic scenario):
- `STANDARD`: `0` DPD
- `SMA_0`: `1–30` DPD
- `SMA_1`: `31–60` DPD
- `SMA_2`: `61–90` DPD
- `NPA`: **`> 90` DPD** (full clearance of arrears required to upgrade)
- `CLOSED`: `outstanding_principal_cutoff <= 0.01`
- Internal management targets: preferred Gross NPA **`<= 5.0%`**, warning ceiling **`10.0%`**.

## BR-EXP-01 — Expense & Approval Separation
Branch expenses require `expense_date >= branch.opening_date`. Employee-linked expenses require `expense_date >= employee.joining_date`, with `approved_by_employee_id != incurred_by_employee_id`. Central bank expenses (`IT_COMPLIANCE`) may omit `branch_id` and `incurred_by_employee_id`.

## BR-OUT-01 — Non-Causal Loan Outcomes
`loan_outcomes` supports multiple observations (`1:N`) per loan. Business outcome columns (`business_status`, `added_workers`, `sales_change_band`) apply only to `SMALL_BUSINESS` loans; `satisfaction_score` (`1–5`) and `feedback_theme` apply to both loan types. Records do **not** establish causality.
