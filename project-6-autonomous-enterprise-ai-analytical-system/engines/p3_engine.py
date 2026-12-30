"""P3 — Analytical Design Engine (B-01 Stage B1-2, no SQL execution)."""

from __future__ import annotations

from typing import Any, Optional

from connections.llm_client import LLMClientProtocol
from projects.contracts import ErrorRecord, StageResult
from projects.p3_interface import P3Interface


class P3Engine:
    """Convert valid P1 and P2 outputs into a domain-agnostic, schema-validated P3 spec."""

    def __init__(
        self,
        *,
        llm_client: Optional[LLMClientProtocol] = None,
        interface: Optional[P3Interface] = None,
    ) -> None:
        self.llm_client = llm_client
        self.interface = interface or P3Interface()

    def run(
        self,
        p1_result: StageResult,
        p2_result: StageResult,
        *,
        draft_spec: Optional[dict[str, Any]] = None,
        domain_bundle: Any = None,
    ) -> StageResult:
        """Design analytical execution spec via injectable LLMClientProtocol (no SQL executed)."""
        status = self.interface.get_status()
        if (
            not isinstance(p1_result, StageResult)
            or p1_result.execution_status != "Completed"
            or not isinstance(p1_result.output, dict)
        ):
            return StageResult(
                stage="P3",
                execution_status="Blocked",
                spec_version=status.spec_version,
                si_version=status.si_version,
                schema_version=status.schema_version,
                sources_loaded=False,
                validation_performed=False,
                error=ErrorRecord(
                    error_class="Input/structure",
                    stage="P3",
                    message="P3 requires a Completed P1 StageResult with a dict output.",
                    recoverable=True,
                ),
            )
        if (
            not isinstance(p2_result, StageResult)
            or p2_result.execution_status != "Completed"
            or not isinstance(p2_result.output, dict)
        ):
            return StageResult(
                stage="P3",
                execution_status="Blocked",
                spec_version=status.spec_version,
                si_version=status.si_version,
                schema_version=status.schema_version,
                sources_loaded=False,
                validation_performed=False,
                error=ErrorRecord(
                    error_class="Input/structure",
                    stage="P3",
                    message="P3 requires a Completed P2 StageResult with a dict output.",
                    recoverable=True,
                ),
            )

        sources = self.interface.load_sources()

        if draft_spec is not None:
            candidate = draft_spec
        elif self.llm_client is not None:
            import json as _json

            schema_obj = sources.get("schema") if isinstance(sources, dict) else None
            schema_block = (
                f"\n\nMANDATORY JSON SCHEMA (follow exact nested structure, required fields, types, enums, and additionalProperties rules):\n{_json.dumps(schema_obj)}"
                if isinstance(schema_obj, dict)
                else ""
            )
            system_prompt = (
                "Generate a domain-agnostic P3 analytical execution blueprint JSON object from the "
                "validated P1 and P2 inputs. Focus strictly on analytical planning: objectives, data foundation, "
                "workflows, KPIs, traceability, validation, and handoff. Do NOT generate or execute SQL. "
                "When a question asks for an overall total, count, or rate without requesting a breakdown dimension "
                "(e.g. by date, region, category, or product), specify an overall scalar analytical grain with NO grouping "
                "dimensions — do NOT introduce unnecessary date or category grouping. "
                "When a question asks for trends over multiple months or years without requesting daily detail, "
                "specify monthly or yearly grain. "
                "Do not invent unavailable features or unsupported KPIs. "
                "STRICT ANTI-PROXY-SUBSTITUTION RULE: If the requested business concept, process, channel, method, or "
                "dimension (for example acquisition channels, marketing methods, training methods, or sourcing practices) "
                "is NOT represented in the available schema, metadata, or approved enterprise documentation, do NOT "
                "substitute another available column (such as category, segment, type, region, or branch) as a proxy. "
                "Explicitly mark the analytical plan limitation with status 'UNSUPPORTED_BY_DATA' / 'DATA_UNAVAILABLE' "
                "and state clearly which requested information is missing. "
                "Follow every required nested property, "
                "field name, data type, enum, and additionalProperties restriction."
                + schema_block
            )
            p1_json = _json.dumps(p1_result.output, default=str)[:2000]
            p2_json = _json.dumps(p2_result.output, default=str)[:3000]
            ctx_block = ""
            if domain_bundle is not None:
                from connections.gemini_client import assemble_domain_context_prompt
                from context.structured_knowledge import (
                    format_relevant_conventions,
                    format_relevant_schema_semantics,
                    load_schema_semantics,
                    load_structured_conventions,
                )

                p1_q = str(
                    p1_result.output.get("business_question")
                    or (p1_result.output.get("business_problem_blueprint", {}) or {})
                    .get("requirement_overview", {})
                    .get("standardized_business_requirement")
                    or ""
                )
                eff_q = p1_q or "business rules"
                ctx_text = assemble_domain_context_prompt(domain_bundle, max_chars=3000, query=eff_q)
                ctx_block = f"\nBUSINESS_RULES_AND_CONVENTIONS:\n{ctx_text}"
                dom_path = getattr(domain_bundle, "folder_path", None)
                conv_text = format_relevant_conventions(load_structured_conventions(dom_path), eff_q, max_chars=600)
                if conv_text:
                    ctx_block += f"\n{conv_text}"
                sem_text = format_relevant_schema_semantics(load_schema_semantics(dom_path), eff_q, stage="P3", max_chars=600)
                if sem_text:
                    ctx_block += f"\n{sem_text}"
            user_prompt = f"P1_REQUIREMENTS={p1_json}\nP2_METADATA={p2_json}{ctx_block}"
            try:
                candidate = self.llm_client.generate_json(system_prompt, user_prompt)
            except Exception as exc:  # noqa: BLE001
                return StageResult(
                    stage="P3",
                    execution_status="Failed",
                    spec_version=status.spec_version,
                    si_version=status.si_version,
                    schema_version=status.schema_version,
                    sources_loaded=True,
                    validation_performed=False,
                    error=ErrorRecord(
                        error_class="Execution",
                        stage="P3",
                        message=f"P3 LLM generation failed: {exc}",
                        recoverable=False,
                    ),
                )
        else:
            return StageResult(
                stage="P3",
                execution_status="Held",
                spec_version=status.spec_version,
                si_version=status.si_version,
                schema_version=status.schema_version,
                sources_loaded=True,
                validation_performed=False,
                limitations=["No LLMClientProtocol or draft_spec supplied; cannot generate P3 specification."],
            )

        if not isinstance(candidate, dict):
            return StageResult(
                stage="P3",
                execution_status="Failed",
                spec_version=status.spec_version,
                si_version=status.si_version,
                schema_version=status.schema_version,
                sources_loaded=True,
                validation_performed=False,
                error=ErrorRecord(
                    error_class="Input/structure",
                    stage="P3",
                    message="P3 candidate output must be a dict instance.",
                    recoverable=True,
                ),
            )

        errors = self.interface.validate_instance(candidate)
        if errors:
            return StageResult(
                stage="P3",
                execution_status="Failed",
                spec_version=status.spec_version,
                si_version=status.si_version,
                schema_version=status.schema_version,
                sources_loaded=True,
                validation_performed=True,
                validation_errors=errors,
                error=ErrorRecord(
                    error_class="Input/structure",
                    stage="P3",
                    message=f"P3 schema validation failed with {len(errors)} error(s).",
                    recoverable=True,
                ),
            )

        return StageResult(
            stage="P3",
            execution_status="Completed",
            spec_version=status.spec_version,
            si_version=status.si_version,
            schema_version=status.schema_version,
            sources_loaded=True,
            validation_performed=True,
            output=candidate,
        )
