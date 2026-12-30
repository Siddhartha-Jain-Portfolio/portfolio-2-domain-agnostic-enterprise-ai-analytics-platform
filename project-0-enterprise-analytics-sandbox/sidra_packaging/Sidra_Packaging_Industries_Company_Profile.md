# Sidra Packaging Industries — Company Profile

**Document ID:** `SIDRA-PACK-DOC-001`  
**Version:** `1.0`  
**Status:** Approved Documentation Baseline  
**Observation Period:** `2022-01-01` to `2026-06-30` (`54` months; final period is **`2026 H1 — 6 months`**)  
**Target Dataset ID:** `sidra_packaging`

---

## 1. Company Background & Business Identity

**Sidra Packaging Industries** is a fictional Indian small-to-medium manufacturing enterprise structured as a **corrugated cardboard box conversion manufacturer (sheet plant)**.

- **What it does:** Purchases already-manufactured corrugated board sheets from external corrugator suppliers and converts them into finished cardboard boxes in varied sizes, ply constructions, and strength grades.
- **What it explicitly does NOT do:**
  - Does **not** manufacture paper from pulp or recovered waste paper.
  - Does **not** operate a paper mill or an integrated corrugation line making board from paper rolls.
  - Does **not** purchase and resell finished cardboard boxes.
  - Does **not** manufacture unrelated packaging (plastic, metal, tapes, labels, paper bags).
- **Dual Objective:** Combine commercially sustainable B2B manufacturing with comparatively favourable pricing for smaller local city-based businesses — without operating as a charity or defaulting to structural losses.

---

## 2. Location, Premises & Operating Model

- **Location:** Noida / Greater Noida Industrial Area, Uttar Pradesh, India *(planning estimate chosen for proximity to NCR recycled-kraft corrugators, FMCG/e-commerce/MSME buyers, logistics, and industrial power)*.
- **Premises:** Rented industrial shed of approximately **`10,000 sq. ft.`** *(indicative estimate ~₹1.25 lakh/month, with mild annual escalation)*.
- **Founding Date:** `2022-01-01`.
- **Operating Schedule:** Single 8-hour shift, `~25` working days/month (`300` days/year), `10%–12%` setup/maintenance downtime allowance.
- **Practical Capacity Ceiling:** **`100 MT/month` finished-product output** (`1,200 MT/year`). Input corrugated board requirement is `~1.06–1.08×` finished MT after `5%–8%` typical sheet-plant trim waste.
- **Production Model:** **Customer-order-driven (Make-to-Order / MTO).** Boxes are planned and manufactured against specific `customer_orders` / `order_items`, not mass-produced into speculative general finished stock. Limited marketing/showcase sample runs are the only non-order production exception.

---

## 3. Manufacturing Process & Core Equipment

### End-to-End Conversion Workflow
1. Purchase pre-manufactured corrugated board sheets and consumables from approved suppliers.
2. Receive and inspect sheets (quantity, GSM/ply, moisture, physical damage); segregate rejects.
3. Store **accepted** raw materials for production.
4. Receive customer order and convert pending `order_items` into MT demand queue.
5. Schedule production by priority and due date within BOM stock, workforce, and monthly capacity limits.
6. Convert sheets: cutting/trimming, creasing (scoring), slotting, optional 1–2 colour flexographic printing, folding, and joining (**PVA/hot-melt adhesive** or **wire stitching** for heavy boxes).
7. Inspect finished boxes (dimensions, squareness, ply, moisture, joint integrity, print clarity; periodic outsourced ECT/BCT/BF tests).
8. Handle defects and rework without double counting.
9. Prepare accepted order quantities for dispatch and record partial/full dispatches with dispatch-level invoices.

### Core Equipment Scope (Conversion-Only, ~₹55 Lakh Setup Estimate)
- Rotary creaser & slotter
- 1–2 colour flexographic printer-slotter
- Semi-automatic folder-gluer
- Heavy-duty wire stitching machines
- Die-cutting machine (for custom profiles/ventilation holes/tabs)
- Scrap baler, strapping tools, basic material handling, `40 kW` electrical panel
- Basic in-house QC lab (steel tape/calipers, digital moisture meter, print/joint check tools)

---

## 4. Products & Customer Segments

### Product Category
One core product category — **corrugated cardboard boxes** — with variations in:
- Length × width × height (`mm`) and computed `unit_weight_kg`
- Ply construction (`3-ply` single-wall, `5-ply` double-wall)
- Thickness / strength grade (`BF` / `ECT`)
- Joining method (`GLUED` or `STITCHED`)
- Optional flexographic printing (`printing_required`)

### Customer Segments (Internal Commercial Tiers)
| Tier | Profile | Target Discount Band *(soft guide)* | Typical Credit |
|---|---|---:|---|
| `SMALL_LOCAL` | Local shops, micro-producers, city-based small businesses | `8%–10%` off base list | `0–15 days` (often advance/UPI) |
| `MEDIUM` | Regional SMEs, distributors, repeat buyers | `3%–6%` off base list | `30 days` |
| `LARGE_COMMERCIAL` | Established enterprises, high-volume / custom-print contracts | `0%–2%` off base list | `45–60 days` |

*Internal tiers are commercial segments, not official statutory MSME classifications.*

---

## 5. Suppliers, Materials & Workforce

- **Raw Materials:** Corrugated board sheets (primary, `~55%–70%` of production cost), PVA / hot-melt folder-gluer adhesive, water-based flexographic ink, stitching wire, and strapping consumables. *(Starch-kitchen corrugator adhesive is intentionally excluded.)*
- **Recycled-Fibre Sourcing:** Preference for corrugated board made from **100% recovered/recycled fibre**, tracked via **supplier-declared `recycled_content_pct` and `evidence_doc_ref`**. Sidra Packaging is **not** FSC Chain-of-Custody (CoC) certified and makes no unsupported FSC claim.
- **Gradual Growth:** Operations do **not** start at full maturity on Day 1. Employees (`~12–17` starting → `~20–26` mature), suppliers (`~4–5` starting → `~8–12` mature), customers (`~30–45` Y1 → `~130–170` mature), and utilisation (`40%–50%` Y1 → `75%–88%` mature) ramp up realistically across `2022–2026 H1`.

---

## 6. Financial & Funding Baseline *(Planning Estimates — Outcomes Emerge From Transactions)*

- **Indicative Project Cost (`~₹105 Lakh`):** Machinery/installation/electrical/QC (`~₹55L`), rent deposit/licenses/pre-op (`~₹10L`), initial working-capital margin (`~₹40L`).
- **Indicative Funding Mix:** `~₹65L` promoter equity + `~₹40L` 5-year term loan (`~10.5%` p.a., `₹8L`/yr principal). Optional separate **`₹30L` Cash Credit (CC) revolving buffer** (additional to `₹105L`, not double-counted).
- **Scrap Recovery:** Baled trim waste (`~5%–8%`) sold to recycled paper mills (`~₹13/kg`), recorded as a distinct **`SCRAP_RECOVERY` cost-reduction credit** (excluded from box-sales revenue).
- **Accounting Integrity:** Exact P&L, cash flow, DSCR, working capital, and year-end balances are **derived from dated database transactions**, never forced to hit preset targets.

---

## 7. Environmental & Quality Posture

- **Electricity:** Realistic sheet-plant benchmark **`~85–125 kWh/MT`** (far below paper mills at 450–700 kWh/MT); **zero process steam**.
- **Water:** Minimal direct freshwater use **`<0.5 m³/MT`** (cleaning, sanitation, press washdown). Freshwater-only in v1 (no artificial treated-water reuse stream).
- **Quality Control:** In-house checks (dimensions `±1–2 mm`, squareness, moisture `6%–9%`, ply/print/joint check) supplemented by periodic outsourced ECT/BCT/BF lab tests recorded in `quality_inspections`.
