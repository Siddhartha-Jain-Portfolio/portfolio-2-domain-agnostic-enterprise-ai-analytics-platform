"""Domain-agnostic enterprise dataset registry and folder resolver.

Reads ``APPROVED_DATASET_IDS`` from the environment and dynamically maps each
approved dataset ID (e.g. ``nova_retail``, ``sidra_bank``) to its matching
``02 Enterprise Documents (<Name>)`` folder without hardcoding business rules,
schemas, or enterprise-specific logic inside reusable workflow modules.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

_FOLDER_PATTERN = re.compile(r"^02 Enterprise Documents \((.+)\)$")
_HOSTED_SANDBOX_DIRNAME = "project-0-enterprise-analytics-sandbox"
_DEFAULT_APPROVED_IDS = ("nova_retail", "sidra_bank", "sidra_packaging")


@dataclass(frozen=True)
class EnterpriseProfile:
    """Resolved metadata for one approved enterprise dataset."""

    dataset_id: str
    display_name: str
    domain_folder: Optional[Path]


def _normalize_slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", (text or "").strip().lower()).strip("_")


def get_approved_dataset_ids(raw_env: Optional[str] = None) -> list[str]:
    """Parse ``APPROVED_DATASET_IDS`` (comma-separated) into an ordered, deduplicated list."""
    raw = os.environ.get("APPROVED_DATASET_IDS", "") if raw_env is None else raw_env
    items = [p.strip() for p in raw.split(",") if p.strip()]
    if not items:
        return list(_DEFAULT_APPROVED_IDS)
    seen: set[str] = set()
    result: list[str] = []
    for item in items:
        if item not in seen:
            seen.add(item)
            result.append(item)
    return result


def discover_enterprise_folders(workspace_root: Path) -> dict[str, tuple[str, Path]]:
    """Map normalized slug -> (display_name, folder_path) under local or hosted repo layout.

    Supports:
    1. Local layout: ``02 Enterprise Documents (<Name>)/`` directly under ``workspace_root``.
    2. Hosted Portfolio 2 layout: ``project-0-enterprise-analytics-sandbox/<slug>/``.
    3. Direct slug folders when ``ENTERPRISE_DOCS_ROOT`` points directly at the sandbox root.
    Enterprise Markdown and JSON documents are read directly from each enterprise folder root.
    """
    found: dict[str, tuple[str, Path]] = {}
    if not workspace_root.is_dir():
        return found

    # 1. Local layout (takes precedence when both exist in local dev)
    for child in sorted(workspace_root.iterdir()):
        if not child.is_dir():
            continue
        match = _FOLDER_PATTERN.match(child.name)
        if not match:
            continue
        display_name = match.group(1).strip()
        slug = _normalize_slug(display_name)
        if slug:
            found[slug] = (display_name, child)

    # 2. Hosted Portfolio 2 layout under project-0-enterprise-analytics-sandbox/
    sandbox_root = workspace_root / _HOSTED_SANDBOX_DIRNAME
    if sandbox_root.is_dir():
        for child in sorted(sandbox_root.iterdir()):
            if not child.is_dir() or child.name.startswith("."):
                continue
            slug = _normalize_slug(child.name)
            if slug and slug not in found:
                display_name = child.name.replace("_", " ").replace("-", " ").title()
                found[slug] = (display_name, child)

    # 3. Direct slug folders when caller points ENTERPRISE_DOCS_ROOT at the sandbox folder itself
    if not found:
        for child in sorted(workspace_root.iterdir()):
            if not child.is_dir() or child.name.startswith("."):
                continue
            if any(p.is_file() and p.suffix.lower() in {".md", ".json"} for p in child.iterdir()):
                slug = _normalize_slug(child.name)
                if slug and slug not in found:
                    display_name = child.name.replace("_", " ").replace("-", " ").title()
                    found[slug] = (display_name, child)
    return found


def resolve_enterprise_profile(
    dataset_id: str,
    workspace_root: Optional[Path] = None,
) -> EnterpriseProfile:
    """Resolve an enterprise dataset ID to its display name and documentation folder."""
    if workspace_root is not None:
        root = workspace_root
    else:
        env_root = os.environ.get("ENTERPRISE_DOCS_ROOT", "").strip()
        root = Path(env_root) if env_root else Path(__file__).resolve().parents[2]
    slug = _normalize_slug(dataset_id)
    folders = discover_enterprise_folders(root)
    if slug in folders:
        display_name, folder = folders[slug]
        return EnterpriseProfile(dataset_id=dataset_id, display_name=display_name, domain_folder=folder)
    fallback_name = dataset_id.replace("_", " ").title()
    return EnterpriseProfile(dataset_id=dataset_id, display_name=fallback_name, domain_folder=None)


def list_approved_enterprises(
    workspace_root: Optional[Path] = None,
    raw_env: Optional[str] = None,
) -> list[EnterpriseProfile]:
    """Return resolved ``EnterpriseProfile`` entries for all approved dataset IDs."""
    return [
        resolve_enterprise_profile(ds_id, workspace_root=workspace_root)
        for ds_id in get_approved_dataset_ids(raw_env=raw_env)
    ]
