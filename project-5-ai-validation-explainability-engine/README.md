# Project 5 — AI Validation & Explainability Engine

## The Main Goal

By the end of [Project 4](../project-4-ai-sql-workflow-generator/README.md), the system could run queries and return numbers from Google BigQuery—but just because an AI produces a number doesn't mean it is accurate, complete, or useful to a business leader. **Project 5 acts as the quality inspector and plain-English translator:** checking results against business rules and ground-truth benchmarks, scoring confidence from verified evidence, and explaining what happened, why it happened, and what to consider next.

## The Problem or Need

A confident-sounding AI summary wrapped around a subtly wrong number is worse than no answer at all. Project 5 introduces explicit checks, honest uncertainty labels, and structured explanations so decision-makers know *how much* to trust an answer—and *why*.

## How I Built It

1. **Structured validation checklist:** Every query output is checked against criteria traced to upstream documents—confirming the right sources were used, checking for duplicate or missing records, and verifying the calculation kept the exact grain (e.g., daily vs. monthly, store vs. enterprise) the user asked for.
2. **Rule & ground-truth benchmark checks:** Because an AI can read a rulebook and still forget a discount, return, or cash-basis rule in SQL, Project 5 keeps separate checks for business-rule alignment (**RV — Result Verification**) and data-quality findings (**DQF — Data Quality Finding**). Where an approved `ground_truth_metrics` benchmark exists at the same period and grain, the answer is compared against it; where no benchmark exists, it is honestly marked unavailable rather than faked as passed or failed.
3. **Evidence-based confidence scoring:** To signal reliability transparently, the framework defines an evidence-backed scoring model:
   - **Data Quality Flags (`15%` weight):** Deducted when underlying data issues or missing conditions are proven by evidence.
   - **Rule Violations (`25%` weight):** Weighted more heavily because applying the wrong business rule changes the meaning of the entire answer.
   - Unverified or missing checks are **never** silently marked as passed—they stay explicitly unresolved.
4. **Three-part plain-English explanation:** Raw numbers alone don't help leaders act, so final answers follow a clean structure:
   - **Direct Finding** — the exact answer matching the requested metric, timeframe, and reliability status.
   - **Key Drivers (Root Cause)** — main data-backed factors behind the number, separating real contributors from coincidence.
   - **Evidence-Backed Recommendation** — practical next steps tied directly to findings (or omitted when evidence isn't strong enough).

## Important Decisions and Challenges

- **Introducing the append-only continuity log:** By Project 5, the growing portfolio had become too complex for single AI chat threads—earlier decisions kept getting forgotten. Creating a running, append-only history log eliminated AI "amnesia" and became the single most helpful working habit I carried through Project 6.
- **Honest "held" / unverified states:** Completed SQL does not automatically equal a fully verified business answer. If required validation inputs or formal evidence are missing, the system holds or qualifies the answer instead of inflating confidence.

## What the Project Achieved

- A reusable, domain-agnostic validation and explainability framework covering DQF/RV classification, confidence scoring, benchmark parity checks, and three-part business explanations.
- Clear distinction between proven findings, coincidences, and unverified evidence.

## Runtime Specifications (`specs/`)

- [`Project_5_AI_Analytical_Validation_and_Explainability_Framework_Specification_v1.3.json`](specs/Project_5_AI_Analytical_Validation_and_Explainability_Framework_Specification_v1.3.json) — Universal validation and explainability framework specification.
- [`Project_5_System_Instruction_v1.3.md`](specs/Project_5_System_Instruction_v1.3.md) — Runtime system instructions for evidence checks, scoring, and explanation formatting.

## What I Learned

- **A score without explanation isn't enough:** Pairing reliability status with specific evidence and honest limitations builds far more trust than displaying a bare percentage.
- **Separate coincidence from root cause:** Requiring data-backed proof keeps AI from inventing plausible-sounding stories when two numbers merely move together.

## How It Connects to the Wider Platform

Project 5 is **Step 5 (`p5_engine.py`)** in [Project 6](../project-6-autonomous-enterprise-ai-analytical-system/README.md). It reviews outputs from [Project 4](../project-4-ai-sql-workflow-generator/README.md) alongside enterprise benchmarks from [Project 0](../project-0-enterprise-analytics-sandbox/README.md) and hands validated, clearly explained answers to the Streamlit user interface.
