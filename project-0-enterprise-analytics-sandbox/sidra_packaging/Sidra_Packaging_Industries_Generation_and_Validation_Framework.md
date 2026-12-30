# Sidra Packaging Industries — Generation and Validation Framework

**Document ID:** `SIDRA-PACK-DOC-007`  
**Version:** `1.0`  
**Status:** Approved Documentation Baseline *(Specification only — no Python generator created yet)*

---

## 1. Seeded Generation Principles

- **Deterministic Reproducibility:** Future generator (`scripts/generate_sidra_packaging_data.py`) will use a single fixed seed (e.g., `20220102`) with `random.Random(SEED)` and `Faker("en_IN")` driven by one authoritative config (`scripts/sidra_packaging_config.py`).
- **Transaction-Emergent Outcomes:** Never force exact year-end balances, revenue, profit, or active counts. Generate realistic dated transactions inside realistic operating bands; let all financial statements, stock balances, and `ground_truth_metrics` emerge naturally.

---

## 2. Five-Layer Parameter Framework

| Layer | Purpose | Examples |
|---|---|---|
| **1. Fixed Business Rules** | Hard invariants — `0` violations allowed | Sheet-plant conversion only; PK/FK integrity; non-negative stock; `actual = accepted + rejected + pending_rework`; `dispatched <= accepted <= ordered`; FIFO advance cap; `Closing Cash = Opening + OCF + ICF + FCF`. |
| **2. Operating Ranges** | Min–max sampling bands | Util ramp `40%–50%` (Y1) → `75%–88%` (Y4–Y5); trim waste `5%–8%`; moisture `6%–9%` (monsoon spikes `9%–11%`); electricity `85–125 kWh/MT`; water `<0.5 m³/MT`; discount bands `8–10%` / `3–6%` / `0–2%`; credit `0–15d` / `30d` / `45–60d`. |
| **3. Soft Target Values** | Sizing guides — not equality checks | `~100 MT/mo` practical ceiling; `~20–26` mature staff; `~8–12` suppliers; `~130–170` customers; `~20–28` SKUs; `~₹105L` project (`~₹65L` equity / `~₹40L` loan) + separate `₹30L` CC buffer. |
| **4. Derived Values** | Calculated strictly after generation | Exact revenue, CM%, EBITDA, PAT, DSCR, NWC, AR ageing, unapplied advances, historical stock, exact `ground_truth_metrics` values. |
| **5. Validation Tolerances** | Post-generation review flags (non-destructive) | Warn if `Y2–Y4 PAT < 0`, `CM < 20%`, `Y2+ OCF < 0`, `DSCR < 1.25×`, `NWC > 20%` of annualised revenue, or board cost outside `55%–70%` of production cost. |

---

## 3. Gradual Growth & Monthly Simulation Flow

For each month `m` across `2022-01` to `2026-06` (`54` months):
1. **Onboard entities** according to staggered dates (start ~`12–17` staff, `4–5` suppliers, `30–45` customers in Y1; expand smoothly to mature bands).
2. **Generate customer orders & `order_items`** with mild seasonality (festive Q3–Q4 peak, slight monsoon dip). Allow small realistic cancellation rate (`2%–4%`).
3. **Generate `procurement_records`** ahead of expected BOM demand (including inspection acceptance/rejects and single-settlement `paid_date` reflecting `15–20` supplier credit days).
4. **Schedule production (`production_records`)** in priority order (`URGENT` > `STANDARD`, `required_delivery_date ASC`, `order_date ASC`):
   `run_boxes = min(pending_qty, max_boxes_by_BOM, floor(remaining_cap_mt * 1000 / unit_weight_kg))`.
   Roll unallocated orders naturally into next month's backlog.
5. **Log `production_material_usage` & `quality_inspections`** (including monsoon moisture variation and non-overlapping `pending_rework_quantity` resolution).
6. **Log rare `inventory_adjustments`** (sparse damage, shrinkage, count corrections).
7. **Create `dispatch_records` (with dispatch-level invoices)** up to `accepted_quantity`; allow partial multi-dispatch fulfilment.
8. **Create `customer_payments`** (`ADVANCE`, `PARTIAL`, `FINAL_SETTLEMENT`) obeying date sequencing and FIFO advance caps.
9. **Record `expenses`, `environmental_readings` (1 row/month), and `capital_and_financing_events`** (opening cash, equity, loan proceeds, CapEx, monthly principal & interest).

---

## 4. Generation Rules vs. Post-Generation Validation Rules

| Stage | Rules Executed |
|---|---|
| **During Generation** | Enforce hard structural rules (`PK/FK`, date sequence, `accepted + rejected <= received`, non-negative stock, capacity cap, FIFO cap). |
| **Post-Generation Hard Validation (`0` tolerance)** | PK uniqueness/non-null (`18` tables); FK orphan count (`23` FKs); order-dispatch-payment cross-match; `actual == accepted + rejected + pending_rework`; historical raw stock `>= 0` on all 54 month-ends; `scrap_recycled_kg <= scrap_generated_kg`; `Opening + OCF + ICF + FCF == Closing Cash` (exact to `₹0.00`). |
| **Post-Generation Soft Audit Flags (report, do not alter data)** | `UNEXPECTED_MATURE_LOSS`, `WEAK_CONTRIBUTION_MARGIN`, `NEGATIVE_OPERATING_CASH`, `DEBT_SERVICE_RISK`, `EXCESSIVE_NWC`, `HIGH_SCRAP_RATE`, `HIGH_POWER_INTENSITY`. |

---

## 5. Ground-Truth Generation & H1 2026 Rule

- Compute `ground_truth_metrics` rows **solely from the validated final CSVs / BigQuery tables** (zero hard-coded expected values).
- Explicitly separate full-year windows (`2025-01-01` to `2025-12-31`), full-period windows (`2022-01-01` to `2026-06-30`), and `2026 H1` (`2026-01-01` to `2026-06-30`) so six-month totals are never compared directly against full-year totals.
