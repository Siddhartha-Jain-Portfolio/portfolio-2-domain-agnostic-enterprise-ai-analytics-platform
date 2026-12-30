"""Domain-agnostic loader and selector for structured enterprise knowledge JSON files.

Reads optional ``structured/enterprise_conventions.json`` and ``structured/schema_semantics.json``
without hardcoding any enterprise names, currencies, timezones, tables, or enum values.
Makes zero LLM calls and never treats pending/unresolved definitions as confirmed.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Optional

_TOKEN_RE = re.compile(r"[a-z0-9_]+")
_PENDING_STATUS_TOKENS = ("PENDING", "UNRESOLVED", "DRAFT")

_CONV_TRIGGER_KEYWORDS: dict[str, set[str]] = {
    "currency": {"currency", "revenue", "sales", "amount", "price", "cost", "value", "refund", "discount", "aov", "margin", "profit", "spend", "monetary"},
    "timezone": {"date", "day", "month", "quarter", "year", "h1", "h2", "q1", "q2", "q3", "q4", "period", "time", "timestamp", "timezone", "daily", "monthly", "weekly", "yesterday", "today", "between", "during"},
    "calendar": {"quarter", "year", "fiscal", "calendar", "h1", "h2", "q1", "q2", "q3", "q4", "annual", "monthly"},
    "rollup": {"rate", "ratio", "margin", "percent", "percentage", "average", "avg", "aov", "compliance", "share", "roll", "overall"},
}


def _safe_load_json(path: Path) -> Optional[dict[str, Any]]:
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _find_structured_json(domain_folder: Path, suffix: str) -> Optional[Path]:
    """Locate ``structured/<suffix>`` or enterprise-prefixed ``structured/*_<suffix>``."""
    sdir = domain_folder / "structured"
    if not sdir.is_dir():
        return None
    direct = sdir / suffix
    if direct.is_file():
        return direct
    matches = sorted(p for p in sdir.glob(f"*_{suffix}") if p.is_file())
    return matches[0] if matches else None


def load_structured_conventions(domain_folder: Optional[Path | str]) -> Optional[dict[str, Any]]:
    """Load optional ``structured/[<enterprise>_]enterprise_conventions.json`` safely."""
    if not domain_folder:
        return None
    p = _find_structured_json(Path(domain_folder), "enterprise_conventions.json")
    return _safe_load_json(p) if p is not None else None


def load_schema_semantics(domain_folder: Optional[Path | str]) -> Optional[dict[str, Any]]:
    """Load optional ``structured/[<enterprise>_]schema_semantics.json`` safely."""
    if not domain_folder:
        return None
    p = _find_structured_json(Path(domain_folder), "schema_semantics.json")
    return _safe_load_json(p) if p is not None else None


def _is_approved(item: dict[str, Any]) -> bool:
    status = str(item.get("owner_approval_status") or "").upper()
    if any(tok in status for tok in _PENDING_STATUS_TOKENS):
        return False
    return item.get("value") is not None


def _tokenize(text: str) -> set[str]:
    return {t for t in _TOKEN_RE.findall((text or "").lower()) if len(t) >= 2}


def format_relevant_conventions(
    conventions_data: Optional[dict[str, Any]],
    query: str,
    *,
    max_chars: int = 800,
) -> str:
    """Return a compact, bounded block of approved conventions relevant to ``query``."""
    if not isinstance(conventions_data, dict) or max_chars <= 0:
        return ""
    items = conventions_data.get("conventions")
    if not isinstance(items, list):
        return ""

    q_tokens = _tokenize(query)
    selected_lines: list[str] = []
    for item in items:
        if not isinstance(item, dict) or not _is_approved(item):
            continue
        cid = str(item.get("convention_id") or "")
        name = str(item.get("name") or "")
        hay = f"{cid} {name} {item.get('description') or ''}".lower()
        name_tokens = _tokenize(name)

        matched = bool(q_tokens & name_tokens)
        if not matched:
            for category, triggers in _CONV_TRIGGER_KEYWORDS.items():
                if category in hay and (q_tokens & triggers):
                    matched = True
                    break
        if not matched:
            continue

        val = item.get("value")
        val_str = json.dumps(val, ensure_ascii=False) if isinstance(val, (dict, list)) else str(val)
        src = str(item.get("source_doc") or "")
        selected_lines.append(f"- [{cid}] {name}: {val_str} (source: {src})")

    if not selected_lines:
        return ""
    header = "STRUCTURED_ENTERPRISE_CONVENTIONS (approved only):"
    out = header + "\n" + "\n".join(selected_lines)
    return out[:max_chars] if len(out) > max_chars else out


def format_relevant_schema_semantics(
    semantics_data: Optional[dict[str, Any]],
    query: str,
    *,
    stage: str = "P4",
    max_chars: int = 1200,
) -> str:
    """Return a compact, bounded block of schema semantics relevant to ``query`` and ``stage``."""
    if not isinstance(semantics_data, dict) or max_chars <= 0:
        return ""
    tables = semantics_data.get("tables")
    if not isinstance(tables, dict) or not tables:
        return ""

    q_low = (query or "").lower()
    q_tokens = _tokenize(query)
    selected_tables: list[str] = []
    for tname, meta in tables.items():
        if not isinstance(meta, dict):
            continue
        t_low = tname.lower()
        t_sing = t_low[:-1] if t_low.endswith("s") else t_low
        t_words = _tokenize(t_low.replace("_", " "))
        enum_tokens: set[str] = set()
        enums = meta.get("allowed_enums")
        if isinstance(enums, dict):
            for col_name, vals in enums.items():
                enum_tokens.update(_tokenize(col_name.replace("_", " ")))
                if isinstance(vals, list):
                    for v in vals:
                        enum_tokens.update(_tokenize(str(v)))
        if (
            t_low in q_low
            or (len(t_sing) >= 4 and t_sing in q_low)
            or bool(q_tokens & t_words)
            or bool(q_tokens & enum_tokens)
        ):
            selected_tables.append(tname)

    if not selected_tables:
        return ""

    lines: list[str] = []
    if stage.upper() in ("P1", "P3"):
        lines.append("SCHEMA_SEMANTICS_SUMMARY (physical columns remain governed by live metadata):")
        for tname in selected_tables:
            meta = tables[tname]
            snap = "SNAPSHOT (current state only)" if meta.get("is_snapshot") else meta.get("entity_class", "Table")
            lines.append(f"- {tname} [{snap}]: grain = {meta.get('grain', 'unspecified')}")
        out = "\n".join(lines)
        return out[:max_chars] if len(out) > max_chars else out

    # P4: prioritise compact table core + direct JOIN_RELATIONSHIPS BEFORE verbose notes
    header = "SCHEMA_SEMANTICS (complements live SCHEMA_COLUMNS; declared DB constraints are NOT enforced unless stated):"
    selected_set = set(selected_tables)
    core_lines: list[str] = []
    note_lines: list[str] = []
    for tname in selected_tables:
        meta = tables[tname]
        snap = "SNAPSHOT (current state only)" if meta.get("is_snapshot") else meta.get("entity_class", "Table")
        pk = meta.get("primary_key")
        pk_str = f"PK={pk['column']} (enforced={pk.get('enforced_by_db', False)})" if isinstance(pk, dict) else "PK=none"
        entry = f"- {tname} [{snap}, {pk_str}]: grain={meta.get('grain', 'unspecified')}"
        enums = meta.get("allowed_enums")
        if isinstance(enums, dict) and enums:
            enum_str = "; ".join(f"{k}={v}" for k, v in enums.items())
            entry += f"\n  enums: {enum_str}"
        core_lines.append(entry)
        if meta.get("notes"):
            note_lines.append(f"  note ({tname}): {meta['notes']}")

    direct_rels: list[str] = []
    adjacent_rels: list[str] = []
    rels = semantics_data.get("relationships")
    if isinstance(rels, list):
        for rel in rels:
            if not isinstance(rel, dict):
                continue
            ct = rel.get("child_table")
            pt = rel.get("parent_table")
            line = f"  {ct}.{rel.get('foreign_key')} -> {pt}.{rel.get('parent_pk')} ({rel.get('cardinality', 'N:1')}, enforced={rel.get('enforced_by_db', False)})"
            if ct in selected_set and pt in selected_set:
                direct_rels.append(line)
            elif ct in selected_set or pt in selected_set:
                adjacent_rels.append(line)

    out_parts: list[str] = [header]
    used = len(header)
    omitted_items: list[str] = []

    for cl in core_lines:
        if used + len(cl) + 1 <= max_chars:
            out_parts.append(cl)
            used += len(cl) + 1
        else:
            omitted_items.append("table_defs")

    ordered_rels = direct_rels + ([] if direct_rels else adjacent_rels)
    if ordered_rels:
        rel_header = "JOIN_RELATIONSHIPS:"
        if used + len(rel_header) + 1 <= max_chars:
            rel_added: list[str] = []
            temp_used = used + len(rel_header) + 1
            for rl in ordered_rels:
                if temp_used + len(rl) + 1 <= max_chars:
                    rel_added.append(rl)
                    temp_used += len(rl) + 1
                else:
                    omitted_items.append("join_relationships")
                    break
            if rel_added:
                out_parts.append(rel_header + "\n" + "\n".join(rel_added))
                used = temp_used
        else:
            omitted_items.append("join_relationships")

    for nl in note_lines:
        if used + len(nl) + 1 <= max_chars:
            out_parts.append(nl)
            used += len(nl) + 1
        else:
            omitted_items.append("table_notes")
            break

    if omitted_items:
        uniq = ", ".join(dict.fromkeys(omitted_items))
        note = f"  omitted_for_budget: {uniq}"
        if used + len(note) + 1 <= max_chars:
            out_parts.append(note)

    out = "\n".join(out_parts)
    return out[:max_chars] if len(out) > max_chars else out
