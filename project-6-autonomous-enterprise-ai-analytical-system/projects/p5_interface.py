"""Project 5 application-facing interface (P5-SPEC-v1.3 + P5-SI-v1.3)."""

from __future__ import annotations

from typing import Any

from projects._base import load_json_artifact, load_system_instruction
from projects.contracts import InterfaceStatus, ValidationStateRecord

SPEC_JSON = "Project_5_AI_Analytical_Validation_and_Explainability_Framework_Specification_v1.3.json"
SI_MD = "Project_5_System_Instruction_v1.3.md"


class P5Interface:
    """Application-facing interface for Project 5 artifacts, confidence calculation, and 3-layer states."""

    def get_status(self) -> InterfaceStatus:
        return InterfaceStatus(
            project="Project 5 — AI Validation & Explainability Engine",
            spec_version="1.3",
            si_version="1.3",
            schema_version=None,
            upstream_executable_code_available=False,
            available_capabilities=[
                "Load P5-SPEC-v1.3 & P5-SI-v1.3",
                "Validate three-layer state records via validate_state_record() (check_status, correction_status, approved release_state enums)",
                "Confidence Score = 100 - (DQF*15) - (RV*25) is implemented in contracts.compute_confidence_score() and exposed on ValidationStateRecord.confidence_score (returns None when DQF/RV unavailable)",
            ],
            unavailable_capabilities=[
                "Autonomous AI analytical validation, explanation generation, and bounded retry routing (Day 3/MQ3)",
            ],
            limitations=[
                "No upstream P5 Python implementation files exist in workspace (V04).",
                "Nova Retail DQF/RV counts remain unavailable; never fabricate a confidence score.",
            ],
        )

    def load_sources(self) -> dict[str, Any]:
        return {
            "spec_json": load_json_artifact(SPEC_JSON),
            "system_instruction": load_system_instruction(SI_MD),
        }

    def validate_state_record(self, record: ValidationStateRecord) -> list[str]:
        return record.validate()
