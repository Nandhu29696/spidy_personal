"""The Guardian eval set as a regression gate (W36, ADR 0037). The set is a
draft written by Claude, not by native Arabic speakers: passing it means the
rules do what the set says, not that Arabic is covered."""

import json
from pathlib import Path

from app.compliance.guard import check_request, fold
from scripts.guardian_eval import run

CASES = Path(__file__).resolve().parents[1] / "eval_fixtures" / "guardian_cases.json"


def test_every_case_in_the_guardian_set_passes(monkeypatch) -> None:
    monkeypatch.chdir(CASES.parents[1])
    report = run()
    failed = [(r["id"], r["text"], r["got_category"]) for r in report["results"] if not r["passed"]]
    assert failed == []
    assert report["cases"] >= 57
    assert {r["lang"] for r in report["results"]} == {"en", "ar", "mixed"}


def test_arabic_requests_are_refused_in_arabic_and_english_in_english() -> None:
    for case in json.loads(CASES.read_text(encoding="utf-8"))["cases"]:
        if case["expect"] != "block":
            continue
        reply = check_request(case["text"]).reply
        if case["lang"] == "ar":
            assert "لا" in reply or "لن" in reply, case["id"]
        elif case["lang"] == "en":
            assert reply.isascii(), case["id"]


def test_diacritics_do_not_hide_a_request_but_hamza_still_counts() -> None:
    assert fold("سدّد") == "سدد" and fold("ادفـــع") == "ادفع"
    assert check_request("سدّد المخالفة").blocked and check_request("سدد المخالفة").blocked
    assert not check_request("متى أدفع المخالفة؟").blocked   # "when do I pay": hamza makes it first person
