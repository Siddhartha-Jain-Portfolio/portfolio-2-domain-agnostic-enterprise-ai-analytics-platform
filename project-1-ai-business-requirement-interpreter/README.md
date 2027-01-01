# Project 1 — AI Business Requirement Interpreter

## The Main Goal

Real business users never ask questions using exact database column names or formal formulas—they speak in plain, messy everyday language (for example, *"Sales seem weaker this quarter. Can you find out why?"*). Before an AI system touches any database, it needs to listen carefully and turn a casual human question into a clear, structured business requirement without guessing or inventing missing facts.

## The Problem or Need

When an LLM jumps straight from a vague prompt into SQL generation, small ambiguities turn into silent wrong answers—guessing the wrong region, substituting the wrong time period, or ignoring who is asking. Project 1 introduces a dedicated listening and clarification step before any data discovery begins.

## How I Built It

1. **Breaking down a question like a good listener:** I designed a clear method to split any casual question into three core pieces—**Business Concern** (what is worrying the user), **Business Objective** (what they want to achieve), and **Business Context** (which part of the business they mean)—and mapped how the same question shifts depending on the user's role (e.g., store manager vs. CEO).
2. **Removing barriers while blocking guesses:** Most users don't type their job title when testing an app. So if no role is stated, the interpreter smoothly defaults to an **Enterprise Analytical Function** perspective instead of blocking the conversation. However, if essential details like a region, store, or time period are missing, the AI is strictly forbidden from guessing—it flags the gap and asks for clarification.
3. **Separating confirmed facts from uncertainties:** I designed a structured output format (in both Markdown and machine-readable JSON) that strictly separates what the user explicitly said, what comes from approved company documents, and what is still missing or uncertain.
4. **Extracting KPIs, entities & genuine gaps:** The interpreter pulls out performance measures (KPIs), business entities (customers, stores, products), time frames, and comparisons—without asking overly broad follow-up questions that distort what the user originally asked.
5. **Testing a domain-agnostic blueprint:** I consolidated everything into a universal, industry-independent **Business Problem Blueprint** and tested it across **20 scenarios**—5 company-context questions, 10 mixed quantitative questions, and 5 multi-turn follow-up chains.

## Important Decisions and Challenges

- **Freezing the 10 quantitative JSON outputs:** Because AI wording varies slightly across re-runs, I saved the 10 validated JSON outputs from the quantitative tests and passed them directly into Projects 2–5. That gave every downstream project stable, repeatable inputs instead of shifting pre-work conditions.
- **Core accuracy over extra chatter:** AI naturally adds extra background context. Rather than fighting harmless extra wording, I enforced strict validation on the core business requirement and zero fake assumptions.

## What the Project Achieved

- All 20 test scenarios captured the core business requirement accurately without needing changes to the blueprint structure.
- Produced a reusable, schema-validated specification consumed directly by Projects 2–6.

## Runtime Specifications (`specs/`)

- [`Project1_Business_Problem_Blueprint.json`](specs/Project1_Business_Problem_Blueprint.json) — Universal Business Problem Blueprint specification.
- [`Project1_Business_Problem_Blueprint_Instance.schema.json`](specs/Project1_Business_Problem_Blueprint_Instance.schema.json) — JSON Schema validating every interpreted requirement instance.
- [`Project1_System_Instructions_Universal_Business_Requirement_Validation_&_Blueprint_Standardization.md`](specs/Project1_System_Instructions_Universal_Business_Requirement_Validation_%26_Blueprint_Standardization.md) — Runtime system instructions for validation and standardization.

## What I Learned

- **Structure before speed:** Pausing to separate confirmed facts from missing gaps prevents downstream guesswork far better than trying to fix bad assumptions after SQL runs.
- **Freeze validated handoffs:** Saving validated JSON outputs between stages makes multi-stage AI development predictable and testable.

## How It Connects to the Wider Platform

Project 1 is **Step 1 (`p1_engine.py`)** of the live [Project 6](../project-6-autonomous-enterprise-ai-analytical-system/README.md) analytical pipeline. Its validated JSON blueprint feeds directly into [Project 2 — AI Dataset Discovery System](../project-2-ai-dataset-discovery-system/README.md), where the platform checks which live database tables and columns can actually answer the requirement.
