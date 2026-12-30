"""P4 — SQL Execution and Audit Engine (B-01 Stage B1-3, P4 v1.0.7)."""

from __future__ import annotations

import re
from typing import Any, Optional

from connections.data_connector import DataConnector
from connections.llm_client import LLMClientProtocol
from context.memory_models import utc_now_iso_z
from projects.contracts import ErrorRecord, StageResult, StepRecord
from projects.p4_interface import P4Interface

DEFAULT_MAX_BYTES_BILLED = 100 * 1024 * 1024  # 100 MB

_SQL_KEYWORDS_AFTER_TABLE = {
    "ON", "USING", "WHERE", "GROUP", "ORDER", "HAVING", "LIMIT", "OFFSET",
    "UNION", "INTERSECT", "EXCEPT", "JOIN", "INNER", "LEFT", "RIGHT", "FULL",
    "CROSS", "NATURAL", "SET", "VALUES", "INTO", "SELECT", "FROM", "WHEN", "AS",
}


def _extract_columns_by_table(p2_out: dict[str, Any]) -> dict[str, list[dict[str, str]]]:
    """Safely extract discovered {table_name: [{column_name, data_type}]} from P2 output."""
    raw = p2_out.get("columns_by_table")
    if not isinstance(raw, dict):
        return {}
    cleaned: dict[str, list[dict[str, str]]] = {}
    for table_name, cols in raw.items():
        if not isinstance(table_name, str) or not isinstance(cols, list):
            continue
        entries: list[dict[str, str]] = []
        for c in cols:
            if isinstance(c, dict) and isinstance(c.get("column_name"), str):
                entries.append(
                    {
                        "column_name": c["column_name"],
                        "data_type": str(c.get("data_type") or ""),
                    }
                )
        if entries:
            cleaned[table_name] = entries
    return cleaned


def _format_schema_columns(columns_by_table: dict[str, list[dict[str, str]]]) -> str:
    """Format discovered schema metadata compactly with exact names, casing, and data types."""
    if not columns_by_table:
        return "No column-level metadata supplied."
    lines: list[str] = []
    for table_name in sorted(columns_by_table.keys()):
        cols_fmt = ", ".join(
            f"{c['column_name']} ({c['data_type']})" if c["data_type"] else c["column_name"]
            for c in columns_by_table[table_name]
        )
        lines.append(f"- {table_name}: {cols_fmt}")
    return "\n".join(lines)


def _strip_sql_comments_and_strings(sql: str) -> str:
    """Strip SQL comments and single-quoted string literals to avoid false-positive identifier matches."""
    no_block = re.sub(r"/\*.*?\*/", " ", sql, flags=re.DOTALL)
    no_line = re.sub(r"--[^\n]*", " ", no_block)
    no_strings = re.sub(r"'(?:''|[^'])*'", "''", no_line)
    return no_strings


def _validate_sql_against_schema(
    sql: str,
    columns_by_table: dict[str, list[dict[str, str]]],
) -> list[str]:
    """Conservative check of qualified column references against discovered table columns.

    Does not silently rename or invent columns. Returns explicit errors for non-existent
    qualified column references (or casing mismatches) on known base tables.
    """
    if not columns_by_table:
        return []
    cleaned = _strip_sql_comments_and_strings(sql)

    known_tables_lower = {t.lower(): t for t in columns_by_table}
    col_sets_exact = {
        t: {c["column_name"] for c in cols} for t, cols in columns_by_table.items()
    }
    col_sets_lower = {
        t: {c["column_name"].lower(): c["column_name"] for c in cols}
        for t, cols in columns_by_table.items()
    }

    cte_names = {
        m.group(1).lower()
        for m in re.finditer(r"(?:\bWITH\b|,)\s*([A-Za-z_][A-Za-z0-9_]*)\s+AS\s*\(", cleaned, re.IGNORECASE)
    }

    alias_to_table: dict[str, str] = {}
    table_pattern = re.compile(
        r"\b(?:FROM|JOIN)\s+`?(?:[A-Za-z0-9_-]+\.)*([A-Za-z_][A-Za-z0-9_]*)`?(?:\s+(?:AS\s+)?([A-Za-z_][A-Za-z0-9_]*))?",
        re.IGNORECASE,
    )
    for m in table_pattern.finditer(cleaned):
        raw_table = m.group(1)
        raw_alias = m.group(2)
        tl = raw_table.lower()
        if tl in cte_names or tl not in known_tables_lower:
            continue
        canonical_table = known_tables_lower[tl]
        alias_to_table[tl] = canonical_table
        if raw_alias and raw_alias.upper() not in _SQL_KEYWORDS_AFTER_TABLE:
            al = raw_alias.lower()
            if al not in cte_names:
                alias_to_table[al] = canonical_table

    if not alias_to_table:
        return []

    errors: list[str] = []
    seen: set[tuple[str, str]] = set()
    ref_pattern = re.compile(r"\b([A-Za-z_][A-Za-z0-9_]*)\.([A-Za-z_][A-Za-z0-9_]*)\b")
    for m in ref_pattern.finditer(cleaned):
        qualifier, col = m.group(1), m.group(2)
        ql = qualifier.lower()
        if ql not in alias_to_table:
            continue
        table = alias_to_table[ql]
        # Skip dataset.table matches such as nova_retail.orders
        if col.lower() in known_tables_lower:
            continue
        if col in col_sets_exact[table]:
            continue
        key = (table, col)
        if key in seen:
            continue
        seen.add(key)
        if col.lower() in col_sets_lower[table]:
            expected = col_sets_lower[table][col.lower()]
            errors.append(
                f"Column casing mismatch '{qualifier}.{col}' for table '{table}'; expected exact name '{expected}'."
            )
        else:
            errors.append(
                f"Unknown column '{col}' referenced on table '{table}' (qualifier '{qualifier}')."
            )
    return errors


class P4Engine:
    """Convert approved P3 spec into policy-checked, dry-run-gated SQL execution with StepRecords."""

    def __init__(
        self,
        connector: DataConnector,
        *,
        interface: Optional[P4Interface] = None,
        llm_client: Optional[LLMClientProtocol] = None,
        max_bytes_billed: int = DEFAULT_MAX_BYTES_BILLED,
        max_rows: int = 100,
    ) -> None:
        self.connector = connector
        self.interface = interface or P4Interface()
        self.llm_client = llm_client
        self.max_bytes_billed = max_bytes_billed
        self.max_rows = max_rows

    def run(
        self,
        p3_result: StageResult,
        *,
        workflow_id: str,
        run_id: str,
        sql: Optional[str] = None,
        allow_execution: bool = False,
        p2_result: Optional[StageResult] = None,
        domain_bundle: Any = None,
    ) -> StageResult:
        """Validate SQL, run dry-run, and optionally execute read-only SQL via DataConnector."""
        status = self.interface.get_status()
        if (
            not isinstance(p3_result, StageResult)
            or p3_result.execution_status != "Completed"
            or not isinstance(p3_result.output, dict)
        ):
            return StageResult(
                stage="P4",
                execution_status="Blocked",
                spec_version=status.spec_version,
                si_version=status.si_version,
                schema_version=status.schema_version,
                sources_loaded=False,
                validation_performed=False,
                error=ErrorRecord(
                    error_class="Input/structure",
                    stage="P4",
                    message="P4 requires a Completed P3 StageResult with a dict output.",
                    recoverable=True,
                ),
            )

        self.interface.load_sources()
        p2_out = p2_result.output if (p2_result is not None and isinstance(p2_result.output, dict)) else {}
        columns_by_table = _extract_columns_by_table(p2_out)
        query = sql if sql is not None else p3_result.output.get("sql")
        if (not isinstance(query, str) or not query.strip()) and self.llm_client is not None:
            import json as _json

            from connections.gemini_client import assemble_domain_context_prompt

            schema_block = _format_schema_columns(columns_by_table)
            p3_json = _json.dumps(p3_result.output, default=str)[:3000]
            p2_summary = {k: v for k, v in p2_out.items() if k != "columns_by_table"}
            p2_json = _json.dumps(p2_summary, default=str)[:2000]
            p3_req = p3_result.output.get("requirement") if isinstance(p3_result.output.get("requirement"), dict) else {}
            p3_query = str(p3_req.get("requirement_text") or p3_json[:500])
            from context.structured_knowledge import (
                format_relevant_conventions,
                format_relevant_schema_semantics,
                load_schema_semantics,
                load_structured_conventions,
            )

            dom_path = getattr(domain_bundle, "folder_path", None) if domain_bundle is not None else None
            ctx_text = (
                assemble_domain_context_prompt(domain_bundle, max_chars=4000, query=p3_query)
                if domain_bundle is not None
                else "No domain context supplied."
            )
            conv_text = format_relevant_conventions(load_structured_conventions(dom_path), p3_query, max_chars=600)
            sem_text = format_relevant_schema_semantics(load_schema_semantics(dom_path), p3_query, stage="P4", max_chars=1200)
            structured_block = ""
            if conv_text:
                structured_block += f"\n{conv_text}"
            if sem_text:
                structured_block += f"\n{sem_text}"
            dataset_id = str(p2_out.get("dataset_id") or getattr(self.connector, "dataset_id", "") or "")
            project_id = str(getattr(self.connector, "project_id", "") or "")
            sys_prompt = (
                "You are Project 4 — AI SQL Workflow Generator. Generate a single read-only BigQuery SQL query "
                "(SELECT or WITH only, zero DDL/DML) to execute the approved P3 analytical plan. "
                "Use ONLY exact table names, column names, casing, and data types listed in SCHEMA_COLUMNS. "
                "Do NOT invent or assume column names that are not in SCHEMA_COLUMNS. "
                "Use ONLY exact categorical/enum string literals documented in the retrieved domain context for filter values; "
                "do NOT invent status or category literals that are not explicitly listed for that column. "
                "When the question asks for totals, counts, rankings, shares, or comparisons, write a complete SQL aggregation "
                "(SUM/COUNT/AVG/GROUP BY) — do NOT return sampled raw transaction rows as a substitute for an aggregate. "
                "When a question asks for an overall total, count, or rate without specifying a breakdown dimension, return a single "
                "aggregated row with NO GROUP BY. "
                "When a question asks for trends over an observation period spanning multiple months or years without requesting daily "
                "detail, aggregate at monthly (YYYY-MM) or yearly grain so the full period fits within the row limit. "
                "Never SUM() running-balance or point-in-time balance columns (e.g., balance_after, closing balances) across multiple "
                "transactions of the same account or entity; select each entity's latest available balance as of each period end "
                "(carrying forward the prior balance when no newer transaction exists in that period) before summing across entities. "
                "Never join CTEs or tables aggregated at different grains on a coarse key like month alone when either side has "
                "multiple rows per month; pre-aggregate EVERY CTE to the exact same target grain (e.g., 1 row per month or 1 row "
                "per order_id) before joining so additive measures are never multiplied by many-to-many fan-out. "
                "CRITICAL ANTI-FAN-OUT RULE: When combining counts or sums from TWO OR MORE separate 1:N child tables grouped by a "
                "shared entity key (e.g., customers + savings_accounts + loans per branch_id, or orders + returns + inventory per store_id), "
                "NEVER join those child tables together directly before aggregating — that creates a Cartesian fan-out yielding identical "
                "inflated counts across columns. Instead, pre-aggregate EACH child table separately to 1 row per entity key in its own CTE "
                "(e.g., SELECT branch_id, COUNT(*) AS ... FROM ... GROUP BY branch_id), then LEFT JOIN the pre-aggregated CTEs to the parent table. "
                "DISAMBIGUATION RULE: When two tables share an enum literal (for example 'CLOSED' appearing in both business_status and "
                "asset_classification), ALWAYS choose the table and column whose documented allowed_enums match ALL user-mentioned categories "
                "and the intended business concept in the question/clarification — never substitute a different status column from another table. "
                "STRICT ANTI-PROXY-SUBSTITUTION RULE (DATA_UNAVAILABLE / UNSUPPORTED_BY_DATA): If the requested business concept, "
                "dimension, channel, method, or process is NOT represented in SCHEMA_COLUMNS, P2_METADATA, or the approved enterprise "
                "documentation, DO NOT substitute a different column (such as customer_category, segment, type, region, or branch) "
                "and DO NOT generate a proxy SQL query. Instead return JSON with \"sql\": \"\", \"status\": \"UNSUPPORTED_BY_DATA\", "
                "and \"notes\": \"DATA_UNAVAILABLE: <state clearly which requested information is missing>\". "
                "When a question asks for overall entity, borrower, order or similar totals alongside optional downstream observations "
                "(such as outcomes or returns), use LEFT JOIN rather than INNER JOIN so that entities without downstream records are not "
                "silently excluded from the overall totals. Apply this based on the actual business question and table relationships; "
                "do not force LEFT JOIN where matching records are genuinely required. "
                "SUBSET-ATTRIBUTE SCOPE RULE: When a question asks for overall population totals (e.g., all borrowers or all loans) AND also "
                "asks about an attribute or observation that applies only to a subset category (e.g., business performance fields populated only "
                "for SMALL_BUSINESS loans while intentionally blank for PERSONAL loans), DO NOT filter the entire query to that subset with WHERE. "
                "Keep the entire population (include loan_type / entity category alongside the observation columns using LEFT JOIN or separate "
                "pre-aggregated CTEs), and ALWAYS pre-aggregate or deduplicate at the parent entity/loan grain before summing additive measures "
                "(like principal_amount) so 1:N downstream observation records never duplicate parent amounts. "
                "Always match the exact requested analytical grain: if a table has a finer grain (e.g., location x item) "
                "and the question asks 'by item' or 'per location', GROUP BY only the requested dimension(s) and aggregate "
                "additive measures with SUM/COUNT; only return combined detail grain when both dimensions are explicitly requested. "
                "Respect current-state snapshot vs historical transaction semantics documented in the domain context. "
                "Use the domain context for business rules, canonical measures, value casing, and reporting conventions "
                "(such as approved timezone conversions when reporting business dates from TIMESTAMP columns). "
                "Return a JSON object with exact key 'sql' (non-empty string) and optional 'query_component_ref'."
            )
            usr_prompt = (
                f"TARGET_PROJECT={project_id}\n"
                f"TARGET_DATASET={dataset_id}\n"
                f"SCHEMA_COLUMNS:\n{schema_block}\n"
                f"{structured_block}\n"
                f"P3_PLAN={p3_json}\n"
                f"P2_METADATA={p2_json}\n"
                f"{ctx_text}"
            )
            try:
                gen = self.llm_client.generate_json(sys_prompt, usr_prompt)
            except Exception as exc:  # noqa: BLE001
                return StageResult(
                    stage="P4",
                    execution_status="Failed",
                    spec_version=status.spec_version,
                    si_version=status.si_version,
                    schema_version=status.schema_version,
                    sources_loaded=True,
                    validation_performed=False,
                    error=ErrorRecord(
                        error_class="Execution",
                        stage="P4",
                        message=f"P4 SQL generation failed: {exc}",
                        recoverable=True,
                    ),
                )
            if isinstance(gen, dict) and str(gen.get("status") or "").strip().upper() in {"UNSUPPORTED_BY_DATA", "DATA_UNAVAILABLE"}:
                reason = str(gen.get("notes") or gen.get("reason") or "Requested business concept is not available in the schema or documentation.").strip()
                if not reason.upper().startswith(("DATA_UNAVAILABLE", "UNSUPPORTED_BY_DATA")):
                    reason = f"UNSUPPORTED_BY_DATA: {reason}"
                return StageResult(
                    stage="P4",
                    execution_status="Failed",
                    spec_version=status.spec_version,
                    si_version=status.si_version,
                    schema_version=status.schema_version,
                    sources_loaded=True,
                    validation_performed=True,
                    validation_errors=[reason],
                    error=ErrorRecord(
                        error_class="UNSUPPORTED_BY_DATA",
                        stage="P4",
                        message=reason,
                        recoverable=False,
                    ),
                )
            if not isinstance(gen, dict) or not isinstance(gen.get("sql"), str) or not gen["sql"].strip():
                return StageResult(
                    stage="P4",
                    execution_status="Failed",
                    spec_version=status.spec_version,
                    si_version=status.si_version,
                    schema_version=status.schema_version,
                    sources_loaded=True,
                    validation_performed=True,
                    validation_errors=["SQL generator did not return a JSON object with a non-empty 'sql' string."],
                    error=ErrorRecord(
                        error_class="Input/structure",
                        stage="P4",
                        message="P4 SQL generator returned invalid or missing 'sql'.",
                        recoverable=True,
                    ),
                )
            query = gen["sql"]

        if not isinstance(query, str) or not query.strip():
            step = StepRecord(
                workflow_id=workflow_id,
                run_id=run_id,
                step_id="P4-SQL-MISSING",
                sequence=1,
                status="UNAVAILABLE",
                started_at=utc_now_iso_z(),
                finished_at=utc_now_iso_z(),
                query_component_ref="unavailable",
                notes="No SQL query supplied in P3 output or explicit argument.",
            )
            step_errors = self.interface.validate_step_record(step)
            return StageResult(
                stage="P4",
                execution_status="Held" if not step_errors else "Failed",
                spec_version=status.spec_version,
                si_version=status.si_version,
                schema_version=status.schema_version,
                sources_loaded=True,
                validation_performed=True,
                validation_errors=step_errors,
                limitations=["No SQL query component available; P4 held without inventing SQL."],
                output={"rows": [], "step_records": [step]},
            )

        started = utc_now_iso_z()
        # Step 1: Reuse connector's canonical SQL policy check (no duplicated regex rules).
        ok, reason = self.connector.validate_sql_policy(query)
        if not ok:
            return StageResult(
                stage="P4",
                execution_status="Failed",
                spec_version=status.spec_version,
                si_version=status.si_version,
                schema_version=status.schema_version,
                sources_loaded=True,
                validation_performed=True,
                validation_errors=[reason or "SQL policy check failed."],
                error=ErrorRecord(
                    error_class="Input/structure",
                    stage="P4",
                    message=reason or "SQL policy check failed.",
                    recoverable=True,
                ),
            )

        # Step 1b: Pre-dry-run schema check against discovered column metadata.
        schema_errors = _validate_sql_against_schema(query, columns_by_table)
        if schema_errors:
            return StageResult(
                stage="P4",
                execution_status="Failed",
                spec_version=status.spec_version,
                si_version=status.si_version,
                schema_version=status.schema_version,
                sources_loaded=True,
                validation_performed=True,
                validation_errors=schema_errors,
                output={"rows": [], "sql": query, "step_records": []},
                error=ErrorRecord(
                    error_class="Input/structure",
                    stage="P4",
                    message=f"SQL schema check failed with {len(schema_errors)} error(s): {schema_errors[0]}",
                    recoverable=True,
                ),
            )

        # Step 2: Mandatory dry-run before execution.
        try:
            dry = self.connector.dry_run_sql(query)
        except Exception as exc:  # noqa: BLE001
            return StageResult(
                stage="P4",
                execution_status="Failed",
                spec_version=status.spec_version,
                si_version=status.si_version,
                schema_version=status.schema_version,
                sources_loaded=True,
                validation_performed=True,
                output={"rows": [], "sql": query, "step_records": []},
                error=ErrorRecord(
                    error_class="Execution",
                    stage="P4",
                    message=f"Dry-run failed: {exc}",
                    recoverable=False,
                ),
            )

        if getattr(dry, "status", None) != "Passed":
            return StageResult(
                stage="P4",
                execution_status="Failed",
                spec_version=status.spec_version,
                si_version=status.si_version,
                schema_version=status.schema_version,
                sources_loaded=True,
                validation_performed=True,
                output={"rows": [], "sql": query, "step_records": []},
                error=ErrorRecord(
                    error_class="Execution",
                    stage="P4",
                    message=getattr(dry, "error", None) or "Dry-run did not pass.",
                    recoverable=False,
                ),
            )

        dry_details = getattr(dry, "details", {}) or {}
        estimate = dry_details.get("bytes_processed_estimate")
        if estimate is not None and estimate > self.max_bytes_billed:
            return StageResult(
                stage="P4",
                execution_status="Failed",
                spec_version=status.spec_version,
                si_version=status.si_version,
                schema_version=status.schema_version,
                sources_loaded=True,
                validation_performed=True,
                error=ErrorRecord(
                    error_class="Analytical control",
                    stage="P4",
                    message=f"Dry-run estimate ({estimate} B) exceeds max_bytes_billed ({self.max_bytes_billed} B).",
                    recoverable=False,
                ),
            )

        # Step 3: Explicit trusted permission gate for live/mock execution.
        if not allow_execution:
            step = StepRecord(
                workflow_id=workflow_id,
                run_id=run_id,
                step_id="P4-DRY-RUN",
                sequence=1,
                status="PASSED",
                started_at=started,
                finished_at=utc_now_iso_z(),
                tool_name="dry_run_sql",
                data={"bytes_processed_estimate": estimate},
                query_component_ref="dry_run_only",
                evidence_type="local_controller",
                notes="SQL validated and dry-run passed; execution skipped because allow_execution=False.",
            )
            step_errors = self.interface.validate_step_record(step)
            return StageResult(
                stage="P4",
                execution_status="Held" if not step_errors else "Failed",
                spec_version=status.spec_version,
                si_version=status.si_version,
                schema_version=status.schema_version,
                sources_loaded=True,
                validation_performed=True,
                validation_errors=step_errors,
                limitations=["SQL execution not authorised (allow_execution=False); dry-run completed only."],
                output={"rows": [], "step_records": [step]},
            )

        try:
            exec_res = self.connector.execute_readonly_sql(query, max_rows=self.max_rows)
        except Exception as exc:  # noqa: BLE001
            return StageResult(
                stage="P4",
                execution_status="Failed",
                spec_version=status.spec_version,
                si_version=status.si_version,
                schema_version=status.schema_version,
                sources_loaded=True,
                validation_performed=True,
                error=ErrorRecord(
                    error_class="Execution",
                    stage="P4",
                    message=f"SQL execution failed: {exc}",
                    recoverable=False,
                ),
            )

        if getattr(exec_res, "status", None) != "Passed":
            return StageResult(
                stage="P4",
                execution_status="Failed",
                spec_version=status.spec_version,
                si_version=status.si_version,
                schema_version=status.schema_version,
                sources_loaded=True,
                validation_performed=True,
                error=ErrorRecord(
                    error_class="Execution",
                    stage="P4",
                    message=getattr(exec_res, "error", None) or "SQL execution did not pass.",
                    recoverable=False,
                ),
            )

        details = getattr(exec_res, "details", {}) or {}
        rows: list[dict[str, Any]] = details.get("rows", [])
        step = StepRecord(
            workflow_id=workflow_id,
            run_id=run_id,
            step_id="P4-EXEC",
            sequence=1,
            status="PASSED",
            started_at=started,
            finished_at=utc_now_iso_z(),
            tool_name="execute_readonly_sql",
            data={
                "job_id": details.get("job_id"),
                "bytes_processed": details.get("bytes_processed"),
                "bytes_billed": details.get("bytes_billed"),
                "row_count": len(rows),
            },
            output_id=details.get("job_id"),
            query_component_ref="readonly_sql",
            evidence_type="data_connector",
        )
        step_errors = self.interface.validate_step_record(step)
        if step_errors:
            return StageResult(
                stage="P4",
                execution_status="Failed",
                spec_version=status.spec_version,
                si_version=status.si_version,
                schema_version=status.schema_version,
                sources_loaded=True,
                validation_performed=True,
                validation_errors=step_errors,
                error=ErrorRecord(
                    error_class="Input/structure",
                    stage="P4",
                    message=f"P4 StepRecord validation failed with {len(step_errors)} error(s).",
                    recoverable=True,
                ),
            )

        completed_output: dict[str, Any] = {
            "sql": query,
            "rows": rows,
            "row_count": len(rows),
            "step_records": [step],
            "job_id": details.get("job_id"),
            "bytes_processed": details.get("bytes_processed"),
            "bytes_billed": details.get("bytes_billed"),
        }
        if isinstance(details.get("output_schema"), (list, tuple)):
            completed_output["output_schema"] = list(details["output_schema"])
        elif rows and isinstance(rows[0], dict):
            completed_output["output_schema"] = list(rows[0].keys())

        return StageResult(
            stage="P4",
            execution_status="Completed",
            spec_version=status.spec_version,
            si_version=status.si_version,
            schema_version=status.schema_version,
            sources_loaded=True,
            validation_performed=True,
            output=completed_output,
        )
