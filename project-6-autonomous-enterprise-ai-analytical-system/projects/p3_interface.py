"""Project 3 application-facing interface (v2.1 Spec + v1.1 SI + Schema 1.0)."""

from __future__ import annotations

from typing import Any

from projects._base import load_json_artifact, load_system_instruction, validate_against_schema
from projects.contracts import InterfaceStatus

SPEC_JSON = "Project3_Analytical_Execution_Blueprint_Specification_JSON.json"
SCHEMA_JSON = "Project3_Analytical_Execution_Blueprint_Instance.schema.json"
SI_MD = "Project3_System_Instructions.md"


class P3Interface:
    """Application-facing interface for Project 3 artifacts and 23-object Instance validation."""

    def get_status(self) -> InterfaceStatus:
        return InterfaceStatus(
            project="Project 3 — AI Analytical Planning System",
            spec_version="2.1",
            si_version="1.1",
            schema_version="1.0",
            upstream_executable_code_available=False,
            available_capabilities=[
                "Load P3 v2.1 Spec & SI v1.1",
                "Validate P3 Instance JSON via validate_instance() against Project3_Analytical_Execution_Blueprint_Instance.schema.json (covering the 23-object structure and handoff.source_reference)",
            ],
            unavailable_capabilities=[
                "Autonomous AI analytical planning execution (requires Day 3 orchestrator + Gemini)",
            ],
            limitations=["No upstream P3 Python implementation files exist in workspace (V04)."],
        )

    def load_sources(self) -> dict[str, Any]:
        return {
            "spec_json": load_json_artifact(SPEC_JSON),
            "system_instruction": load_system_instruction(SI_MD),
            "schema": load_json_artifact(SCHEMA_JSON),
        }

    def validate_instance(self, instance: dict[str, Any]) -> list[str]:
        return validate_against_schema(instance, SCHEMA_JSON)
