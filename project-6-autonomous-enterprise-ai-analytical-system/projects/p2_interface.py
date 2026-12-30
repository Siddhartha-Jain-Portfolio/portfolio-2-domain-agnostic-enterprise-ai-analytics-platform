"""Project 2 application-facing interface (v2.2 Spec + v1.1 SI + Schema 1.0)."""

from __future__ import annotations

from typing import Any

from projects._base import load_json_artifact, load_system_instruction, validate_against_schema
from projects.contracts import InterfaceStatus

SPEC_JSON = "Project2_Dataset_Blueprint_Specification.json"
SCHEMA_JSON = "Project2_Dataset_Blueprint_Instance.schema.json"
SI_MD = "Project2_SYSTEM_INSTRUCTIONS.md"


class P2Interface:
    """Application-facing interface for Project 2 artifacts, Feature contract, and Instance validation."""

    def get_status(self) -> InterfaceStatus:
        return InterfaceStatus(
            project="Project 2 — AI Dataset Discovery System",
            spec_version="2.2",
            si_version="1.1",
            schema_version="1.0",
            upstream_executable_code_available=False,
            available_capabilities=[
                "Load P2 v2.2 Spec & SI v1.1 (platform-agnostic metadata discovery)",
                "Validate P2 Instance JSON via validate_instance() against Project2_Dataset_Blueprint_Instance.schema.json (covering the 16-field generic Feature contract and P1->P2 Sec. 2 / Layer 11 handoff fields)",
            ],
            unavailable_capabilities=[
                "Autonomous AI dataset discovery / MQ1-MQ4 pipeline execution (requires Day 3 orchestrator + Gemini)",
            ],
            limitations=["No upstream P2 Python implementation files exist in workspace (V04)."],
        )

    def load_sources(self) -> dict[str, Any]:
        return {
            "spec_json": load_json_artifact(SPEC_JSON),
            "system_instruction": load_system_instruction(SI_MD),
            "schema": load_json_artifact(SCHEMA_JSON),
        }

    def validate_instance(self, instance: dict[str, Any]) -> list[str]:
        return validate_against_schema(instance, SCHEMA_JSON)
