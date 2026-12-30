"""Stdlib-only AI model interface protocol for Project 6 (B-01 Stage B1-1)."""

from __future__ import annotations

from typing import Any, Protocol, runtime_checkable


@runtime_checkable
class LLMClientProtocol(Protocol):
    """Minimal structured-JSON generation contract for injectable LLM clients."""

    def generate_json(self, system_prompt: str, user_prompt: str) -> dict[str, Any]:
        ...
