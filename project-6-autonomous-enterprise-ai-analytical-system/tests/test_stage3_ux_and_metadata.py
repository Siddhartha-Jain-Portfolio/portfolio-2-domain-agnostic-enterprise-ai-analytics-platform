"""Offline tests for Stage 3 — Metadata Enrichment & Business-User UX Improvements."""

from __future__ import annotations

import hashlib
import py_compile
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORKSPACE_ROOT = ROOT.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from context.enterprise_overview import build_enterprise_overview
from context.enterprise_registry import resolve_enterprise_profile
from context.structured_knowledge import load_schema_semantics
from context.ux_helpers import (
    ENTERPRISE_INTRODUCTIONS,
    ENTERPRISE_STARTER_QUESTIONS,
    build_altair_chart,
    build_simple_table_guide_html,
    classify_failure_for_business,
    extract_business_caveats,
    extract_key_metric_cards,
    format_business_value,
    format_rows_for_display,
    format_table_for_business,
    format_validation_summary_for_business,
    generate_follow_up_questions,
    get_enterprise_intro,
    get_starter_items,
    humanize_column_name,
    infer_reporting_basis,
    suggest_chart,
)
from context.knowledge_responder import answer_enterprise_knowledge_question
from projects.contracts import AnalyticsRequest, AnalyticsResponse, ErrorRecord, StageResult, ValidationStateRecord
from ui_formatter import format_analytics_response


class TestStage3UXAndMetadata(unittest.TestCase):
    def test_01_enterprise_introductions_consistent_and_distinct(self) -> None:
        self.assertEqual(
            set(ENTERPRISE_INTRODUCTIONS.keys()),
            {"nova_retail", "sidra_bank", "sidra_packaging"},
        )
        taglines = set()
        for ds_id in ("nova_retail", "sidra_bank", "sidra_packaging"):
            intro = get_enterprise_intro(ds_id, ds_id)
            self.assertTrue(intro.what_it_does)
            self.assertTrue(intro.data_available)
            self.assertTrue(intro.questions_you_can_explore)
            self.assertTrue(intro.how_it_helps)
            self.assertTrue(intro.reporting_note)
            taglines.add(intro.tagline)
        self.assertEqual(len(taglines), 3)

    def test_02_progressive_starter_questions_all_three_enterprises(self) -> None:
        for ds_id in ("nova_retail", "sidra_bank", "sidra_packaging"):
            items = get_starter_items(ds_id)
            self.assertEqual(len(items), 4)
            self.assertEqual(len(ENTERPRISE_STARTER_QUESTIONS[ds_id]), 4)
            self.assertTrue(items[0].stage_label.startswith("1."))
            self.assertTrue(items[1].stage_label.startswith("2."))
            self.assertTrue(items[2].stage_label.startswith("3."))
            self.assertTrue(items[3].stage_label.startswith("4."))
        sp_text = " ".join(ENTERPRISE_STARTER_QUESTIONS["sidra_packaging"]).lower()
        for kw in ("capacity", "dispatch", "raw-material", "cash flow"):
            self.assertIn(kw, sp_text)

    def test_03_enriched_metadata_and_table_details_for_all_three(self) -> None:
        expected_counts = {"nova_retail": 10, "sidra_bank": 12, "sidra_packaging": 19}
        for ds_id, expected in expected_counts.items():
            p = resolve_enterprise_profile(ds_id, workspace_root=WORKSPACE_ROOT)
            ov = build_enterprise_overview(p.domain_folder, p.display_name)
            self.assertEqual(len(ov.table_details), expected)
            self.assertGreater(len(ov.relationships), 0)
            for d in ov.table_details:
                self.assertTrue(d["description"], f"Missing description for {ds_id}.{d['table_name']}")
                self.assertTrue(d["key_columns"], f"Missing key_columns for {ds_id}.{d['table_name']}")

        # Sidra Bank special-treatment notes explicitly warn about non-additive balance_after
        sb = resolve_enterprise_profile("sidra_bank", workspace_root=WORKSPACE_ROOT)
        sb_ov = build_enterprise_overview(sb.domain_folder, sb.display_name)
        acct_txn = next(d for d in sb_ov.table_details if d["table_name"] == "account_transactions")
        self.assertTrue(any("NON-ADDITIVE" in s for s in acct_txn["special_treatment_fields"]))

        # Sidra Packaging allowed_enums, logical_constraints, and SHA-256 parity
        sp = resolve_enterprise_profile("sidra_packaging", workspace_root=WORKSPACE_ROOT)
        sp_sem = load_schema_semantics(sp.domain_folder)
        by_name = {t["table_name"]: t for t in sp_sem["tables"]}
        self.assertIn("order_status", by_name["customer_orders"]["allowed_enums"])
        self.assertIn("expense_category", by_name["expenses"]["allowed_enums"])
        self.assertIn("SCRAP_RECOVERY", by_name["expenses"]["allowed_enums"]["expense_category"])
        self.assertTrue(by_name["production_records"]["logical_constraints"])
        self.assertTrue(by_name["environmental_readings"]["logical_constraints"])
        # Strength grade explicitly notes confirmation required rather than fabricated enum
        self.assertNotIn("strength_grade", by_name["products"]["allowed_enums"])
        self.assertTrue(
            any("confirm" in s.lower() for s in by_name["products"]["special_treatment_fields"])
        )
        orig = sp.domain_folder / "Sidra_Packaging_Industries_Schema_Semantics.json"
        copy = sp.domain_folder / "structured" / "sidra_packaging_schema_semantics.json"
        self.assertTrue(copy.is_file())
        # Local-only parity check: duplicate root-level JSON is excluded from the public GitHub layout.
        if orig.is_file():
            self.assertEqual(hashlib.sha256(orig.read_bytes()).hexdigest(), hashlib.sha256(copy.read_bytes()).hexdigest())

    def test_04_follow_up_questions_relevant_and_no_unsupported_claims(self) -> None:
        forbidden = ("forecast", "predict", "ad spend", "social media", "competitor")
        for ds_id, q, rows in [
            ("nova_retail", "Orders by region in H1 2025", [{"region": "North", "orders": 100}]),
            ("sidra_bank", "Current Gross NPA ratio", [{"npa_ratio": 1.79}]),
            ("sidra_packaging", "Monthly capacity output MT", [{"month": "2025-01", "output_mt": 88.5}]),
        ]:
            fus = generate_follow_up_questions(ds_id, q, rows=rows, intent="analytical")
            self.assertGreaterEqual(len(fus), 2)
            self.assertLessEqual(len(fus), 3)
            for f in fus:
                for bad in forbidden:
                    self.assertNotIn(bad, f.lower())

        # Empty analytical result suggests safe recovery
        empty_fus = generate_follow_up_questions("nova_retail", "Sales in 2030", rows=[], intent="analytical")
        self.assertTrue(any("period" in f.lower() or "filter" in f.lower() for f in empty_fus))

        # Knowledge question transitions naturally into analytical questions
        k_fus = generate_follow_up_questions("sidra_bank", "What benchmark KPIs exist?", rows=[], intent="knowledge")
        self.assertEqual(len(k_fus), 3)

    def test_05_number_currency_percent_unit_and_id_formatting(self) -> None:
        self.assertEqual(format_business_value("total_revenue", 739516103.95), "₹739,516,103.95")
        self.assertEqual(format_business_value("amount", -45000.0), "-₹45,000.00")
        self.assertEqual(format_business_value("interest_rate_pct", 4.0), "4.00%")
        self.assertEqual(format_business_value("emi_to_income_ratio", 0.38), "0.38")
        self.assertEqual(format_business_value("finished_output_mt", 95.534), "95.53 MT")
        self.assertEqual(format_business_value("scrap_generated_kg", 4520.5), "4,520.50 kg")
        self.assertEqual(format_business_value("fulfilled_orders", 1450), "1,450")
        self.assertEqual(format_business_value("fiscal_year", 2025), "2025")
        self.assertEqual(format_business_value("order_id", "ORD-001"), "ORD-001")
        self.assertEqual(format_business_value("amount", None), "—")
        self.assertEqual(format_business_value("interest_component_paid", 12500.5), "₹12,500.50")

        rows = [{"region": "North", "revenue": 1200.5, "orders": 12}]
        display = format_rows_for_display(rows)
        self.assertEqual(display[0]["revenue"], "₹1,200.50")
        self.assertEqual(rows[0]["revenue"], 1200.5)  # raw untouched

    def test_06_kpi_cards_chart_suggestion_and_reporting_basis(self) -> None:
        cards = extract_key_metric_cards([{"total_revenue": 500000.25, "order_count": 250, "year": 2025}])
        self.assertEqual(cards, [("Total Revenue", "₹500,000.25"), ("Order Count", "250")])

        c_line = suggest_chart(
            [{"month": "2025-01", "output_mt": 70}, {"month": "2025-02", "output_mt": 80}]
        )
        self.assertEqual(c_line.kind, "line")
        self.assertEqual(c_line.x_column, "month")

        c_bar = suggest_chart(
            [{"region": "North", "revenue": 100}, {"region": "South", "revenue": 90}]
        )
        self.assertEqual(c_bar.kind, "bar")
        self.assertEqual(c_bar.x_column, "region")

        self.assertEqual(suggest_chart([{"total": 100}]).kind, "none")

        basis_nr = infer_reporting_basis("nova_retail", "Total sales?", executed_sql="SELECT SUM(gross_amount) FROM orders")
        self.assertIn("gross_amount", basis_nr)
        basis_sp = infer_reporting_basis("sidra_packaging", "What was billed revenue in 2026 H1?")
        self.assertIn("6 months", basis_sp)

    def test_07_validation_summary_honest_no_fake_zeros(self) -> None:
        req = AnalyticsRequest(user_query="Q", dataset_id="nova_retail")
        resp = AnalyticsResponse(
            request=req,
            overall_status="Held",
            stage_results={"P4": StageResult("P4", "Completed", output={"rows": [{"n": 5}], "sql": "SELECT 5 AS n"})},
            validation_state=ValidationStateRecord(
                check_statuses={"dqf_checks": "UNAVAILABLE"},
                correction_status="NONE_REQUIRED",
                release_state="HELD_UNRESOLVED",
                dqf_count=None,
                rv_count=None,
            ),
        )
        view = format_analytics_response(resp, formal_p5_applicable=False)
        vs = format_validation_summary_for_business(view)
        self.assertEqual(vs.tone, "warning")
        self.assertEqual(vs.formal_p5_summary["DQF Count"], "Unavailable")
        self.assertEqual(vs.formal_p5_summary["RV Count"], "Unavailable")
        self.assertEqual(vs.formal_p5_summary["Confidence Score"], "Unavailable")
        self.assertTrue(any("not treated as zero" in item.lower() for item in vs.review_items))

        # Failed state appears under unresolved_items (never hidden)
        resp_err = AnalyticsResponse(
            request=req,
            overall_status="Failed",
            stage_results={"P4": StageResult("P4", "Failed")},
            errors=[ErrorRecord("Execution", "P4", "Safety limit exceeded", recoverable=True)],
        )
        vs_err = format_validation_summary_for_business(format_analytics_response(resp_err, formal_p5_applicable=True))
        self.assertEqual(vs_err.tone, "error")
        self.assertTrue(vs_err.unresolved_items)

    def test_08_app_py_compiles_cleanly(self) -> None:
        py_compile.compile(str(ROOT / "app.py"), doraise=True)
        py_compile.compile(str(ROOT / "context" / "enterprise_overview.py"), doraise=True)
        py_compile.compile(str(ROOT / "context" / "ux_helpers.py"), doraise=True)
        py_compile.compile(str(ROOT / "context" / "knowledge_responder.py"), doraise=True)

    def test_09_documented_guidance_human_readable_no_raw_json_or_ids(self) -> None:
        for ds_id, question, expected_term in [
            ("nova_retail", "What currency, timezone, and fiscal calendar does Nova Retail use for reporting?", "Indian Rupee"),
            ("sidra_bank", "What currency and observation period does Sidra Bank use?", "2022-01-01"),
            ("sidra_packaging", "What currency and capacity ceiling does Sidra Packaging use?", "100 MT/month"),
        ]:
            p = resolve_enterprise_profile(ds_id, workspace_root=WORKSPACE_ROOT)
            resp = answer_enterprise_knowledge_question(question, p.domain_folder, domain_name=p.display_name, llm_client=None)
            self.assertIn(expected_term, resp.answer_markdown)
            self.assertIn("no BigQuery query", resp.answer_markdown)
            self.assertNotIn("{", resp.answer_markdown)
            self.assertNotIn("}", resp.answer_markdown)
            self.assertNotIn("STRUCTURED_ENTERPRISE_CONVENTIONS", resp.answer_markdown)
            self.assertNotIn("SCHEMA_SEMANTICS", resp.answer_markdown)
            self.assertNotIn("[CONV-", resp.answer_markdown)
            self.assertNotIn("[SB-CONV-", resp.answer_markdown)
            self.assertNotIn(".md", resp.answer_markdown)
            self.assertTrue(resp.sources)  # traceability preserved separately

    def test_10_simple_three_column_table_guide_and_onclick_queue(self) -> None:
        p = resolve_enterprise_profile("nova_retail", workspace_root=WORKSPACE_ROOT)
        ov = build_enterprise_overview(p.domain_folder, p.display_name)
        tbl_html = build_simple_table_guide_html(ov.table_details)
        self.assertIn(">Table<", tbl_html)
        self.assertIn(">Business Area<", tbl_html)
        self.assertIn(">How It Helps<", tbl_html)
        self.assertNotIn("Primary Key", tbl_html)
        self.assertNotIn("One Row Represents", tbl_html)
        self.assertIn("Benchmark Reference", tbl_html)
        app_src = (ROOT / "app.py").read_text(encoding="utf-8")
        self.assertIn("on_click=_queue_prompt", app_src)
        self.assertIn("View how this answer was calculated", app_src)
        self.assertNotIn("One Row Represents (Grain)", app_src)

    def test_13_storytelling_metadata_and_categories_all_41_tables(self) -> None:
        for ds_id, expected_count in [("nova_retail", 10), ("sidra_bank", 12), ("sidra_packaging", 19)]:
            p = resolve_enterprise_profile(ds_id, workspace_root=WORKSPACE_ROOT)
            ov = build_enterprise_overview(p.domain_folder, p.display_name)
            self.assertEqual(len(ov.table_details), expected_count)
            for d in ov.table_details:
                self.assertTrue(d["business_category"], f"Missing business_category for {ds_id}.{d['table_name']}")
                self.assertTrue(d["business_purpose"], f"Missing business_purpose for {ds_id}.{d['table_name']}")
                if d["table_name"] == "ground_truth_metrics":
                    self.assertEqual(d["business_category"], "Benchmark Reference")

    def test_14_humanize_columns_and_formatted_business_table(self) -> None:
        self.assertEqual(humanize_column_name("product_category"), "Product Category")
        self.assertEqual(humanize_column_name("total_net_revenue"), "Total Net Revenue")
        self.assertEqual(humanize_column_name("gross_npa_ratio"), "Gross NPA Ratio")
        self.assertEqual(humanize_column_name("output_mt"), "Output (MT)")
        raw_rows = [{"product_category": "Electronics", "total_net_revenue": 123456.5, "order_count": 42}]
        biz = format_table_for_business(raw_rows)
        self.assertEqual(biz[0]["Product Category"], "Electronics")
        self.assertEqual(biz[0]["Total Net Revenue"], "₹123,456.50")
        self.assertEqual(biz[0]["Order Count"], "42")
        self.assertEqual(raw_rows[0]["total_net_revenue"], 123456.5)  # raw untouched

    def test_15_caveat_filtering_and_calm_failure_messages(self) -> None:
        filtered = extract_business_caveats(
            [
                "AI-assisted advisory review is INCONCLUSIVE.",
                "Formal P5 confidence score is unavailable.",
                "2026 H1 covers six months only.",
            ],
            usability_status="ANSWERED_WITH_CAVEATS",
        )
        self.assertEqual(filtered, ["2026 H1 covers six months only."])

        f_off = classify_failure_for_business("", live_mode=False)
        self.assertFalse(f_off.can_retry)
        self.assertEqual(f_off.tone, "info")
        self.assertIn("Live Mode", f_off.message)

        f_busy = classify_failure_for_business("503 UNAVAILABLE high demand", live_mode=True)
        self.assertTrue(f_busy.can_retry)
        self.assertNotIn("503", f_busy.message)

        f_cap = classify_failure_for_business("Query exceeds max_bytes_billed", live_mode=True)
        self.assertFalse(f_cap.can_retry)

    def test_16_altair_charts_horizontal_bar_and_line(self) -> None:
        bar = build_altair_chart(
            [{"product_category": "Electronics", "total_net_revenue": 5000}, {"product_category": "Apparel", "total_net_revenue": 3000}]
        )
        self.assertIsNotNone(bar)
        spec_bar = bar.to_dict()
        self.assertEqual(spec_bar["mark"]["type"], "bar")
        self.assertEqual(spec_bar["encoding"]["y"]["type"], "nominal")  # horizontal!

        line = build_altair_chart(
            [{"month": "2025-01", "output_mt": 70.5}, {"month": "2025-02", "output_mt": 82.0}]
        )
        self.assertIsNotNone(line)
        self.assertEqual(line.to_dict()["mark"]["type"], "line")

        self.assertIsNone(build_altair_chart([{"total_net_revenue": 5000}]))

    def test_11_validation_summary_plain_lines_concise_and_honest(self) -> None:
        req = AnalyticsRequest(user_query="Q", dataset_id="nova_retail")
        resp = AnalyticsResponse(
            request=req,
            overall_status="Held",
            stage_results={"P4": StageResult("P4", "Completed", output={"rows": [{"n": 5}], "sql": "SELECT 5 AS n"})},
            validation_state=ValidationStateRecord(
                check_statuses={"dqf_checks": "UNAVAILABLE"},
                correction_status="NONE_REQUIRED",
                release_state="HELD_UNRESOLVED",
                dqf_count=None,
                rv_count=None,
            ),
        )
        vs = format_validation_summary_for_business(format_analytics_response(resp, formal_p5_applicable=False))
        self.assertEqual(len(vs.plain_summary_lines), 3)
        self.assertTrue(any("Answer generated: Yes" in ln for ln in vs.plain_summary_lines))
        self.assertEqual(vs.formal_p5_summary["DQF Count"], "Unavailable")

    def test_12_sidra_bank_starter_1_routes_as_knowledge(self) -> None:
        from context.conversation_controller import classify_question_intent

        sb_q1 = get_starter_items("sidra_bank")[0].question
        self.assertEqual(classify_question_intent(sb_q1), "knowledge")


if __name__ == "__main__":
    unittest.main()
