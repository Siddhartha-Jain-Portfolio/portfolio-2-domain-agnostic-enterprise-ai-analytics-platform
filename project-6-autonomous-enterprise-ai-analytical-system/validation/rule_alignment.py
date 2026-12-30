"""Domain-agnostic Deterministic Enterprise Business Rule Alignment (Stage A).

Checks executed SQL against declarative enterprise StructuredRule definitions using
comment/string-stripped SQL matching. Zero hardcoded enterprise definitions and zero LLM calls.
Enforces Safeguard C: RULE_ALIGNED is returned ONLY when all applicable mandatory structured
rules are checked successfully, with no conflicts and complete mandatory rule retrieval.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Literal, Optional

AlignmentState = Literal["RULE_ALIGNED", "RULE_MISMATCH", "RULE_UNVERIFIED", "NOT_APPLICABLE"]


def _strip_sql_comments_and_strings(sql: str) -> str:
    no_block = re.sub(r"/\*.*?\*/", " ", sql or "", flags=re.DOTALL)
    no_line = re.sub(r"--[^\n]*", " ", no_block)
    return re.sub(r"\s+", " ", no_line).strip()


def _normalize_for_match(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").strip()).lower()


@dataclass
class StructuredRule:
    """Declarative enterprise rule definition loaded from external enterprise JSON/config."""

    rule_id: str
    concept: str
    source_doc: str
    section_title: str = ""
    applies_when_keywords: list[str] = field(default_factory=list)
    mandatory: bool = True
    checkable: bool = True
    required_sql_tokens: list[str] = field(default_factory=list)
    disallowed_sql_tokens: list[str] = field(default_factory=list)
    expected_timezone: Optional[str] = None
    currency_code: Optional[str] = None
    description: str = ""

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "StructuredRule":
        return cls(
            rule_id=str(data.get("rule_id") or "").strip(),
            concept=str(data.get("concept") or "").strip(),
            source_doc=str(data.get("source_doc") or "").strip(),
            section_title=str(data.get("section_title") or "").strip(),
            applies_when_keywords=[str(k).lower().strip() for k in data.get("applies_when_keywords", []) if str(k).strip()],
            mandatory=bool(data.get("mandatory", True)),
            checkable=bool(data.get("checkable", True)),
            required_sql_tokens=[str(t).strip() for t in data.get("required_sql_tokens", []) if str(t).strip()],
            disallowed_sql_tokens=[str(t).strip() for t in data.get("disallowed_sql_tokens", []) if str(t).strip()],
            expected_timezone=str(data["expected_timezone"]).strip() if data.get("expected_timezone") else None,
            currency_code=str(data["currency_code"]).strip() if data.get("currency_code") else None,
            description=str(data.get("description") or "").strip(),
        )


@dataclass
class RuleAlignmentFinding:
    """Traceable deterministic alignment result for a single business rule."""

    rule_id: str
    concept: str
    source_doc: str
    section_title: str
    status: AlignmentState
    message: str
    missing_tokens: list[str] = field(default_factory=list)
    disallowed_found: list[str] = field(default_factory=list)


@dataclass
class RuleAlignmentReport:
    """Overall business-rule alignment assessment for one executed query."""

    overall_state: AlignmentState
    findings: list[RuleAlignmentFinding] = field(default_factory=list)
    conflicts: list[str] = field(default_factory=list)
    limitations: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "overall_state": self.overall_state,
            "conflicts": list(self.conflicts),
            "limitations": list(self.limitations),
            "findings": [
                {
                    "rule_id": f.rule_id,
                    "concept": f.concept,
                    "source_doc": f.source_doc,
                    "section_title": f.section_title,
                    "status": f.status,
                    "message": f.message,
                    "missing_tokens": list(f.missing_tokens),
                    "disallowed_found": list(f.disallowed_found),
                }
                for f in self.findings
            ],
        }


def _rule_applies(rule: StructuredRule, question: str) -> bool:
    if not rule.applies_when_keywords:
        return True
    q_low = (question or "").lower()
    return any(kw in q_low for kw in rule.applies_when_keywords)


def check_sql_rule_alignment(
    question: str,
    sql: Optional[str],
    rules: list[StructuredRule],
    *,
    retrieval_complete: bool = True,
    omitted_mandatory_refs: Optional[list[str]] = None,
    prose_rules_available: bool = False,
) -> RuleAlignmentReport:
    """Deterministically check SQL against applicable StructuredRule definitions."""
    limitations: list[str] = []
    omitted = list(omitted_mandatory_refs or [])
    if omitted:
        limitations.append(
            f"Incomplete mandatory rule retrieval ({len(omitted)} omitted): {', '.join(omitted)}."
        )

    applicable = [r for r in rules if _rule_applies(r, question)]
    if not applicable:
        if prose_rules_available:
            limitations.append(
                "No structured rule definitions file loaded; relevant prose-based rules were retrieved "
                "for AI guidance, so deterministic SQL verification is unavailable (RULE_UNVERIFIED)."
            )
            return RuleAlignmentReport(overall_state="RULE_UNVERIFIED", limitations=limitations)
        if omitted or not retrieval_complete:
            return RuleAlignmentReport(
                overall_state="RULE_UNVERIFIED",
                limitations=limitations or ["Rule retrieval was incomplete; cannot declare NOT_APPLICABLE or RULE_ALIGNED."],
            )
        return RuleAlignmentReport(overall_state="NOT_APPLICABLE")

    # Detect conflicting structured rules for the same business concept (never guess!)
    by_concept: dict[str, list[StructuredRule]] = {}
    for r in applicable:
        if r.concept:
            by_concept.setdefault(r.concept.lower(), []).append(r)
    conflicts: list[str] = []
    conflicted_concepts: set[str] = set()
    for concept_key, group in by_concept.items():
        if len(group) < 2:
            continue
        signatures = {
            (
                tuple(sorted(t.lower() for t in g.required_sql_tokens)),
                (g.expected_timezone or "").lower(),
            )
            for g in group
            if g.checkable and (g.required_sql_tokens or g.expected_timezone)
        }
        if len(signatures) > 1:
            conflicted_concepts.add(concept_key)
            refs = ", ".join(f"{g.rule_id} ({g.source_doc})" for g in group)
            conflicts.append(f"Conflicting definitions for concept '{concept_key}': {refs}.")

    if not isinstance(sql, str) or not sql.strip():
        return RuleAlignmentReport(
            overall_state="RULE_UNVERIFIED",
            conflicts=conflicts,
            limitations=limitations + ["No SQL available for deterministic business-rule alignment check."],
        )

    sql_clean = _normalize_for_match(_strip_sql_comments_and_strings(sql))
    findings: list[RuleAlignmentFinding] = []
    has_mismatch = False
    has_unverified = bool(conflicts) or bool(omitted) or not retrieval_complete

    for rule in applicable:
        if rule.concept.lower() in conflicted_concepts:
            findings.append(
                RuleAlignmentFinding(
                    rule_id=rule.rule_id,
                    concept=rule.concept,
                    source_doc=rule.source_doc,
                    section_title=rule.section_title,
                    status="RULE_UNVERIFIED",
                    message=f"Conflicting rules exist for concept '{rule.concept}'; cannot resolve automatically.",
                )
            )
            has_unverified = True
            continue

        has_deterministic_spec = bool(
            rule.required_sql_tokens or rule.disallowed_sql_tokens or rule.expected_timezone
        )
        if not rule.checkable or not has_deterministic_spec:
            findings.append(
                RuleAlignmentFinding(
                    rule_id=rule.rule_id,
                    concept=rule.concept,
                    source_doc=rule.source_doc,
                    section_title=rule.section_title,
                    status="RULE_UNVERIFIED",
                    message="Prose-only or unsupported rule; deterministic SQL check unavailable.",
                )
            )
            has_unverified = True
            continue

        missing: list[str] = []
        for tok in rule.required_sql_tokens:
            if _normalize_for_match(tok) not in sql_clean:
                missing.append(tok)
        if rule.expected_timezone and _normalize_for_match(rule.expected_timezone) not in sql_clean:
            missing.append(f"timezone:{rule.expected_timezone}")

        disallowed_found: list[str] = []
        for tok in rule.disallowed_sql_tokens:
            if _normalize_for_match(tok) in sql_clean:
                disallowed_found.append(tok)

        if missing or disallowed_found:
            msg_parts: list[str] = []
            if missing:
                msg_parts.append(f"missing required condition(s): {missing}")
            if disallowed_found:
                msg_parts.append(f"disallowed token(s) found: {disallowed_found}")
            findings.append(
                RuleAlignmentFinding(
                    rule_id=rule.rule_id,
                    concept=rule.concept,
                    source_doc=rule.source_doc,
                    section_title=rule.section_title,
                    status="RULE_MISMATCH" if rule.mandatory else "RULE_UNVERIFIED",
                    message="; ".join(msg_parts),
                    missing_tokens=missing,
                    disallowed_found=disallowed_found,
                )
            )
            if rule.mandatory:
                has_mismatch = True
            else:
                has_unverified = True
        else:
            findings.append(
                RuleAlignmentFinding(
                    rule_id=rule.rule_id,
                    concept=rule.concept,
                    source_doc=rule.source_doc,
                    section_title=rule.section_title,
                    status="RULE_ALIGNED",
                    message="All specified deterministic rule checks matched active SQL.",
                )
            )

    if has_mismatch:
        overall: AlignmentState = "RULE_MISMATCH"
    elif has_unverified:
        overall = "RULE_UNVERIFIED"
    else:
        overall = "RULE_ALIGNED"

    return RuleAlignmentReport(
        overall_state=overall,
        findings=findings,
        conflicts=conflicts,
        limitations=limitations,
    )
