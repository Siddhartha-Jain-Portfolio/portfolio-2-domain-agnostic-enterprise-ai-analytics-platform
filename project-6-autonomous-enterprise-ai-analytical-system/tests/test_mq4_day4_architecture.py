"""MQ4 Day 4 offline architecture validation suite (grounded in actual code and F04 v1.0)."""

from __future__ import annotations

import ast
import inspect
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

INTERNAL_PACKAGES = {"connections", "projects", "context", "orchestration"}


def _module_name_for(path: Path) -> str:
    rel = path.relative_to(ROOT).with_suffix("")
    parts = list(rel.parts)
    if parts[-1] == "__init__":
        parts = parts[:-1]
    return ".".join(parts)


def _classify_internal_imports(path: Path) -> tuple[set[str], set[str], set[str]]:
    """Return (ordinary, lazy, type_checking) internal module imports for a Python file."""
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    ordinary: set[str] = set()
    lazy: set[str] = set()
    type_checking: set[str] = set()

    def extract_names(node: ast.AST) -> set[str]:
        found: set[str] = set()
        if isinstance(node, ast.ImportFrom) and node.module:
            if node.module.split(".")[0] in INTERNAL_PACKAGES:
                found.add(node.module)
        elif isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name.split(".")[0] in INTERNAL_PACKAGES:
                    found.add(alias.name)
        return found

    def is_type_checking_if(node: ast.If) -> bool:
        return isinstance(node.test, ast.Name) and node.test.id == "TYPE_CHECKING"

    def walk_body(stmts: list[ast.stmt], mode: str) -> None:
        for stmt in stmts:
            if isinstance(stmt, (ast.Import, ast.ImportFrom)):
                names = extract_names(stmt)
                if mode == "ordinary":
                    ordinary.update(names)
                elif mode == "lazy":
                    lazy.update(names)
                elif mode == "tc":
                    type_checking.update(names)
            elif isinstance(stmt, ast.If):
                if is_type_checking_if(stmt):
                    walk_body(stmt.body, "tc")
                    walk_body(stmt.orelse, mode)
                else:
                    walk_body(stmt.body, mode)
                    walk_body(stmt.orelse, mode)
            elif isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
                walk_body(stmt.body, "lazy")
            elif isinstance(stmt, ast.ClassDef):
                walk_body(stmt.body, mode)

    walk_body(tree.body, "ordinary")
    return ordinary, lazy, type_checking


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
                idx = visiting.index(nxt)
                cycles.append(visiting[idx:] + [nxt])
            elif nxt not in visited:
                dfs(nxt)
        visiting.pop()
        visited.add(node)

    for n in sorted(graph):
        if n not in visited:
            dfs(n)
    return cycles


class TestMQ4Day4Architecture(unittest.TestCase):
    def setUp(self) -> None:
        self.py_files = sorted(
            p
            for p in ROOT.rglob("*.py")
            if ".venv" not in p.parts and "__pycache__" not in p.parts and "tests" not in p.parts
        )
        self.ordinary_graph: dict[str, set[str]] = {}
        self.lazy_map: dict[str, set[str]] = {}
        self.tc_map: dict[str, set[str]] = {}
        for p in self.py_files:
            mod = _module_name_for(p)
            ord_i, lazy_i, tc_i = _classify_internal_imports(p)
            self.ordinary_graph[mod] = ord_i
            self.lazy_map[mod] = lazy_i
            self.tc_map[mod] = tc_i

    def test_01_inventory_count_and_no_ordinary_cycles(self) -> None:
        self.assertEqual(len(self.py_files), 21)
        cycles = _find_cycles(self.ordinary_graph)
        self.assertEqual(cycles, [], f"Unexpected ordinary import cycles: {cycles}")

    def test_02_layering_and_f04_classified_imports(self) -> None:
        # Connections layer must never import context or orchestration
        for mod, deps in self.ordinary_graph.items():
            if mod.startswith("connections"):
                for dep in deps:
                    self.assertFalse(dep.startswith(("context", "orchestration")))

        # F04 Section 7: two localised cross-layer SQL-policy imports
        self.assertIn("connections.bigquery_client", self.ordinary_graph["projects.p4_interface"])
        self.assertIn("connections.bigquery_client", self.lazy_map["orchestration.tool_dispatcher"])

        # F04 Section 7: TYPE_CHECKING-only references in orchestrator.py
        self.assertEqual(
            self.tc_map["orchestration.orchestrator"],
            {"context.context_manager", "context.memory_models", "orchestration.workflow_manager"},
        )

        # Shared foundation contracts.py has zero internal imports
        self.assertEqual(self.ordinary_graph["projects.contracts"], set())
        self.assertEqual(self.lazy_map["projects.contracts"], set())

    def test_03_public_interfaces_and_signatures(self) -> None:
        from context.context_manager import ContextManager
        from orchestration.orchestrator import run_enterprise_analytics
        from orchestration.tool_dispatcher import ToolDispatcher
        from orchestration.workflow_manager import WorkflowManager
        from projects.adapters import STAGE_ORDER, run_stage_adapter

        sig = inspect.signature(run_enterprise_analytics)
        for param in ("user_query", "dataset_id", "session_id", "context_manager", "workflow_manager", "workflow_id"):
            self.assertIn(param, sig.parameters)

        self.assertEqual(STAGE_ORDER, ("P1", "P2", "P3", "P4", "P5"))
        self.assertTrue(callable(run_stage_adapter))
        self.assertTrue(hasattr(ContextManager, "get_reusable_stage_output"))
        self.assertTrue(hasattr(ContextManager, "invalidate_downstream"))
        self.assertTrue(hasattr(WorkflowManager, "run_bounded_tool_loop"))
        self.assertIn("python_sql_authorised", inspect.signature(ToolDispatcher.dispatch).parameters)

    def test_04_definition_vs_operational_ownership_separation(self) -> None:
        # Pure model modules must not import their stateful lifecycle managers
        self.assertNotIn("context.context_manager", self.ordinary_graph["context.memory_models"])
        self.assertNotIn("orchestration.workflow_manager", self.ordinary_graph["orchestration.workflow_models"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
