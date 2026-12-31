"""The trip answer names every blocked or caution result of trip_check, whatever the model wrote.
Synthetic Haddad family; no network."""

from datetime import date, timedelta

import pytest
from httpx import AsyncClient

from app.agent.trip import _AR, _EN, findings, flagged, with_findings
from app.compliance.service import uae_today
from app.providers.llm import LLMResponse, ToolCall
from app.tools import build_default_registry
from app.tools.travel import check_documents
from tests.test_agent import _override_llm
from tests.test_travel import _ctx, _trip

ASK = "We're going to London. Are our documents ready, and what should we pack?"  # the model writes a part
OFFER = "Would you like me to prepare Adam's and Omar's renewals?"


def _words(day: date) -> str:
    return f"{day.day} {day:%B} {day.year}"


async def _turn(me, text: str, reply: str | None, args: dict | None = None):
    fake = _override_llm([
        LLMResponse(text=None, tool_calls=[ToolCall(call_id="t1", name="trip_check", args=args or _trip())]),
        LLMResponse(text=reply, tool_calls=[]),
    ])
    turn = await me.send("POST", me.h("/agent/messages"), {"text": text})
    assert turn.status_code == 200, turn.text
    return turn.json(), fake


async def test_a_visa_that_ends_on_the_day_they_return_is_in_the_answer(client: AsyncClient, db_session) -> None:
    """The reported case: Adam's visa runs out on the return date and the model left it out."""
    me, ctx = await _ctx(client, db_session, "ta1@example.com")
    body, fake = await _turn(me, ASK, "Pack warm coats.")
    back = uae_today() + timedelta(days=30)
    assert f"• Adam's residence visa (caution): expires on {_words(back)}, the day you return." in body["reply"]
    # And so is every other blocked or caution result, one line each, blocked first.
    result = await build_default_registry().invoke("trip_check", _trip(), ctx, db_session)
    lines = [line for line in body["reply"].split("\n") if line.startswith("• ")]
    found = flagged(result.data)
    assert len(found) >= 4 and len(lines) == len(found)
    for line, (name, check) in zip(lines, found, strict=True):
        assert line.startswith(f"• {name.split()[0]}'s {check['label']} ({check['status']}): ")
        assert _words(date.fromisoformat(check["expiry_date"])) in line
    assert ["(blocked)" in line for line in lines] == sorted(("(blocked)" in line for line in lines), reverse=True)
    assert body["reply"].startswith("Not ready yet for London, ")
    assert body["reply"].endswith(f"Pack warm coats.\n\n{OFFER}")
    # The model is told not to write this part, and the Guardian checked the dates in it.
    assert "Do not repeat" in next(t.tool_response for t in fake.calls[1] if t.role == "tool")["note"]
    [check] = [s for s in body["trace"] if s["kind"] == "grounding"]
    assert check["detail"]["ungrounded"] == [] and check["detail"]["claims"] >= len(found)


@pytest.mark.parametrize("reply", [None, ""])
async def test_the_list_is_given_even_when_the_model_writes_nothing(client: AsyncClient, db_session, reply) -> None:
    me, _ = await _ctx(client, db_session, f"ta2{reply}@example.com")
    body, _ = await _turn(me, ASK, reply)
    assert "Adam's residence visa (caution)" in body["reply"] and "don't have a response" not in body["reply"]


async def test_a_trip_with_nothing_to_flag_keeps_the_models_words(client: AsyncClient, db_session) -> None:
    me, _ = await _ctx(client, db_session, "ta3@example.com")
    body, fake = await _turn(me, ASK, "Lina is ready to go.", _trip(travellers=["Lina"]))
    assert body["reply"] == "Lina is ready to go."
    assert "note" not in next(t.tool_response for t in fake.calls[1] if t.role == "tool")


async def test_an_arabic_question_gets_the_list_in_arabic(client: AsyncClient, db_session) -> None:
    me, _ = await _ctx(client, db_session, "ta4@example.com")
    body, _ = await _turn(me, "سنسافر إلى لندن. هل مستنداتنا جاهزة وماذا نحضر معنا؟", "أحضر معطفًا.")
    assert "• تأشيرة الإقامة، Adam (تنبيه): تنتهي في " in body["reply"] and "في يوم العودة نفسه" in body["reply"]
    assert "expires" not in body["reply"] and body["reply"].endswith("أحضر معطفًا.\n\nهل تريد أن أجهّز تجديدات Adam وOmar؟")


# --- the sentences --------------------------------------------------------------

TODAY = date(2026, 12, 30)
DEPART, BACK = date(2027, 1, 19), date(2027, 1, 29)


def _result(docs: dict[str, date], depart: date = DEPART, back: date = BACK, name: str = "Adam Haddad") -> dict:
    checks = [vars(c) for c in check_documents(docs, depart, back, TODAY)]
    return {"destination": "London", "depart_date": depart.isoformat(), "return_date": back.isoformat(),
            "travellers": [{"name": name, "checks": checks}]}


def test_every_rule_that_can_flag_has_a_sentence_in_both_languages() -> None:
    day = timedelta(days=1)
    cases = [
        _result({"passport": TODAY - day, "residence_visa": BACK - day, "emirates_id": BACK - day}),
        _result({"passport": DEPART - day, "residence_visa": BACK, "emirates_id": BACK}),
        _result({"passport": BACK - day, "residence_visa": BACK + 2 * day}),
        _result({"passport": BACK + day, "residence_visa": BACK + 400 * day}, back=DEPART + 200 * day),
        _result({"passport": BACK + 100 * day}),
    ]
    found = [c for r in cases for _, c in flagged(r)]
    assert {c["code"] for c in found} == set(_EN) == set(_AR)
    for r in cases:
        for lang in ("en", "ar"):
            listed = findings([r], lang)
            assert listed.count("\n") == len(flagged(r)) and "{" not in listed


def test_a_rule_without_a_sentence_is_still_told() -> None:
    result = _result({"residence_visa": BACK})
    for _, c in flagged(result):
        c["code"] = "a_new_rule"
    assert "It expires on 2027-01-29, the day you return." in findings([result])


def test_one_trip_checked_person_by_person_is_one_list() -> None:
    adam, omar = _result({"residence_visa": BACK}), _result({"residence_visa": BACK - timedelta(days=4)}, name="Omar Haddad")
    listed = findings([adam, adam, omar])
    assert listed.split("\n") == [
        "Not ready yet for London, 19 January 2027 to 29 January 2027:",
        "• Omar's residence visa (blocked): expires on 25 January 2027, before you are back. Renew it before you "
        "travel, or you may not be able to re-enter on it.",
        "• Adam's residence visa (caution): expires on 29 January 2027, the day you return. Consider renewing it first."]
    assert findings([{"error": "missing_dates"}]) == ""


def test_lines_the_model_copied_are_not_said_twice() -> None:
    listed = findings([_result({"residence_visa": BACK})])
    assert with_findings(f"{listed}\n\nHave a good trip.", listed) == f"{listed}\n\nHave a good trip."
