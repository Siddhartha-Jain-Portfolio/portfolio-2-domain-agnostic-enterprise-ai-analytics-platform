"""Domain-agnostic Enterprise Business Rule Retrieval (Stage A).

Indexes Markdown sections from any enterprise's DomainContextBundle, preserves mandatory
rules and reporting conventions without blind prefix truncation, retains full source
traceability, and reports omissions explicitly. Zero hardcoded enterprise definitions.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

_HEADING_RE = re.compile(r"^(#{1,4})\s+(.+?)\s*$")
_RULE_ID_RE = re.compile(r"\b([A-Z]{2,6}-[A-Z0-9]{2,8}(?:-\d{2,4})?)\b")
_TOKEN_RE = re.compile(r"[a-z0-9_]+")

_STOPWORDS = {
    "the", "and", "for", "that", "this", "with", "from", "what", "when", "where",
    "which", "were", "was", "are", "how", "did", "does", "during", "each", "all",
    "into", "about", "your", "have", "has", "been", "not", "can", "will", "first",
    "half", "total",
}

_GENERIC_SYNONYMS: dict[str, set[str]] = {
    "revenue": {"sales", "amount", "net", "gross", "total", "line", "income", "value"},
    "sales": {"revenue", "amount", "net", "gross", "order", "orders", "line", "value"},
    "order": {"orders", "fulfilled", "status", "transaction", "purchase"},
    "orders": {"order", "fulfilled", "status", "transaction", "purchase"},
    "region": {"regional", "store", "stores", "location", "territory", "zone"},
    "category": {"categories", "product", "products", "item", "items", "segment"},
    "product": {"products", "item", "items", "sku", "category"},
    "customer": {"customers", "client", "clients", "buyer", "buyers", "account"},
    "date": {"timestamp", "timezone", "period", "quarter", "month", "year", "fiscal"},
    "discount": {"discounts", "promo", "promotional", "markdown"},
    "return": {"returns", "refund", "refunds", "returned"},
    "profit": {"margin", "cost", "cogs", "net"},
    "benchmark": {"benchmarks", "ground", "truth", "reference", "expected", "metrics", "validation"},
    "benchmarks": {"benchmark", "ground", "truth", "reference", "expected", "metrics", "validation"},
    "reference": {"benchmark", "benchmarks", "ground", "truth", "expected"},
    "expected": {"benchmark", "benchmarks", "ground", "truth", "reference"},
    "ground": {"truth", "benchmark", "benchmarks", "reference"},
    "truth": {"ground", "benchmark", "benchmarks", "reference"},
}

_CONVENTION_HINT_RE = re.compile(
    r"(reporting\s+convention|business\s+timezone|reporting\s+currency|fiscal\s+calendar|\bcurrency\b|\btimezone\b)",
    re.IGNORECASE,
)
_MANDATORY_HINT_RE = re.compile(
    r"(\bmandatory\b|\bauthoritative\b|\bcanonical\b|\bonly\s+completed\b|\bdo\s+not\s+exclude\b)",
    re.IGNORECASE,
)
_PRIORITY_DOC_RE = re.compile(r"(kpi|rule|dict|schema|policy|standard)", re.IGNORECASE)


@dataclass
class RuleChunk:
    """Single traceable section extracted from an enterprise document."""

    doc_name: str
    section_title: str
    text: str
    rule_id: Optional[str] = None
    is_convention: bool = False
    is_mandatory: bool = False
    score: float = 0.0
    concepts: list[str] = field(default_factory=list)


@dataclass
class BusinessRuleContextPackage:
    """Traceable, bounded business-context package produced by retrieval."""

    query: str
    domain_name: str
    conventions_text: str
    selected_chunks: list[RuleChunk] = field(default_factory=list)
    mandatory_refs: list[str] = field(default_factory=list)
    selected_sections: list[str] = field(default_factory=list)
    omitted_chunk_count: int = 0
    omitted_mandatory_refs: list[str] = field(default_factory=list)
    retrieval_complete: bool = True
    prompt_text: str = ""
    limitations: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "domain_name": self.domain_name,
            "mandatory_refs": list(self.mandatory_refs),
            "selected_sections": list(self.selected_sections),
            "omitted_chunk_count": self.omitted_chunk_count,
            "omitted_mandatory_refs": list(self.omitted_mandatory_refs),
            "retrieval_complete": self.retrieval_complete,
            "limitations": list(self.limitations),
            "chunks": [
                {
                    "doc_name": c.doc_name,
                    "section_title": c.section_title,
                    "rule_id": c.rule_id,
                    "is_convention": c.is_convention,
                    "is_mandatory": c.is_mandatory,
                    "score": round(c.score, 2),
                }
                for c in self.selected_chunks
            ],
        }


def _tokenize(text: str) -> set[str]:
    return {
        tok
        for tok in _TOKEN_RE.findall((text or "").lower())
        if len(tok) >= 3 and tok not in _STOPWORDS
    }


def _expand_query_tokens(query: str) -> set[str]:
    base = _tokenize(query)
    expanded = set(base)
    for tok in base:
        expanded.update(_GENERIC_SYNONYMS.get(tok, set()))
    return expanded


def _extract_rule_id(heading: str, text: str) -> Optional[str]:
    m = _RULE_ID_RE.search(heading)
    if m:
        return m.group(1)
    m2 = _RULE_ID_RE.search(text[:200])
    return m2.group(1) if m2 else None


def index_domain_documents(bundle: Any) -> list[RuleChunk]:
    """Split all documents in a DomainContextBundle into traceable Markdown section chunks."""
    docs = getattr(bundle, "documents", None) or {}
    chunks: list[RuleChunk] = []
    if isinstance(docs, dict):
        items = list(docs.items())
    else:
        items = [
            (
                getattr(d, "name", None) or getattr(d, "filename", None) or "document",
                str(getattr(d, "content", None) or getattr(d, "text", None) or ""),
            )
            for d in docs
        ]

    for doc_name, raw in items:
        content = raw if isinstance(raw, str) else str(getattr(raw, "content", None) or getattr(raw, "text", None) or "")
        if not content.strip():
            continue
        lines = content.splitlines()
        heading_stack: list[tuple[int, str]] = []
        cur_title = "Document Header"
        cur_lines: list[str] = []

        def _flush(title: str, body_lines: list[str]) -> None:
            body = "\n".join(body_lines).strip()
            if not body:
                return
            combined = f"{title}\n{body}"
            is_conv = bool(_CONVENTION_HINT_RE.search(combined))
            rule_id = _extract_rule_id(title, body)
            is_mand = bool(_MANDATORY_HINT_RE.search(combined)) or bool(rule_id and _MANDATORY_HINT_RE.search(body[:300]))
            chunks.append(
                RuleChunk(
                    doc_name=str(doc_name),
                    section_title=title,
                    text=body,
                    rule_id=rule_id,
                    is_convention=is_conv,
                    is_mandatory=is_mand,
                )
            )

        for line in lines:
            m = _HEADING_RE.match(line)
            if m:
                _flush(cur_title, cur_lines)
                level = len(m.group(1))
                text_title = m.group(2).strip()
                while heading_stack and heading_stack[-1][0] >= level:
                    heading_stack.pop()
                heading_stack.append((level, text_title))
                # Preserve parent heading breadcrumb (e.g., "BR-SALES-04 — Line Net Value :: Calculation")
                if len(heading_stack) >= 2:
                    cur_title = " :: ".join(h[1] for h in heading_stack[-2:])
                else:
                    cur_title = text_title
                cur_lines = []
            else:
                cur_lines.append(line)
        _flush(cur_title, cur_lines)
    return chunks


def _score_chunk(chunk: RuleChunk, base_tokens: set[str], expanded_tokens: set[str]) -> tuple[float, list[str]]:
    hay = f"{chunk.doc_name} {chunk.section_title} {chunk.text}".lower()
    chunk_tokens = _tokenize(hay)
    direct = base_tokens & chunk_tokens
    syn = (expanded_tokens - base_tokens) & chunk_tokens
    title_hits = base_tokens & _tokenize(chunk.section_title)

    score = len(direct) * 3.0 + len(title_hits) * 4.0 + len(syn) * 1.2
    if _PRIORITY_DOC_RE.search(chunk.doc_name):
        score += 1.0 if (direct or syn) else 0.0
    if chunk.is_mandatory and (direct or syn):
        score += 2.5
    if chunk.is_convention:
        score += 2.0
    return score, sorted(direct | syn)


def retrieve_business_rules(
    query: str,
    bundle: Any,
    *,
    max_chars: int = 4000,
    convention_budget: int = 1200,
    mandatory_reserve_ratio: float = 0.5,
) -> BusinessRuleContextPackage:
    """Retrieve traceable, priority-aware business rules and reporting conventions for a query."""
    domain = getattr(bundle, "domain_name", None) or "unknown"
    if bundle is None or max_chars <= 0:
        return BusinessRuleContextPackage(
            query=query,
            domain_name=domain,
            conventions_text="",
            retrieval_complete=True,
            prompt_text="",
        )

    chunks = index_domain_documents(bundle)
    base_tokens = _tokenize(query)
    expanded_tokens = _expand_query_tokens(query)
    for c in chunks:
        c.score, c.concepts = _score_chunk(c, base_tokens, expanded_tokens)

    selected: list[RuleChunk] = []
    selected_ids: set[int] = set()
    used_chars = 0

    def _format_chunk(c: RuleChunk) -> str:
        rid = f" [{c.rule_id}]" if c.rule_id else ""
        return f"### {c.doc_name} :: {c.section_title}{rid}\n{c.text}"

    # 1. Preserve concise reporting conventions first (shortest header blocks win so currency/timezone always fit).
    conv_parts: list[str] = []
    conv_cap = min(convention_budget, max_chars)
    conv_candidates = sorted(
        [c for c in chunks if c.is_convention],
        key=lambda x: (
            0 if re.search(r"(reporting\s+currency|business\s+timezone|reporting\s+convention|\binr\b|\bcurrency\b|\btimezone\b)", x.text, re.IGNORECASE) else 1,
            len(x.text),
            -x.score,
        ),
    )
    for c in conv_candidates:
        block = _format_chunk(c)
        if used_chars + len(block) + 2 <= conv_cap:
            conv_parts.append(block)
            selected.append(c)
            selected_ids.add(id(c))
            used_chars += len(block) + 2

    # 2. Reserve capacity for relevant mandatory rules (score > 0 or explicit rule ID — prevents unrelated noise crowding).
    relevant_mandatory = sorted(
        [
            c
            for c in chunks
            if id(c) not in selected_ids and c.is_mandatory and (c.score > 0 or c.rule_id is not None)
        ],
        key=lambda x: (-x.score, len(x.text)),
    )
    mand_cap = min(max_chars, used_chars + int((max_chars - used_chars) * max(0.0, min(1.0, mandatory_reserve_ratio))) + 400)
    omitted_mandatory_refs: list[str] = []
    for c in relevant_mandatory:
        block = _format_chunk(c)
        if used_chars + len(block) + 2 <= mand_cap and used_chars + len(block) + 2 <= max_chars:
            selected.append(c)
            selected_ids.add(id(c))
            used_chars += len(block) + 2
        else:
            omitted_mandatory_refs.append(c.rule_id or f"{c.doc_name}::{c.section_title}")

    # 3. Fill remaining budget with highest-scoring relevant non-mandatory sections.
    remaining = sorted(
        [c for c in chunks if id(c) not in selected_ids and c.score > 0],
        key=lambda x: (-x.score, len(x.text)),
    )
    omitted_count = len(omitted_mandatory_refs)
    for c in remaining:
        block = _format_chunk(c)
        if used_chars + len(block) + 2 <= max_chars:
            selected.append(c)
            selected_ids.add(id(c))
            used_chars += len(block) + 2
        else:
            omitted_count += 1
            if c.is_mandatory:
                ref = c.rule_id or f"{c.doc_name}::{c.section_title}"
                if ref not in omitted_mandatory_refs:
                    omitted_mandatory_refs.append(ref)

    conventions_text = "\n\n".join(conv_parts)
    header = f"Domain Context: {domain}"
    body = "\n\n".join(_format_chunk(c) for c in selected)
    prompt_text = f"{header}\n\n{body}".strip() if body else header
    if len(prompt_text) > max_chars:
        prompt_text = prompt_text[:max_chars]

    limitations: list[str] = []
    if omitted_mandatory_refs:
        limitations.append(
            f"Context budget ({max_chars} chars) omitted {len(omitted_mandatory_refs)} relevant mandatory rule(s): "
            + ", ".join(omitted_mandatory_refs[:10])
        )
    elif omitted_count > 0:
        limitations.append(
            f"Context budget ({max_chars} chars) omitted {omitted_count} additional relevant section(s)."
        )

    mandatory_refs = [
        c.rule_id or f"{c.doc_name}::{c.section_title}"
        for c in selected
        if c.is_mandatory
    ]
    selected_sections = [f"{c.doc_name}::{c.section_title}" for c in selected]
    retrieval_complete = not omitted_mandatory_refs and omitted_count == 0

    return BusinessRuleContextPackage(
        query=query,
        domain_name=domain,
        conventions_text=conventions_text,
        selected_chunks=selected,
        mandatory_refs=mandatory_refs,
        selected_sections=selected_sections,
        omitted_chunk_count=omitted_count,
        omitted_mandatory_refs=omitted_mandatory_refs,
        retrieval_complete=retrieval_complete,
        prompt_text=prompt_text,
        limitations=limitations,
    )


def load_structured_rules_from_json(path: Path | str) -> list[dict[str, Any]]:
    """Load optional declarative enterprise structured rules from JSON (outside common code)."""
    p = Path(path)
    if not p.exists():
        return []
    data = json.loads(p.read_text(encoding="utf-8"))
    if isinstance(data, dict) and isinstance(data.get("rules"), list):
        return [r for r in data["rules"] if isinstance(r, dict)]
    if isinstance(data, list):
        return [r for r in data if isinstance(r, dict)]
    return []
