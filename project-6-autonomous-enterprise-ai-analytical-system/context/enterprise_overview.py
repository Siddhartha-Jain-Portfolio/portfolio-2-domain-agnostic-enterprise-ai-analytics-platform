"""Dynamic, documentation-backed enterprise overview builder.

Extracts concise company overview, database table summaries, and analytical
focus areas directly from each enterprise's own Markdown documentation and
structured ``schema_semantics.json`` — avoiding hardcoded business descriptions
inside ``app.py``.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

from context.structured_knowledge import load_schema_semantics


@dataclass(frozen=True)
class EnterpriseOverview:
    """Structured overview shown in the Streamlit 'Understanding the Enterprise' panel."""

    display_name: str
    company_summary: str
    metadata_lines: list[str] = field(default_factory=list)
    table_summaries: list[str] = field(default_factory=list)
    analysis_areas: list[str] = field(default_factory=list)
    table_details: list[dict[str, Any]] = field(default_factory=list)
    relationships: list[dict[str, Any]] = field(default_factory=list)


def _find_doc(domain_folder: Path, suffix: str) -> Optional[Path]:
    matches = sorted(p for p in domain_folder.glob(f"*{suffix}") if p.is_file())
    return matches[0] if matches else None


def _extract_company_overview_and_metadata(domain_folder: Path, display_name: str) -> tuple[str, list[str]]:
    profile_path = _find_doc(domain_folder, "Company_Profile.md")
    if profile_path is None:
        return f"Enterprise dataset for {display_name}.", []
    text = profile_path.read_text(encoding="utf-8", errors="ignore")
    lines: list[str] = []
    meta_lines: list[str] = []
    _header_skip = ("version:", "status:", "date:", "author:", "document", "last updated:", "owner:", "enterprise:", "baseline:")
    _display_meta = ("observation period:", "target dataset id:")
    for raw in text.splitlines():
        s = raw.strip()
        if not s or s.startswith("#") or s.startswith("|") or s.startswith("---") or s.startswith(">"):
            if lines:
                break
            continue
        plain = re.sub(r"\*\*([^*]+)\*\*", r"\1", s).strip()
        low = plain.lower()
        if low.startswith(_display_meta):
            meta_lines.append(plain)
            continue
        if low.startswith(_header_skip):
            continue
        lines.append(plain)
        if len(" ".join(lines)) >= 320:
            break
    summary = " ".join(lines).strip()
    return (summary or f"Enterprise dataset for {display_name}."), meta_lines


def _extract_table_summaries(domain_folder: Path) -> list[str]:
    details, _ = _extract_table_details_and_relationships(domain_folder)
    items: list[str] = []
    for d in details:
        tname = str(d.get("table_name") or "").strip()
        desc = str(d.get("description") or d.get("grain") or "").strip()
        items.append(f"**{tname}**: {desc}" if desc else f"**{tname}**")
    return items


def _extract_table_details_and_relationships(domain_folder: Path) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Return normalized table metadata dicts & join list from schema_semantics.json."""
    sem = load_schema_semantics(domain_folder)
    if not isinstance(sem, dict):
        return [], []
    tables = sem.get("tables")
    details: list[dict[str, Any]] = []

    def _normalize_entry(tname: str, tinfo: dict[str, Any]) -> dict[str, Any]:
        pk_raw = tinfo.get("primary_key")
        if isinstance(pk_raw, dict):
            pk_str = str(pk_raw.get("column") or "None")
        elif isinstance(pk_raw, str):
            pk_str = pk_raw
        else:
            pk_str = "None"
        return {
            "table_name": tname,
            "entity_class": str(tinfo.get("entity_class") or "").strip(),
            "business_category": str(tinfo.get("business_category") or "").strip(),
            "business_purpose": str(tinfo.get("business_purpose") or "").strip(),
            "business_caveats": list(tinfo.get("business_caveats") or []) if isinstance(tinfo.get("business_caveats"), list) else [],
            "description": str(tinfo.get("description") or tinfo.get("grain") or "").strip(),
            "grain": str(tinfo.get("grain") or "").strip(),
            "is_snapshot": bool(tinfo.get("is_snapshot", False)),
            "primary_key": pk_str,
            "key_columns": dict(tinfo.get("key_columns") or {}) if isinstance(tinfo.get("key_columns"), dict) else {},
            "allowed_enums": dict(tinfo.get("allowed_enums") or {}) if isinstance(tinfo.get("allowed_enums"), dict) else {},
            "logical_constraints": list(tinfo.get("logical_constraints") or []) if isinstance(tinfo.get("logical_constraints"), list) else [],
            "aggregatable_fields": list(tinfo.get("aggregatable_fields") or []) if isinstance(tinfo.get("aggregatable_fields"), list) else [],
            "special_treatment_fields": list(tinfo.get("special_treatment_fields") or []) if isinstance(tinfo.get("special_treatment_fields"), list) else [],
            "notes": str(tinfo.get("notes") or "").strip(),
        }

    if isinstance(tables, dict):
        for tname, tinfo in sorted(tables.items()):
            if isinstance(tinfo, dict):
                details.append(_normalize_entry(tname, tinfo))
    elif isinstance(tables, list):
        for tinfo in tables:
            if not isinstance(tinfo, dict):
                continue
            tname = str(tinfo.get("table_name") or tinfo.get("name") or "").strip()
            if not tname:
                continue
            details.append(_normalize_entry(tname, tinfo))

    raw_rels = sem.get("relationships") if isinstance(sem.get("relationships"), list) else sem.get("joins")
    relationships: list[dict[str, Any]] = []
    if isinstance(raw_rels, list):
        for r in raw_rels:
            if not isinstance(r, dict):
                continue
            from_t = str(r.get("child_table") or r.get("from_table") or "").strip()
            from_c = str(r.get("foreign_key") or r.get("from_column") or "").strip()
            to_t = str(r.get("parent_table") or r.get("to_table") or "").strip()
            to_c = str(r.get("parent_pk") or r.get("to_column") or "").strip()
            if from_t and to_t:
                relationships.append(
                    {
                        "from_table": from_t,
                        "from_column": from_c,
                        "to_table": to_t,
                        "to_column": to_c,
                        "cardinality": str(r.get("cardinality") or "N:1"),
                    }
                )
    return details, relationships


def _extract_analysis_areas(domain_folder: Path) -> list[str]:
    kpi_path = _find_doc(domain_folder, "KPI_Framework.md")
    if kpi_path is None:
        return []
    text = kpi_path.read_text(encoding="utf-8", errors="ignore")
    areas: list[str] = []
    seen: set[str] = set()
    for raw in text.splitlines():
        s = raw.strip()
        if s.startswith("## ") or s.startswith("### "):
            heading = re.sub(r"^#+\s*", "", s)
            heading = re.sub(r"^\d+(\.\d+)*\.?\s*", "", heading).strip()
            low = heading.lower()
            if any(
                skip in low
                for skip in (
                    "overview",
                    "purpose",
                    "governance",
                    "revision",
                    "version",
                    "notes",
                    "summary",
                    "appendix",
                    "change log",
                    "business question",
                    "formula",
                    "numerator",
                    "denominator",
                    "measurement",
                    "definition",
                    "source information",
                    "source fields",
                    "stakeholder use",
                    "interpretation",
                )
            ) or re.match(r"^kpi-[a-z]+-\d+", low):
                continue
            if heading and low not in seen:
                seen.add(low)
                areas.append(heading)
        if len(areas) >= 8:
            break
    return areas


def build_enterprise_overview(domain_folder: Optional[Path], display_name: str) -> EnterpriseOverview:
    """Build a concise ``EnterpriseOverview`` from the enterprise's own documents."""
    if domain_folder is None or not domain_folder.is_dir():
        return EnterpriseOverview(
            display_name=display_name,
            company_summary=f"Enterprise dataset for {display_name}. No local documentation folder found.",
        )
    summary, meta_lines = _extract_company_overview_and_metadata(domain_folder, display_name)
    details, relationships = _extract_table_details_and_relationships(domain_folder)
    summaries = [
        f"**{d['table_name']}**: {d['description']}" if d["description"] else f"**{d['table_name']}**"
        for d in details
    ]
    return EnterpriseOverview(
        display_name=display_name,
        company_summary=summary,
        metadata_lines=meta_lines,
        table_summaries=summaries,
        analysis_areas=_extract_analysis_areas(domain_folder),
        table_details=details,
        relationships=relationships,
    )
