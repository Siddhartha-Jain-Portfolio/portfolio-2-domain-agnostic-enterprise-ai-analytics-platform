"""Shared helper for loading active P1-P5 specs, SIs, and JSON Schemas without duplication."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator

WORKSPACE_ROOT = Path(__file__).resolve().parents[2]
BLUEPRINTS_DIR = WORKSPACE_ROOT / "00 Project Blueprints"
SI_DIR = WORKSPACE_ROOT / "01 Project System Instructions"

# Hosted Portfolio 2 repository mapping (project-1..5/specs/) for the 13 runtime files
_HOSTED_SPEC_FOLDERS: dict[str, str] = {
    "Project1_": "project-1-ai-business-requirement-interpreter/specs",
    "Project2_": "project-2-ai-dataset-discovery-system/specs",
    "Project3_": "project-3-ai-analytical-planning-system/specs",
    "Project_4_": "project-4-ai-sql-workflow-generator/specs",
    "Project_5_": "project-5-ai-validation-explainability-engine/specs",
}


def _resolve_runtime_file(filename: str, local_dir: Path) -> Path:
    """Resolve a P1-P5 runtime spec/schema/SI file in local or hosted repo layouts."""
    env_specs_root = os.environ.get("SPECS_ROOT", "").strip()
    candidates: list[Path] = []
    if env_specs_root:
        sr = Path(env_specs_root)
        candidates.append(sr / filename)
        for prefix, rel_dir in _HOSTED_SPEC_FOLDERS.items():
            if filename.startswith(prefix):
                candidates.append(sr / rel_dir / filename)
    # Local workspace layout
    candidates.append(local_dir / filename)
    # Hosted Portfolio 2 layout under repo root
    for prefix, rel_dir in _HOSTED_SPEC_FOLDERS.items():
        if filename.startswith(prefix):
            candidates.append(WORKSPACE_ROOT / rel_dir / filename)
    for path in candidates:
        if path.is_file():
            return path
    return local_dir / filename


def load_system_instruction(filename: str) -> str:
    """Load an active System Instruction from local or hosted project specs folder."""
    path = _resolve_runtime_file(filename, SI_DIR)
    if not path.is_file():
        raise FileNotFoundError(f"System Instruction not found: {path}")
    return path.read_text(encoding="utf-8")


def load_json_artifact(filename: str) -> dict[str, Any]:
    """Load an active JSON Blueprint or Schema from local or hosted project specs folder."""
    path = _resolve_runtime_file(filename, BLUEPRINTS_DIR)
    if not path.is_file():
        raise FileNotFoundError(f"Blueprint/Schema JSON not found: {path}")
    return json.loads(path.read_text(encoding="utf-8"))


def validate_against_schema(instance: dict[str, Any], schema_filename: str) -> list[str]:
    """Validate an instance dict against a Draft 2020-12 schema."""
    schema = load_json_artifact(schema_filename)
    validator = Draft202012Validator(schema)
    return [f"{list(err.path)}: {err.message}" for err in validator.iter_errors(instance)]
