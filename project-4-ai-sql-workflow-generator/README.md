# Project 4 — AI SQL Workflow Generator

## The Main Goal

By the end of [Project 3](../project-3-ai-analytical-planning-system/README.md), the system had a clear step-by-step analytical plan—but a plan on paper still doesn't pull real numbers out of Google BigQuery. **Project 4 is the controlled execution engine:** translating approved plans into modular, read-only SQL, placing Python as a gatekeeper between AI and BigQuery, and logging every step without altering the original business logic.

## The Problem or Need

An AI model should never have unchecked access to a live database—one bad query could scan too much data, modify tables, get stuck in an infinite retry loop, or silently change the meaning of a KPI. Project 4 puts clear engineering boundaries around execution.

## How I Built It

1. **Layered, modular SQL instead of one messy block:** Just like solving a calculation step by step, queries are structured in clean, named layers (base data preparation → table joins → final aggregation) that preserve the exact grain specified in Project 3 so records never get double-counted.
2. **Translating the 10 test questions faithfully:** Converted the approved Project 3 plans for all 10 test questions into executable queries while keeping every KPI formula, filter, and rule intact. Where **3 of the 10 questions** hit genuine data limitations discovered earlier, those limits were documented honestly rather than forcing fake calculations.
3. **Putting Python as a gatekeeper (3 controlled tools):** Rather than letting the AI query BigQuery directly, Python mediates access through three strict tools:
   - **Inspect Schema** — checks only approved table and column structures.
   - **Validate SQL** — reviews the query against safety, read-only, and business rules before running anything.
   - **Execute SQL** — runs the query only after validation, dry-run cost estimation, and authorization checks pass.
4. **Coordinating order & preventing infinite loops:** Not every question needs the database—some can be answered directly from company documents. The workflow checks dependencies before advancing, tracks whether each step passed, failed, or was blocked, and caps retries so a failed step never loops endlessly.
5. **Reusable patterns & structured logging:** Separated recurring SQL building blocks from dataset-specific details and recorded timestamps, statuses, byte estimates, and errors before, during, and after execution.

## Important Decisions and Challenges

- **Strict read-only & cost guardrails:** Only `SELECT` / `WITH` queries are permitted (DDL/DML blocked). Every query passes a BigQuery dry-run and enforces the **`100 MiB` per-query `maximum_bytes_billed`** cap.
- **Handling scale and AI drift:** As Portfolio 2 grew more technical here, keeping structured logs and clear separation between AI proposals and Python enforcement became essential so execution never drifted away from Project 3's plan.
- **Anti-proxy enforcement:** Later in Project 6's semantic-alignment fix, Project 4's runtime instructions were tightened so unsupported requests cannot quietly fall back to a nearby column or table.

## What the Project Achieved

- A domain-agnostic SQL workflow specification enforcing safe, modular, read-only BigQuery execution under strict cost and retry limits.
- Clear separation between AI-generated SQL proposals and Python-enforced validation, authorization, and logging.

## Runtime Specifications (`specs/`)

- [`Project_4_SQL_Workflow_Execution_Blueprint_Specification_v1.0.7.json`](specs/Project_4_SQL_Workflow_Execution_Blueprint_Specification_v1.0.7.json) — Universal SQL Workflow Execution Blueprint specification.
- [`Project_4_System_Instruction_v1.2.md`](specs/Project_4_System_Instruction_v1.2.md) — Runtime system instructions for modular, safe SQL generation.

## What I Learned

- **Never let AI touch the database directly:** Placing Python in the middle to validate requests and enforce read-only permissions keeps the AI useful and the database protected.
- **Syntax success ≠ analytical truth:** A query can run with zero SQL errors and still answer the wrong business question—preserving the Project 3 plan and inspecting results in Project 5 are both essential.

## How It Connects to the Wider Platform

Project 4 is **Step 4 (`p4_engine.py`)** in [Project 6](../project-6-autonomous-enterprise-ai-analytical-system/README.md). It executes approved plans from [Project 3](../project-3-ai-analytical-planning-system/README.md) against Google BigQuery and passes executed rows, SQL, and cost metadata into [Project 5 — AI Validation & Explainability Engine](../project-5-ai-validation-explainability-engine/README.md).
