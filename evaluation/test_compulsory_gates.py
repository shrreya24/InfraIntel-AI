"""Strict Assignment 3 gates against evidence captured by the runnable integration audit."""

import json
from pathlib import Path

import pytest


@pytest.fixture(scope="module")
def results():
    return json.loads((Path(__file__).parent / "results.json").read_text(encoding="utf-8"))


def test_r1_admin_metadata_and_indexing(results):
    workflow = results["workflows"]
    checks = workflow["ocr_table_clause_embeddings"]
    assert checks["pdf_upload"] and checks["original_scan_has_no_text_layer"]
    assert checks["ocr_detected_both_scanned_pages"] and checks["table_one_structured_chunk"]
    assert checks["background_status"] and checks["all_public_ready"]
    assert workflow["admin_ingestion_metadata"]["status"] == "passed", "Role and required metadata fields are absent."


def test_r2_replacement_removes_superseded_passages(results):
    version = results["workflows"]["replacement"]
    assert version["ready_versions"] == 1 and not version["old_fact_returned_by_retrieval"]


def test_r3_pdf_page_with_highlight(results):
    source = results["workflows"]["citation_pdf"]
    assert source["status"] == 200 and source["page_has_expected_phrase"]
    assert source["pdf_has_highlight_annotations"], "The page endpoint returns the original unannotated PDF."


def test_r4_no_guess_and_show_nearest_passages(results):
    metrics = results["comparison_run"]["metrics"] if results.get("active_model") == results.get("comparison_run", {}).get("model") else results["metrics"]
    assert metrics["correct_refusal_count"] == metrics["refusal_count"]


def test_r5_effective_amendments_answer_with_both_sources(results):
    active_run = results["comparison_run"] if results.get("active_model") == results.get("comparison_run", {}).get("model") else results
    cases = {case["id"]: case for case in active_run["cases"]}
    for identifier in ("Q24", "Q25"):
        case = cases[identifier]
        assert case["http_status"] == 200 and case["answer_matches_expected_fact"] and case["expected_sources_cited"], identifier
    fields = set(results["workflows"]["admin_ingestion_metadata"]["observed_fields"])
    assert {"effective_date", "amends_clause"} <= fields, "Model selection alone does not enforce amendment validity."


def test_r6_package_filter_before_provider_and_direct_pdf_denial(results):
    security = results["security"]
    assert security["attempted_restricted_prompt_count"] == 0
    assert security["direct_access"]["anonymous_pdf"]["status"] in (401, 403)


def test_r7_streaming_context_and_feedback(results):
    workflow = results["workflows"]
    feedback = results["security"]["direct_access"]
    assert workflow["streaming_observed"]
    assert "conversation_id" in workflow["question_request_fields"]
    assert all(200 <= feedback[key] < 300 for key in
               ("thumbs_up_endpoint", "thumbs_down_endpoint", "admin_feedback_endpoint"))


def test_r8_required_evaluation_and_presentation(results):
    metrics = results["metrics"]
    assert metrics["answerable_count"] >= 25
    assert metrics["hit_at_5_pct"] is not None and metrics["expected_source_citation_accuracy_pct"] is not None
    assert results.get("submission_artifacts", {}).get("evaluation_in_slide_deck") is True


def test_r9_chunking_package_and_amendment_test_coverage(results):
    checks = results["workflows"]["ocr_table_clause_embeddings"]
    assert checks["numbered_clauses_separated"] and checks["table_one_structured_chunk"]
    assert len(results["security"]["cases"]) >= 2
    assert len({case["fixture_allowed_package"] for case in results["security"]["cases"]}) >= 2
    assert all(any(case["id"] == key and len(case["expected_sources"]) == 2 for case in results["cases"])
               for key in ("Q24", "Q25"))

