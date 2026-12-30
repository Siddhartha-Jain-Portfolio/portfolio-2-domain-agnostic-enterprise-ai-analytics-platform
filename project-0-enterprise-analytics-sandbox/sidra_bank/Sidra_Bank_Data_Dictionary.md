# Sidra Bank — Data Dictionary

**Version:** `1.0`  
**Status:** `GENERATED BASELINE — MATCHES EXPORTED CSV FILES`

## Key Columns & Controlled Values
- **`branches.district` / `branch_name`:** `Fatehpur`, `Bahraich`, `Siddharthnagar`, `Chitrakoot`, `Balrampur` (`STRING`, `NOT NULL`).
- **`employees.role`:** `BRANCH_MANAGER`, `CUSTOMER_SERVICE_OFFICER`, `LOAN_OFFICER`, `CASHIER` (`STRING`).
- **`employees.monthly_salary`:** `NUMERIC` (`INR` per month).
- **`customers.credit_history_type`:** `ESTABLISHED`, `FIRST_TIME`.
- **`customers.phone_synthetic`:** Synthetic 10-digit string starting with `9` (no real identity or Aadhaar numbers).
- **`savings_accounts.min_balance_required`:** Always `0.00` (`INR`). `interest_rate_pct`: always `4.00`.
- **`account_transactions.txn_type`:** `DEPOSIT`, `WITHDRAWAL`, `SAVINGS_INTEREST_CREDIT` (interest expense for bank).
- **`loan_applications.customer_id`:** Nullable STRING — blank strictly for rejected non-customer applicants (identified by `applicant_ref`).
- **`loan_applications.loan_type`:** `PERSONAL` (`<= ₹1,00,000`, `24` mo, `14.00%`), `SMALL_BUSINESS` (`₹3,00,000–₹10,00,000`, `36`/`60` mo, `12.00%`).
- **`credit_assessments.assessment_route`:** `CIBIL` (`cibil_score` populated, `alt_*` blank) or `ALTERNATIVE` (`alt_behaviour_score` 0–50 + `alt_questionnaire_score` 0–50 = `alt_total_score` 0–100; `cibil_score` blank).
- **`credit_assessments.assessment_outcome`:** `ELIGIBLE`, `MANUAL_REVIEW_APPROVED`, `DECLINED`.
- **`credit_assessments.emi_to_income_ratio`:** Decimal ratio (`<= 0.45` standard review rule).
- **`loans.asset_classification`:** `STANDARD`, `SMA_0` (1–30 d), `SMA_1` (31–60 d), `SMA_2` (61–90 d), `NPA` (>90 d), `CLOSED`.
- **`loans.npa_flag`:** `TRUE` / `FALSE`.
- **`loan_repayments.payment_status`:** `PAID`, `PARTIAL`, `MISSED`.
- **`loan_repayments.principal_component_paid`:** Principal repaid — **never** interest income.
- **`loan_repayments.interest_component_paid`:** Cash-basis loan interest income when `payment_date` is non-null.
- **`loan_repayments.unpaid_interest`:** Overdue uncollected interest (excluded from cash-basis income).
- **`expenses.category`:** `SALARY`, `BRANCH_RENT`, `UTILITIES`, `STATIONERY_ADMIN`, `LOAN_OFFICER_TRAVEL`, `FIELD_VERIFICATION`, `IT_COMPLIANCE`.
- **`funding_sources.source_type`:** `PROMOTER_EQUITY`, `MEMBER_EQUITY`, `TERM_DEBT` (**never** operating revenue).
- **`loan_outcomes.business_status`:** `OPERATING`, `EXPANDED`, `CLOSED` (populated for `SMALL_BUSINESS` only).
- **`loan_outcomes.sales_change_band`:** `INCREASED`, `STABLE`, `DECLINED` (`SMALL_BUSINESS` only).
- **`loan_outcomes.satisfaction_score`:** Integer `1–5` (both `PERSONAL` and `SMALL_BUSINESS`).
- **`loan_outcomes.feedback_theme`:** `FAIR_PROCESS`, `TIMELY_DISBURSEMENT`, `HELPFUL_STAFF`, `CLEAR_TERMS`, `REPAYMENT_PRESSURE`, `SLOW_APPROVAL`.
