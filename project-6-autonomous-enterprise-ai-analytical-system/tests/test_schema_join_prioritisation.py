"""Focused offline tests for selective schema retrieval and join-relationship prioritisation."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
ENTERPRISE_DIR = PROJECT_ROOT.parent / "02 Enterprise Documents (Nova Retail)"

if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from context.structured_knowledge import format_relevant_schema_semantics, load_schema_semantics


class TestSchemaJoinPrioritisation(unittest.TestCase):
    def test_01_orders_and_order_items_retrieve_join_within_1200_chars(self) -> None:
        sem = load_schema_semantics(ENTERPRISE_DIR)
        out = format_relevant_schema_semantics(
            sem,
            "How are orders and order items related in the Nova Retail database?",
            stage="P4",
            max_chars=1200,
        )
        self.assertLessEqual(len(out), 1200)
        self.assertIn("orders", out)
        self.assertIn("order_items", out)
        self.assertIn("JOIN_RELATIONSHIPS:", out)
        self.assertIn("order_items.order_id -> orders.order_id", out)

    def test_02_direct_joins_prioritised_without_unrelated_relationships(self) -> None:
        sem = load_schema_semantics(ENTERPRISE_DIR)
        out = format_relevant_schema_semantics(
            sem,
            "Show orders and order_items relationship",
            stage="P4",
            max_chars=1200,
        )
        self.assertIn("order_items.order_id -> orders.order_id", out)
        # Unrelated inventory/purchase_order joins should not crowd direct joins
        self.assertNotIn("purchase_orders.vendor_id", out)

    def test_03_joins_included_before_verbose_table_notes(self) -> None:
        sem = load_schema_semantics(ENTERPRISE_DIR)
        out = format_relevant_schema_semantics(
            sem,
            "How are orders and order items related?",
            stage="P4",
            max_chars=900,
        )
        self.assertLessEqual(len(out), 900)
        self.assertIn("order_items.order_id -> orders.order_id", out)

    def test_04_missing_relationships_not_invented(self) -> None:
        synthetic = {
            "tables": {
                "alpha": {"entity_class": "Master", "grain": "One alpha", "primary_key": {"column": "alpha_id", "enforced_by_db": False}},
                "beta": {"entity_class": "Master", "grain": "One beta", "primary_key": {"column": "beta_id", "enforced_by_db": False}},
            },
            "relationships": [],
        }
        out = format_relevant_schema_semantics(synthetic, "How are alpha and beta related?", stage="P4", max_chars=1200)
        self.assertIn("alpha", out)
        self.assertIn("beta", out)
        self.assertNotIn("JOIN_RELATIONSHIPS:", out)

    def test_05_reusable_for_second_enterprise(self) -> None:
        synthetic = {
            "tables": {
                "patients": {"entity_class": "Master", "grain": "One patient", "primary_key": {"column": "patient_id", "enforced_by_db": False}},
                "visits": {"entity_class": "Transaction", "grain": "One visit", "primary_key": {"column": "visit_id", "enforced_by_db": False}},
            },
            "relationships": [
                {"child_table": "visits", "foreign_key": "patient_id", "parent_table": "patients", "parent_pk": "patient_id", "cardinality": "N:1", "enforced_by_db": False}
            ],
        }
        out = format_relevant_schema_semantics(synthetic, "How are patients and visits related?", stage="P4", max_chars=1200)
        self.assertIn("visits.patient_id -> patients.patient_id", out)


if __name__ == "__main__":
    unittest.main()
