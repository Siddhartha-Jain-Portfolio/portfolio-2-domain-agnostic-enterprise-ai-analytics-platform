"""Dynamic domain-context loader reading enterprise documents without hardcoding."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass
class DomainContextBundle:
    """Loaded enterprise context files for a selected domain."""

    domain_name: str
    folder_path: Path
    documents: dict[str, str]


def load_domain_context(domain_folder: Path, domain_name: str | None = None) -> DomainContextBundle:
    """Load Markdown/text enterprise documents dynamically from domain_folder."""
    if not domain_folder.is_dir():
        raise FileNotFoundError(f"Domain context folder not found: {domain_folder}")
    docs: dict[str, str] = {}
    for p in sorted(domain_folder.iterdir()):
        if p.is_file() and p.suffix.lower() in {".md", ".txt", ".json"}:
            docs[p.name] = p.read_text(encoding="utf-8")
    return DomainContextBundle(
        domain_name=domain_name or domain_folder.name,
        folder_path=domain_folder,
        documents=docs,
    )
