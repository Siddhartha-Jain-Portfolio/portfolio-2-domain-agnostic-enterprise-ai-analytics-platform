"""Domain-agnostic Enterprise Knowledge Responder (Stage B, Stage 3 UX refined).

Answers enterprise-documentation questions strictly from retrieved Markdown and structured
JSON sources with full source traceability. Never executes BigQuery, never assigns P5/DQF/RV
or formal confidence statuses, and never invents missing definitions or benchmark values.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

from context.business_rule_retriever import retrieve_business_rules
from context.structured_knowledge import (
    _CONV_TRIGGER_KEYWORDS,
    _is_approved,
    _tokenize,
    format_relevant_conventions,
    format_relevant_schema_semantics,
    load_schema_semantics,
    load_structured_conventions,
)
from projects.domain_context import load_domain_context


@dataclass
class KnowledgeResponse:
    """Traceable enterprise knowledge answer (distinct from P5-validated analytical results)."""

    answer_markdown: str
    sources: list[str] = field(default_factory=list)
    limitations: list[str] = field(default_factory=list)
    used_llm: bool = False
    prompt_context: str = ""


_RULE_ID_PREFIX_RE = re.compile(r"^\s*(?:[A-Z]{2,6}-)+\d+[a-z]?\s*[—–-]+\s*")
_COMPANY_INTRO_RE = re.compile(
    r"\b("
    r"tell\s+me\s+about|explain\s+(the\s+|this\s+)?(company|business|enterprise)|"
    r"in\s+simple\s+(language|terms)|what\s+does\s+.+\s+do|"
    r"what\s+makes\s+.+(different|unique|special)|overview\s+of|"
    r"introduce\s+(the\s+|this\s+)?(company|business|enterprise)|"
    r"who\s+(is|are)\s+(the\s+|this\s+)?(company|business|enterprise)|"
    r"company\s+profile|business\s+model"
    r")\b",
    re.IGNORECASE,
)
_SCHEMA_QUERY_RE = re.compile(
    r"\b(table|tables|column|columns|field|fields|join|related|relationship|relationships|"
    r"connect|link|schema|allowed|status|statuses|enum|permitted|values|grain|row|record|benchmark|kpi|caveat)\b",
    re.IGNORECASE,
)


def _humanize_value(val: Any) -> str:
    """Convert structured JSON values into clean, natural business language (no raw braces/quotes)."""
    if isinstance(val, str):
        return val.strip()
    if isinstance(val, (int, float, bool)):
        return str(val)
    if isinstance(val, list):
        return ", ".join(str(x).strip() for x in val if x is not None and str(x).strip())
    if isinstance(val, dict):
        # Currency object
        if {"currency_name", "currency_code"}.issubset(val.keys()):
            sym = val.get("currency_symbol") or ""
            return f"{val['currency_name']} ({val['currency_code']}" + (f", {sym})" if sym else ")")
        # Timezone object
        if "timezone" in val and "abbreviation" in val:
            offset = f", {val['utc_offset']}" if val.get("utc_offset") else ""
            base = f"{val['abbreviation']} ({val['timezone']}{offset})"
            if val.get("physical_storage_timezone"):
                base += f" — stored as {val['physical_storage_timezone']} in database timestamps"
            return base
        # Fiscal calendar object
        if "calendar_type" in val:
            fy = f" ({val['fiscal_year_months']})" if val.get("fiscal_year_months") else ""
            parts = [f"{val['calendar_type']}{fy}"]
            periods = val.get("periods")
            if isinstance(periods, dict) and periods:
                p_str = ", ".join(f"{k}: {v}" for k, v in periods.items())
                parts.append(p_str)
            return "; ".join(parts)
        # Observation period object
        if "start_date" in val and "end_date" in val:
            dur = f" ({val['duration_years']} years)" if val.get("duration_years") else ""
            return f"{val['start_date']} to {val['end_date']}{dur}"
        # Generic dict fallback without JSON syntax
        pieces: list[str] = []
        for k, v in val.items():
            label = str(k).replace("_", " ").strip().capitalize()
            pieces.append(f"{label}: {_humanize_value(v)}")
        return "; ".join(pieces)
    return str(val)


def _select_human_convention_bullets(conventions_data: Optional[dict[str, Any]], query: str) -> list[str]:
    """Select approved conventions relevant to ``query`` and render as clean business bullets."""
    if not isinstance(conventions_data, dict):
        return []
    items = conventions_data.get("conventions")
    if not isinstance(items, list):
        return []

    q_tokens = _tokenize(query)
    bullets: list[str] = []
    for item in items:
        if not isinstance(item, dict) or not _is_approved(item):
            continue
        cid = str(item.get("convention_id") or "")
        name = str(item.get("name") or "").strip()
        desc = str(item.get("description") or "").strip()
        hay = f"{cid} {name} {desc}".lower()
        name_tokens = _tokenize(name)
        matched = bool(q_tokens & name_tokens)
        if not matched:
            for category, triggers in _CONV_TRIGGER_KEYWORDS.items():
                if category in hay and (q_tokens & triggers):
                    matched = True
                    break
        if not matched:
            continue
        val_human = _humanize_value(item.get("value"))
        # Prefer concise value; add description only when value is a short code token (e.g. CONVERSION_ONLY_MTO)
        if val_human and "_" in val_human and val_human.upper() == val_human and desc:
            bullets.append(f"- **{name}:** {desc}")
        elif val_human:
            bullets.append(f"- **{name}:** {val_human}")
        elif desc:
            bullets.append(f"- **{name}:** {desc}")
    return bullets


def _select_human_schema_bullets(semantics_data: Optional[dict[str, Any]], query: str) -> list[str]:
    """Render matching tables/relationships as plain-English bullets (no PK/enforced=False jargon)."""
    if not isinstance(semantics_data, dict):
        return []
    tables_raw = semantics_data.get("tables")
    table_map: dict[str, dict[str, Any]] = {}
    if isinstance(tables_raw, dict):
        table_map = {k: v for k, v in tables_raw.items() if isinstance(v, dict)}
    elif isinstance(tables_raw, list):
        for entry in tables_raw:
            if isinstance(entry, dict) and entry.get("table_name"):
                table_map[str(entry["table_name"])] = entry
    if not table_map:
        return []

    q_low = (query or "").lower()
    q_tokens = _tokenize(query)
    selected: list[str] = []
    for tname, meta in table_map.items():
        t_low = tname.lower()
        t_sing = t_low[:-1] if t_low.endswith("s") else t_low
        t_words = _tokenize(t_low.replace("_", " "))
        if t_low in q_low or (len(t_sing) >= 4 and t_sing in q_low) or bool(q_tokens & t_words):
            selected.append(tname)

    if not selected:
        return []

    bullets: list[str] = []
    for tname in selected[:5]:
        meta = table_map[tname]
        desc = str(meta.get("description") or meta.get("grain") or "").strip()
        if desc:
            bullets.append(f"- **{tname}:** {desc}")
        enums = meta.get("allowed_enums")
        if isinstance(enums, dict) and any(k in q_low for k in ("allowed", "status", "values", "permitted", "enum", "type")):
            for ek, evals in enums.items():
                if isinstance(evals, list):
                    bullets.append(f"  - *{ek.replace('_', ' ')}:* {', '.join(str(v) for v in evals)}")

    selected_set = set(selected)
    if any(k in q_low for k in ("related", "relationship", "join", "connect", "link")):
        rels = semantics_data.get("relationships") if isinstance(semantics_data.get("relationships"), list) else semantics_data.get("joins")
        if isinstance(rels, list):
            rel_added = 0
            for r in rels:
                if not isinstance(r, dict):
                    continue
                ct = str(r.get("child_table") or r.get("from_table") or "")
                pt = str(r.get("parent_table") or r.get("to_table") or "")
                fk = str(r.get("foreign_key") or r.get("from_column") or "")
                if ct in selected_set and pt in selected_set:
                    bullets.append(f"- **{ct}** connects to **{pt}** via `{fk}`.")
                    rel_added += 1
                    if rel_added >= 6:
                        break
    return bullets


def _clean_markdown_prose_bullets(md_text: str, *, max_items: int = 4) -> list[str]:
    """Turn retrieved Markdown chunks into clean, short business lines without mid-word cutoffs."""
    if not md_text or md_text.strip() == "Domain Context: unknown":
        return []
    lines: list[str] = []
    seen: set[str] = set()
    for raw in md_text.splitlines():
        s = raw.strip()
        if not s or s.startswith(("```", "|", "---", "### ", "## ", "# ", "[SOURCE")):
            continue
        if s.startswith(("**Version:", "**Status:", "**Document ID:")):
            continue
        s = re.sub(r"^[-*]\s+", "", s)
        s = _RULE_ID_PREFIX_RE.sub("", s).strip()
        # Strip inline markdown doc references like (source: Nova_Retail_...)
        s = re.sub(r"\s*\(source:\s*[^)]+\)", "", s, flags=re.IGNORECASE).strip()
        if len(s) < 20 or len(s) > 260:
            if len(s) > 260:
                cut = s.rfind(". ", 0, 240)
                s = (s[: cut + 1] if cut > 60 else s[:240].rsplit(" ", 1)[0] + ".").strip()
            else:
                continue
        norm = s.lower()
        if norm in seen:
            continue
        seen.add(norm)
        lines.append(f"- {s}")
        if len(lines) >= max_items:
            break
    return lines


def _build_company_intro_from_profile(folder: Path, domain_name: str) -> Optional[tuple[str, str]]:
    """Build a crisp, natural business introduction directly from ``*_Company_Profile.md``."""
    matches = sorted(p for p in folder.glob("*Company_Profile.md") if p.is_file())
    if not matches:
        return None
    profile_path = matches[0]
    raw_text = profile_path.read_text(encoding="utf-8", errors="ignore")

    paragraphs: list[str] = []
    attr_bullets: list[str] = []
    in_first_section = False
    for raw in raw_text.splitlines():
        s = raw.strip()
        if s.startswith("## "):
            if paragraphs:
                break
            in_first_section = True
            continue
        if not s or s.startswith(("#", "---", "```", ">")):
            continue
        if s.startswith(("**Version:", "**Status:", "**Document ID:", "**Observation Period:", "**Target Dataset ID:")):
            continue
        if s.startswith("|"):
            # Extract clean key/value rows from identity table (skip header & separator)
            cells = [c.strip() for c in s.strip("|").split("|")]
            if len(cells) == 2 and cells[0] and cells[1] and not set(cells[0]) <= {"-", ":"} and cells[0].lower() not in ("attribute", "business attribute", "definition"):
                attr_bullets.append(f"- **{re.sub(r'[*`]', '', cells[0])}:** {re.sub(r'[*`]', '', cells[1])}")
            continue
        if in_first_section or not paragraphs:
            clean = re.sub(r"\*\*([^*]+)\*\*", r"\1", s)
            clean = re.sub(r"`([^`]+)`", r"\1", clean).strip()
            if clean.startswith(("- ", "* ")):
                attr_bullets.append(clean)
            elif len(clean) >= 25:
                paragraphs.append(clean)
        if len(paragraphs) >= 2 and len(attr_bullets) >= 5:
            break

    if not paragraphs and not attr_bullets:
        return None

    parts = [f"**About {domain_name}**"]
    if paragraphs:
        parts.append(" ".join(paragraphs[:2]))
    if attr_bullets:
        parts.append("\n".join(attr_bullets[:6]))
    parts.append("\n*(Answered from the approved company profile — no BigQuery query was run.)*")
    return "\n\n".join(parts), profile_path.name


def _build_offline_business_guidance(
    domain_name: str,
    question: str,
    conventions_data: Optional[dict[str, Any]],
    semantics_data: Optional[dict[str, Any]],
    md_text: str,
    limitations: list[str],
) -> str:
    """Build a clean, readable business-language answer with zero raw JSON or internal IDs."""
    heading_topic = "Business Information"
    q_low = (question or "").lower()
    if any(w in q_low for w in ("currency", "timezone", "fiscal", "calendar", "reporting")):
        heading_topic = "Reporting Information"
    elif any(w in q_low for w in ("related", "relationship", "join", "connect", "table", "schema")):
        heading_topic = "Data Overview"
    elif any(w in q_low for w in ("benchmark", "kpi", "caveat")):
        heading_topic = "Documented KPIs & Caveats"

    conv_bullets = _select_human_convention_bullets(conventions_data, question)
    wants_schema = bool(_SCHEMA_QUERY_RE.search(question or ""))
    sem_bullets = _select_human_schema_bullets(semantics_data, question) if wants_schema else []

    parts = [f"**{domain_name} — {heading_topic}**"]

    if conv_bullets:
        parts.append("\n".join(conv_bullets))
    if sem_bullets:
        if conv_bullets:
            parts.append("")
        parts.append("\n".join(sem_bullets))

    # Only include prose excerpts if structured conventions/schema didn't already answer cleanly
    if not conv_bullets and not sem_bullets:
        prose_bullets = _clean_markdown_prose_bullets(md_text, max_items=5)
        if prose_bullets:
            parts.append("\n".join(prose_bullets))

    parts.append("\n*(Answered from approved enterprise documentation — no BigQuery query was run.)*")
    clean_notes = [
        lim for lim in limitations
        if lim
        and "no matching enterprise documentation" not in lim.lower()
        and "context budget" not in lim.lower()
        and ".md" not in lim.lower()
    ]
    if clean_notes:
        parts.append("\n**Notes:** " + " · ".join(clean_notes[:2]))
    return "\n\n".join(parts)


def answer_enterprise_knowledge_question(
    question: str,
    domain_folder: Optional[Path | str],
    *,
    domain_name: Optional[str] = None,
    llm_client: Any = None,
    max_chars: int = 4000,
) -> KnowledgeResponse:
    """Retrieve traceable enterprise knowledge and optionally synthesize 1 grounded LLM answer."""
    if not domain_folder:
        return KnowledgeResponse(
            answer_markdown=(
                "No enterprise documentation folder is configured, so I cannot answer this "
                "from approved sources. (No BigQuery query was executed.)"
            ),
            limitations=["Enterprise documentation folder unavailable."],
        )

    folder = Path(domain_folder)
    if not folder.is_dir():
        return KnowledgeResponse(
            answer_markdown=(
                f"Enterprise documentation folder `{folder.name}` could not be found. "
                "I cannot invent definitions or benchmark values. (No BigQuery query was executed.)"
            ),
            limitations=["Enterprise documentation folder not found."],
        )

    eff_name = domain_name or folder.name
    # General company-introduction questions always prioritise the enterprise's Company_Profile.md
    if _COMPANY_INTRO_RE.search(question or ""):
        intro_hit = _build_company_intro_from_profile(folder, eff_name)
        if intro_hit is not None:
            intro_md, intro_source = intro_hit
            return KnowledgeResponse(
                answer_markdown=intro_md,
                sources=[intro_source],
                limitations=[],
                used_llm=False,
                prompt_context=intro_md,
            )

    bundle = load_domain_context(folder, domain_name=eff_name)
    pkg = retrieve_business_rules(question, bundle, max_chars=max_chars)
    conventions_data = load_structured_conventions(folder)
    semantics_data = load_schema_semantics(folder)
    conv_text = format_relevant_conventions(conventions_data, question, max_chars=900)
    sem_text = format_relevant_schema_semantics(semantics_data, question, stage="P4", max_chars=1200)

    sources: list[str] = []
    for sec in pkg.selected_sections:
        if sec not in sources:
            sources.append(sec)
    if conv_text:
        conv_matches = sorted((folder / "structured").glob("*enterprise_conventions.json")) if (folder / "structured").is_dir() else []
        sources.append(f"structured/{conv_matches[0].name}" if conv_matches else "structured/enterprise_conventions.json")
    if sem_text:
        sem_matches = sorted((folder / "structured").glob("*schema_semantics.json")) if (folder / "structured").is_dir() else []
        sources.append(f"structured/{sem_matches[0].name}" if sem_matches else "structured/schema_semantics.json")

    limitations = list(pkg.limitations)
    if not pkg.selected_chunks and not conv_text and not sem_text:
        limitations.append("No matching enterprise documentation sections found for this question.")
        return KnowledgeResponse(
            answer_markdown=(
                "I could not find supporting enterprise documentation for this question. "
                "I will not invent business rules, KPI definitions, or benchmark values."
            ),
            sources=[],
            limitations=limitations,
        )

    context_blocks = [b for b in (conv_text, sem_text, pkg.prompt_text) if b and b.strip()]
    combined_ctx = "\n\n".join(context_blocks)

    if llm_client is not None:
        sys_prompt = (
            "You are an enterprise documentation assistant. Answer ONLY using the provided "
            "enterprise context excerpts. Write in clear, simple business language without raw JSON "
            "or internal rule codes. Do NOT invent business rules, KPI definitions, benchmark values, "
            "or validation tolerances. Explicitly disclose missing, conflicting, or pending information. "
            "Do NOT claim P5/DQF/RV validation or live database execution. "
            "Return a JSON object with exact keys 'answer_markdown' (string) and 'limitations' (list of strings)."
        )
        usr_prompt = f"QUESTION: {question}\n\nENTERPRISE_CONTEXT:\n{combined_ctx}"
        try:
            resp = llm_client.generate_json(sys_prompt, usr_prompt)
            if isinstance(resp, dict) and isinstance(resp.get("answer_markdown"), str) and resp["answer_markdown"].strip():
                llm_lims = [str(x) for x in resp.get("limitations", []) if str(x).strip()] if isinstance(resp.get("limitations"), list) else []
                merged_lims = list(dict.fromkeys(limitations + llm_lims))
                answer = resp["answer_markdown"].strip()
                if sources:
                    answer += "\n\n**Sources:** " + "; ".join(sources[:6])
                return KnowledgeResponse(
                    answer_markdown=answer,
                    sources=sources,
                    limitations=merged_lims,
                    used_llm=True,
                    prompt_context=combined_ctx,
                )
        except Exception as exc:  # noqa: BLE001
            limitations.append("Live summary is temporarily unavailable; showing documented information instead.")

    return KnowledgeResponse(
        answer_markdown=_build_offline_business_guidance(
            eff_name,
            question,
            conventions_data,
            semantics_data,
            pkg.prompt_text,
            limitations,
        ),
        sources=sources,
        limitations=limitations,
        used_llm=False,
        prompt_context=combined_ctx,
    )
