"""Project 1 application-facing interface (V5.1 Spec + v1.1 SI + Schema 1.0)."""

from __future__ import annotations

from typing import Any

from projects._base import load_json_artifact, load_system_instruction, validate_against_schema
from projects.contracts import InterfaceStatus

SPEC_JSON = "Project1_Business_Problem_Blueprint.json"
SCHEMA_JSON = "Project1_Business_Problem_Blueprint_Instance.schema.json"
SI_MD = "Project1_System_Instructions_Universal_Business_Requirement_Validation_&_Blueprint_Standardization.md"


class P1Interface:
    """Application-facing interface for Project 1 artifacts and Instance validation."""

    def get_status(self) -> InterfaceStatus:
        return InterfaceStatus(
            project="Project 1 — Business Requirement Structuring",
            spec_version="V5.1",
            si_version="1.1",
            schema_version="1.0",
            upstream_executable_code_available=False,
            available_capabilities=[
                "Load P1 V5.1 Spec & SI v1.1 (Mode A Generation / Mode B Draft Validation)",
                "Validate P1 Instance JSON via validate_instance() against Project1_Business_Problem_Blueprint_Instance.schema.json (covering requirement_id and optional applicable_business_rule_refs)",
            ],
            unavailable_capabilities=[
                "Autonomous AI requirement interpretation (requires Day 3 orchestrator + Gemini invocation)",
            ],
            limitations=["No upstream P1 Python implementation files exist in workspace (V04)."],
        )

    def load_sources(self) -> dict[str, Any]:
        return {
            "spec_json": load_json_artifact(SPEC_JSON),
            "system_instruction": load_system_instruction(SI_MD),
            "schema": load_json_artifact(SCHEMA_JSON),
        }

    def validate_instance(self, instance: dict[str, Any]) -> list[str]:
        return validate_against_schema(instance, SCHEMA_JSON)
