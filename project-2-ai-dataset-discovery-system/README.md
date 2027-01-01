# Project 2 — AI Dataset Discovery System

## The Main Goal

Once [Project 1](../project-1-ai-business-requirement-interpreter/README.md) understands what the user is asking, Project 2 answers the next practical question: **which tables and columns in the database actually hold the answer?** Instead of hardcoding table names for Nova Retail, I built a reusable, domain-agnostic discovery process that takes a selected `dataset_id`, inspects live Google BigQuery metadata, maps plain-English business meanings, verifies table connections, and checks data quality before handing off to planning.

## The Problem or Need

This directly addresses the core limitation from Portfolio 1, where code depended on a fixed schema. If an AI system doesn't inspect what actually exists in the target database—and verify how tables connect—it easily invents column names or joins tables the wrong way.

## How I Built It

1. **Discovering the live database without hardcoding:** Rather than assuming fixed tables, the discovery workflow takes a `dataset_id` (such as `nova_retail`) and reads the live structure directly from BigQuery's `INFORMATION_SCHEMA`. That confirmed all `9` Nova Retail operational tables and `92` columns matched Project 0—and caught that the standalone `ground_truth_metrics` table also needed its live structure formally recorded.
2. **Assigning plain-English business meaning ("Features"):** Using approved enterprise documentation (without inventing meanings), I designed a **Feature Inventory** (Markdown + JSON) that assigns every relevant column a clear business meaning and role—identifier, measure, dimension, time field, or status—and classifies relevance (`primary`, `supporting`, `contextual`, or `non-relevant`) for each requirement.
3. **Mapping and verifying table joins ("Join Map"):** Because real business questions span multiple tables, Project 2 maps parent-to-child relationships, verifies them against live BigQuery metadata, and keeps separate join paths distinct so unrelated questions never mix.
4. **Auditing live data quality honestly:** Before recommending data for analysis, live BigQuery records were checked against business rules. That surfaced real-world nuances—such as region names stored in title case (`"North"`) rather than all-caps (`"NORTH"`), and `31` missing actual delivery dates representing valid in-transit or late vendor deliveries rather than corrupt rows.
5. **Packaging a reusable blueprint + initial instance:** Consolidated everything into a universal, industry-independent **Dataset Blueprint** and an initial populated **Instance** built from the 10 frozen Nova Retail test questions from Project 1.

## Important Decisions and Challenges

- **Refusing to fake missing links:** When Test Question 6 asked about South-region vendor/purchase-order performance—where no direct region field existed on the relevant vendor/PO tables—I refused to invent an artificial link. It was carried forward honestly as an unresolved scope gap.
- **Separating universal logic from the initial example:** Keeping the reusable discovery specification separate from the initial 10-question Nova Retail test instance ensured the architecture could be reused across the other enterprise datasets (**Sidra Bank** and **Sidra Packaging Industries**) without modifying core logic.

## What the Project Achieved

- Dynamic, metadata-driven schema discovery across Google BigQuery datasets without hardcoded table names.
- Verified feature meanings, join maps, and honest data-quality notes feeding directly into Project 3.

## Runtime Specifications (`specs/`)

- [`Project2_Dataset_Blueprint_Specification.json`](specs/Project2_Dataset_Blueprint_Specification.json) — Universal Dataset Blueprint specification.
- [`Project2_Dataset_Blueprint_Instance.schema.json`](specs/Project2_Dataset_Blueprint_Instance.schema.json) — JSON Schema validating discovered dataset instances.
- [`Project2_SYSTEM_INSTRUCTIONS.md`](specs/Project2_SYSTEM_INSTRUCTIONS.md) — Runtime system instructions for schema discovery and metadata mapping.

## What I Learned

- **Never invent missing connections:** Flagging a genuine schema gap honestly is far safer than forcing a plausible-looking join that silently misleads the user.
- **Live metadata is the source of truth:** Checking `INFORMATION_SCHEMA` directly caught details (like `ground_truth_metrics` and title-case region values) that static documents alone can miss.

## How It Connects to the Wider Platform

Project 2 is **Step 2 (`p2_engine.py`)** in [Project 6](../project-6-autonomous-enterprise-ai-analytical-system/README.md). It consumes validated requirements from [Project 1](../project-1-ai-business-requirement-interpreter/README.md) and hands verified tables, columns, joins, and scope gaps to [Project 3 — AI Analytical Planning System](../project-3-ai-analytical-planning-system/README.md).
