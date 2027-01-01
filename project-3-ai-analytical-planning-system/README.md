# Project 3 — AI Analytical Planning System

## The Main Goal

By the end of [Project 2](../project-2-ai-dataset-discovery-system/README.md), the system knew what the user was asking and which tables existed—but having the raw ingredients still doesn't tell you how to cook the meal. **Project 3 acts like the strategic brain:** planning the exact analytical roadmap before a single line of SQL is written or executed.

## The Problem or Need

When AI writes SQL immediately without planning, it frequently mixes up the aggregation level (causing double-counting), confuses filters with groupings, or applies slightly different formulas for the same KPI. Separating planning from SQL execution stops those errors before code exists.

## How I Built It

1. **Treating questions like math word problems:** Just like reading a word problem carefully before touching any formula, Project 3 separates the business question from the analytical objective. It classifies each request into one of four clear strategies—**descriptive**, **diagnostic**, **comparative**, or **predictive**—and states the expected analytical outcome upfront.
2. **Locking down exact KPI formulas & populations:** Every analytical objective maps to an approved KPI formula with an explicit numerator, denominator, time basis (period-based vs. point-in-time), and target population—so different stores, regions, or periods can never compute the same metric differently.
3. **Defining grain, grouping & filters before aggregation:** Project 3 sets strict rules for **data grain** (e.g., product level vs. order level) to prevent double-counting, and keeps **filtering** (which records belong) strictly separate from **grouping** (how the answer is organized).
4. **Mapping step-by-step workflows & decision trees:** Like numbered steps in a notebook where Step 1 feeds Step 2, the plan captures sequence, dependencies, and conditional branches. When a request hits a real data limit—such as Question 6's South-region vendor gap—the plan stops honestly and carries the limitation forward rather than inventing a fake branch.
5. **Packaging a reusable blueprint (zero SQL):** Combined Project 1, Project 2, and all planning rules into a universal, industry-independent **Analytical Execution Blueprint** (Markdown + JSON) plus the populated 10-question instance ready for Project 4.

## Important Decisions and Challenges

- **No SQL in Project 3:** Keeping SQL strictly out of this stage forces the AI to get the business logic, grain, and KPI definitions right first—making SQL generation in Project 4 far cleaner and easier to audit.
- **Anti-proxy discipline:** Later in Project 6's semantic-alignment refinement, Project 3's planning rules were further strengthened to explicitly flag unsupported concepts so missing data is never silently replaced with a nearby substitute metric.

## What the Project Achieved

- A standardized, domain-agnostic blueprint translating requirements and schemas into deterministic analytical plans covering grain, metrics, KPI definitions, joins, and filters.
- Complete 10-question blueprint instance with honest propagation of known data limitations.

## Runtime Specifications (`specs/`)

- [`Project3_Analytical_Execution_Blueprint_Specification_JSON.json`](specs/Project3_Analytical_Execution_Blueprint_Specification_JSON.json) — Universal Analytical Execution Blueprint specification.
- [`Project3_Analytical_Execution_Blueprint_Instance.schema.json`](specs/Project3_Analytical_Execution_Blueprint_Instance.schema.json) — JSON Schema validating generated execution plans.
- [`Project3_System_Instructions.md`](specs/Project3_System_Instructions.md) — Runtime system instructions for analytical planning (no SQL generation).

## What I Learned

- **Plan the logic before writing queries:** Most "SQL bugs" are actually unclear-logic bugs—fixing grain and population rules upfront prevents double-counting and drifting definitions.
- **Carry limitations forward honestly:** A trustworthy plan clearly marks where the data ends instead of pretending missing information exists.

## How It Connects to the Wider Platform

Project 3 is **Step 3 (`p3_engine.py`)** in [Project 6](../project-6-autonomous-enterprise-ai-analytical-system/README.md). It bridges [Project 2](../project-2-ai-dataset-discovery-system/README.md) (verified data) and [Project 4 — AI SQL Workflow Generator](../project-4-ai-sql-workflow-generator/README.md) (controlled SQL execution).
