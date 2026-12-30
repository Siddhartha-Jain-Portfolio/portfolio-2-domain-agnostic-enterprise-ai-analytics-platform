# Sidra Bank — Company Profile

**Version:** `1.0`  
**Status:** `GENERATED BASELINE — READY FOR INDEPENDENT VALIDATION`  

## 1. Company Identity
Sidra Bank is a **fictional regional, cooperative-style banking institution** operating in **Uttar Pradesh, India**. It serves individuals, households, shopkeepers, local traders, and micro-entrepreneurs across **five Tier 3/4 districts**, focusing on inclusive access to basic savings and modest credit.

| Attribute | Specification |
|---|---|
| Enterprise Name | Sidra Bank |
| Business Type | Fictional regional cooperative-style bank (synthetic portfolio scenario) |
| State | Uttar Pradesh, India |
| Branches | 5 district-based branches (no expansion after Branch 5) |
| Core Products | 1 basic savings account; Personal loans (<= ₹1,00,000); Small business loans (₹3,00,000–₹10,00,000) |
| Reporting Currency | Indian Rupee (`INR` / `₹`) |
| Business Timezone | India Standard Time (`IST`, `Asia/Kolkata`) |
| Observation Period | `1 January 2022` to `30 June 2026` (4.5 years) |

## 2. Branch Network & Opening Schedule
District names are used directly as branch names and customer locations.

| Branch ID | Branch / District | State | Opening Date |
|---|---|---|---|
| `BR-001` | Fatehpur | Uttar Pradesh | `2022-01-01` |
| `BR-002` | Bahraich | Uttar Pradesh | `2022-07-01` |
| `BR-003` | Siddharthnagar | Uttar Pradesh | `2023-01-01` |
| `BR-004` | Chitrakoot | Uttar Pradesh | `2023-07-01` |
| `BR-005` | Balrampur | Uttar Pradesh | `2024-01-01` |

## 3. Founding Background & Regulatory Boundary
Founded on `1 January 2022` by a founding group that includes a former RBI employee (separate from the source of capital). Accepting public demand deposits in India requires an RBI banking licence; Sidra Bank is strictly a **synthetic scenario** using realistic RBI IRAC and market norms for analytical modelling—not a claim of real-world licensing.

## 4. Approved Reporting Conventions
- **Currency:** `INR` / `₹`
- **Timezone:** `IST` (`Asia/Kolkata`, `UTC+05:30`); dates stored as ISO `YYYY-MM-DD`
- **Observation Period:** `2022-01-01` to `2026-06-30` (active loans extending past cutoff remain outstanding)
- **Interest Income Recognition:** Cash basis (`SUM(loan_repayments.interest_component_paid)` where `payment_date IS NOT NULL`)
- **Capital Separation:** Equity capital (`₹4.0 Cr`) and term debt (`₹2.0 Cr`) remain separate from operating revenue
