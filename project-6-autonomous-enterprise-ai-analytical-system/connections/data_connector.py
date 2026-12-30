"""Stdlib-only database connectivity contract for Project 6 (B-01 Stage B1-1)."""

from __future__ import annotations

from typing import Any, Optional, Protocol, runtime_checkable


@runtime_checkable
class DataConnector(Protocol):
    """Minimal database connector protocol matching existing BigQueryClient methods."""

    def check_connection(self) -> Any:
        ...

    def discover_metadata(self) -> Any:
        ...

    def validate_sql_policy(self, sql: str) -> tuple[bool, Optional[str]]:
        ...

    def dry_run_sql(self, sql: str) -> Any:
        ...

    def execute_readonly_sql(self, sql: str, max_rows: int = 100) -> Any:
        ...
