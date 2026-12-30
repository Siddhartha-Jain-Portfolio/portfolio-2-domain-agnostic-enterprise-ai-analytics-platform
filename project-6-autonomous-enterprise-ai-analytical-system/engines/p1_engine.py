"""P1 — Problem Framing Engine (B-01 Stage B1-2)."""

from __future__ import annotations

from typing import Any, Optional

from connections.llm_client import LLMClientProtocol
from projects.contracts import ErrorRecord, StageResult
from projects.domain_context import DomainContextBundle
from projects.p1_interface import P1Interface


class P1Engine:
    """Convert user_query + DomainContextBundle into a schema-validated P1 instance."""

    def __init__(
        self,
        *,
        llm_client: Optional[LLMClientProtocol] = None,
        interface: Optional[P1Interface] = None,
    ) -> None:
        self.llm_client = llm_client
        self.interface = interface or P1Interface()

    def run(
        self,
        user_query: str,
        domain_bundle: Optional[DomainContextBundle] = None,
        *,
        draft_instance: Optional[dict[str, Any]] = None,
    ) -> StageResult:
        """Frame problem via injectable LLMClientProtocol (or validate a supplied draft)."""
        status = self.interface.get_status()
        if not isinstance(user_query, str) or not user_query.strip():
            return StageResult(
                stage="P1",
                execution_status="Failed",
                spec_version=status.spec_version,
                si_version=status.si_version,
                schema_version=status.schema_version,
                sources_loaded=False,
                validation_performed=False,
                error=ErrorRecord(
                    error_class="Input/structure",
                    stage="P1",
                    message="user_query must be a non-empty string.",
                    recoverable=True,
                ),
            )

        sources = self.interface.load_sources()

        if draft_instance is not None:
            candidate = draft_instance
        elif self.llm_client is not None:
            import json as _json

            schema_obj = sources.get("schema") if isinstance(sources, dict) else None
            schema_block = (
                f"\n\nMANDATORY JSON SCHEMA (follow exact nested structure, required fields, types, enums, and additionalProperties rules):\n{_json.dumps(schema_obj)}"
                if isinstance(schema_obj, dict)
                else ""
            )
            system_prompt = (
                "Frame the business question into a valid P1 JSON object using ONLY provided domain context. "
                "Follow every required nested property, field name, data type, enum, and additionalProperties restriction. "
                "Do not invent missing business requirements, KPIs, or rules. Return a single JSON object."
                + schema_block
            )
            conv_block = ""
            if domain_bundle is not None:
                from connections.gemini_client import assemble_domain_context_prompt
                from context.structured_knowledge import format_relevant_conventions, load_structured_conventions

                domain_context = assemble_domain_context_prompt(
                    domain_bundle,
                    max_chars=4000,
                    query=user_query,
                )
                conv_text = format_relevant_conventions(
                    load_structured_conventions(getattr(domain_bundle, "folder_path", None)),
                    user_query,
                    max_chars=600,
                )
                if conv_text:
                    conv_block = f"\n{conv_text}"
            else:
                domain_context = "No domain context bundle supplied."
            user_prompt = f"Question: {user_query.strip()}\n{domain_context}{conv_block}"
            try:
                candidate = self.llm_client.generate_json(system_prompt, user_prompt)
            except Exception as exc:  # noqa: BLE001
                return StageResult(
                    stage="P1",
                    execution_status="Failed",
                    spec_version=status.spec_version,
                    si_version=status.si_version,
                    schema_version=status.schema_version,
                    sources_loaded=True,
                    validation_performed=False,
                    error=ErrorRecord(
                        error_class="Execution",
                        stage="P1",
                        message=f"P1 LLM generation failed: {exc}",
                        recoverable=False,
                    ),
                )
        else:
            return StageResult(
                stage="P1",
                execution_status="Held",
                spec_version=status.spec_version,
                si_version=status.si_version,
                schema_version=status.schema_version,
                sources_loaded=True,
                validation_performed=False,
                limitations=["No LLMClientProtocol or draft_instance supplied; cannot frame P1 instance."],
            )

        if not isinstance(candidate, dict):
            return StageResult(
                stage="P1",
                execution_status="Failed",
                spec_version=status.spec_version,
                si_version=status.si_version,
                schema_version=status.schema_version,
                sources_loaded=True,
                validation_performed=False,
                error=ErrorRecord(
                    error_class="Input/structure",
                    stage="P1",
                    message="P1 candidate output must be a dict instance.",
                    recoverable=True,
                ),
            )

        errors = self.interface.validate_instance(candidate)
        if errors:
            return StageResult(
                stage="P1",
                execution_status="Failed",
                spec_version=status.spec_version,
                si_version=status.si_version,
                schema_version=status.schema_version,
                sources_loaded=True,
                validation_performed=True,
                validation_errors=errors,
                error=ErrorRecord(
                    error_class="Input/structure",
                    stage="P1",
                    message=f"P1 schema validation failed with {len(errors)} error(s).",
                    recoverable=True,
                ),
            )

        return StageResult(
            stage="P1",
            execution_status="Completed",
            spec_version=status.spec_version,
            si_version=status.si_version,
            schema_version=status.schema_version,
            sources_loaded=True,
            validation_performed=True,
            output=candidate,
        )
