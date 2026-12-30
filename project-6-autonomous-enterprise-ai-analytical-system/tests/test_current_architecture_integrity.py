"""Forward-looking structure-based architecture integrity tests (complements test_mq4_day4_architecture.py)."""

from __future__ import annotations

import ast
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

INTERNAL_PACKAGES = {"connections", "projects", "context", "orchestration", "engines"}

REQUIRED_CORE_MODULES = {
    "connections.bigquery_client",
    "connections.gemini_client",
    "connections.usage_logger",
    "connections.data_connector",
    "connections.llm_client",
    "projects.contracts",
    "projects.domain_context",
    "projects._base",
    "projects.adapters",
    "projects.p1_interface",
    "projects.p2_interface",
    "projects.p3_interface",
    "projects.p4_interface",
    "projects.p5_interface",
    "context.memory_models",
    "context.context_manager",
    "orchestration.orchestrator",
    "orchestration.workflow_models",
    "orchestration.tool_dispatcher",
    "orchestration.workflow_manager",
    "engines",
}


def _module_name_for(path: Path) -> str:
    rel = path.relative_to(ROOT).with_suffix("")
    parts = list(rel.parts)
    if parts[-1] == "__init__":
        parts = parts[:-1]
    return ".".join(parts)


def _ordinary_internal_imports(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    found: set[str] = set()

    def walk_body(stmts: list[ast.stmt]) -> None:
        for stmt in stmts:
            if isinstance(stmt, ast.ImportFrom) and stmt.module:
                if stmt.module.split(".")[0] in INTERNAL_PACKAGES:
                    found.add(stmt.module)
            elif isinstance(stmt, ast.Import):
                for alias in stmt.names:
                    if alias.name.split(".")[0] in INTERNAL_PACKAGES:
                        found.add(alias.name)
            elif isinstance(stmt, ast.If):
                if isinstance(stmt.test, ast.Name) and stmt.test.id == "TYPE_CHECKING":
                    walk_body(stmt.orelse)
                else:
                    walk_body(stmt.body)
                    walk_body(stmt.orelse)
            elif isinstance(stmt, (ast.Try, ast.With, ast.AsyncWith, ast.For, ast.AsyncFor, ast.While)):
                for child_list_name in ("body", "orelse", "finalbody"):
                    child_list = getattr(stmt, child_list_name, None)
                    if isinstance(child_list, list):
                        walk_body(child_list)
                for handler in getattr(stmt, "handlers", []):
                    walk_body(handler.body)
            elif isinstance(stmt, ast.ClassDef):
                walk_body(stmt.body)

    walk_body(tree.body)
    return found


def _find_cycles(graph: dict[str, set[str]]) -> list[list[str]]:
    cycles: list[list[str]] = []
    visiting: list[str] = []
    visited: set[str] = set()

    def dfs(node: str) -> None:
        visiting.append(node)
        for nxt in sorted(graph.get(node, ())):
            if nxt not in graph:
                continue
            if nxt in visiting:
                cycles.append(visiting[visiting.index(nxt) :] + [nxt])
            elif nxt not in visited:
                dfs(nxt)
        visiting.pop()
        visited.add(node)

    for n in sorted(graph):
        if n not in visited:
            dfs(n)
    return cycles


class TestCurrentArchitectureIntegrity(unittest.TestCase):
    def setUp(self) -> None:
        self.py_files = sorted(
            p
            for p in ROOT.rglob("*.py")
            if ".venv" not in p.parts and "__pycache__" not in p.parts and "tests" not in p.parts
        )
        self.graph: dict[str, set[str]] = {
            _module_name_for(p): _ordinary_internal_imports(p) for p in self.py_files
        }

    def test_01_required_core_modules_exist(self) -> None:
        missing = sorted(REQUIRED_CORE_MODULES - set(self.graph.keys()))
        self.assertEqual(missing, [], f"Missing required core modules: {missing}")

    def test_02_no_ordinary_import_cycles(self) -> None:
        cycles = _find_cycles(self.graph)
        self.assertEqual(cycles, [], f"Ordinary import cycles detected: {cycles}")

    def test_03_layering_boundaries_preserved(self) -> None:
        # connections/ must never import context/, orchestration/, or engines/
        for mod, deps in self.graph.items():
            if mod.startswith("connections"):
                for dep in deps:
                    self.assertFalse(dep.startswith(("context", "orchestration", "engines")))

        # Protocol modules must remain stdlib-only (no internal project imports)
        self.assertEqual(self.graph["connections.data_connector"], set())
        self.assertEqual(self.graph["connections.llm_client"], set())

        # engines/ must never import google.cloud or google.genai directly
        for p in self.py_files:
            if "engines" in p.parts:
                src = p.read_text(encoding="utf-8")
                self.assertNotIn("google.cloud", src)
                self.assertNotIn("google.genai", src)

    def test_04_bigquery_client_satisfies_data_connector_protocol(self) -> None:
        from connections.bigquery_client import BigQueryClient
        from connections.data_connector import DataConnector
        from connections.llm_client import LLMClientProtocol

        bq = BigQueryClient()
        self.assertIsInstance(bq, DataConnector)
        self.assertTrue(hasattr(LLMClientProtocol, "generate_json"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
