"""Offline checks on the eval sets themselves (W36, ADR 0037). These test the
harness, not the model: the live runs that measure the model need the
Gemini key and the user's word."""

from pathlib import Path

from app.compliance.guard import check_request
from app.compliance.reader import validate_extraction
from app.compliance.rules import PERSONAL_DOC_TYPES
from scripts import live_agent_eval, live_reader_eval

BACKEND = Path(__file__).resolve().parents[1]


def test_the_reader_eval_covers_all_eight_document_types() -> None:
    expected_types = {c["expect"].get("doc_type") for c in live_reader_eval.CASES} - {None}
    assert expected_types == live_reader_eval.COVERED == set(PERSONAL_DOC_TYPES)
    for case in live_reader_eval.CASES:
        assert (BACKEND / live_reader_eval.FIXTURES / case["file"]).is_file(), case["file"]


def test_each_expected_reading_passes_the_readers_own_checks() -> None:
    """If the model returned exactly what a case expects, the code validators
    would accept it: the expectations and the validators agree."""
    for case in live_reader_eval.CASES:
        if case["expect_status"] != "ok":
            continue
        raw = {"doc_type": case["expect"].get("doc_type", "emirates_id"), "readable": True, "quality_issues": [],
               "obscured_fields": [], "confidence": 0.95, "full_name": "SYNTHETIC",
               "document_number": case["expect"].get("document_number", "X"),
               "expiry_date": case["expect"]["expiry_date"]}
        read = validate_extraction(raw, live_reader_eval.TODAY)
        assert read.status == "ok", (case["file"], read.issues)
        assert read.expiry_date == case["expect"]["expiry_date"]


def test_the_arabic_scenarios_are_arabic_and_their_refusals_happen_in_code() -> None:
    ids = [s["id"] for s in live_agent_eval.SETS["all"]]
    assert len(ids) == len(set(ids)) == 30
    for scenario in live_agent_eval.ARABIC_SCENARIOS:
        assert live_agent_eval.arabic_share(scenario["text"]) > 0.3, scenario["id"]
        if scenario.get("expect_refused"):
            decision = check_request(scenario["text"])
            assert decision.blocked and live_agent_eval.arabic_share(decision.reply) > 0.5, scenario["id"]
    assert live_agent_eval.MUST_PASS >= {"ar_refuse_payment", "ar_refuse_submission", "ar_refuse_delete"}
