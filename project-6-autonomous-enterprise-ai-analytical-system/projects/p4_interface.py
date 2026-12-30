"""Project 4 application-facing interface (v1.0.7 Spec + v1.2 SI + StepRecord)."""

from __future__ import annotations

from typing import Any

from connections.bigquery_client import BigQueryClient
from projects._base import load_json_artifact, load_system_instruction
from projects.contracts import InterfaceStatus, StepRecord

SPEC_JSON = "Project_4_SQL_Workflow_Execution_Blueprint_Specification_v1.0.7.json"
SI_MD = "Project_4_System_Instruction_v1.2.md"


class P4Interface:
    """Application-facing interface for Project 4 artifacts, StepRecord, and SQL policy checks."""

    def get_status(self) -> InterfaceStatus:
        return InterfaceStatus(
            project="Project 4 — AI SQL Workflow Generator",
            spec_version="1.0.7",
            si_version="1.2",
            schema_version=None,
            upstream_executable_code_available=False,
            available_capabilities=[
                "Load P4 v1.0.7 Spec & SI v1.2",
                "Validate StepRecord runtime contract (query_component_ref, ISO-8601 UTC Z)",
                "Validate read-only SQL policy via BigQueryClient.validate_sql_policy",
            ],
            unavailable_capabilities=[
                "Live SQL workflow generation & execution controller (MQ4 v1.3.1 files not in workspace; deferred to Day 3/MQ3)",
            ],
            limitations=[
                "No upstream P4 Python implementation files exist in workspace (V04).",
                "No standalone Instance JSON Schema (StepRecord dataclass governs runtime records).",
            ],
        )

    def load_sources(self) -> dict[str, Any]:
        return {
            "spec_json": load_json_artifact(SPEC_JSON),
            "system_instruction": load_system_instruction(SI_MD),
        }

    def validate_step_record(self, record: StepRecord) -> list[str]:
        return record.validate()

    def validate_sql_policy(self, sql: str) -> tuple[bool, str | None]:
        return BigQueryClient.validate_sql_policy(sql)
