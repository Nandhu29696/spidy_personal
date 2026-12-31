"""The grounding check on replies (W36, ADR 0037): dates, amounts, day counts
and percentages in the model's answer, looked up in what SPIDY gave it.
Synthetic data; the model is scripted."""

from datetime import date, timedelta
from decimal import Decimal

import pytest
from httpx import AsyncClient

from app.agent.grounding import check, claims
from app.compliance.service import uae_today
from app.providers.llm import LLMResponse, ToolCall
from tests.test_agent import _override_llm
from tests.test_agent_plan import _ask, _pack
from tests.test_compliance import _setup
from tests.test_household import _owner

TODAY = date(2026, 12, 11)


def test_facts_are_found_in_english_and_arabic_forms() -> None:
    found = {(c.kind, c.value) for c in claims(
        "Adam's passport expired on 2026-12-08, 3 days ago. Renew by 11/03/2027 or March 11. "
        "Groceries cost AED 1,792.50, 18% more; the fine is 120 dirhams.")}
    assert found == {
        ("date", (2026, 12, 8)), ("date", (2027, 3, 11)), ("date", (None, 3, 11)), ("days", (Decimal(3),)),
        ("amount", (Decimal("1792.50"),)), ("amount", (Decimal(120),)), ("percent", (Decimal(18),))}
    arabic = {(c.kind, c.value) for c in claims("ينتهي جواز آدم في ١١ مارس ٢٠٢٧، بعد ٩٠ يومًا. الرسوم ٥٠٠ درهم.")}
    assert arabic == {("date", (2027, 3, 11)), ("days", (Decimal(90),)), ("amount", (Decimal(500),))}
    assert claims("Your visa is fine. Lina's insurer is Daman.") == []
    assert claims("Meet on 31 February") == []                      # not a real day


def test_each_claim_is_looked_up_in_the_sources() -> None:
    tool = {"members": [{"name": "Adam", "doc": "passport", "expiry_date": "2026-12-08", "days_left": -3}],
            "spend": {"groceries": 1792.5, "change_pct": 17.6}}
    good = check("Adam's passport expired on 8 December, 3 days ago; groceries were AED 1,792.50 (18% up).",
                 [tool], TODAY)
    assert (len(good.claims), good.ungrounded) == (4, [])
    bad = check("It expires on 9 December 2026, in 30 days, and costs 350 AED.", [tool], TODAY)
    assert [c.text for c in bad.ungrounded] == ["9 December 2026", "350 AED", "30 days"]
    assert check("Today is 11 December.", [], TODAY).ungrounded == []          # today always counts
    assert check("As you said, 14 days.", ["Remind me in 14 days"], TODAY).ungrounded == []  # the user's own words


async def test_the_turn_records_what_was_not_found(client: AsyncClient, db_session) -> None:
    me = await _owner(client, "gr1@example.com")
    today = uae_today()
    _override_llm([
        LLMResponse(text=None, tool_calls=[ToolCall(call_id="c1", name="datetime_now", args={})]),
        LLMResponse(text=f"Today is {today.isoformat()}. Your visa expires on 1 January 2031, in 400 days.",
                    tool_calls=[]),
        LLMResponse(text="Your visa is in good order.", tool_calls=[]),
    ])
    turn = (await me.send("POST", me.h("/agent/messages"), {"text": "When does my visa expire?"})).json()
    [step] = [s for s in turn["trace"] if s["kind"] == "grounding"]
    assert step["agent"] == "guardian" and step["title"].endswith("2 not found in SPIDY's records")
    assert step["detail"]["claims"] == 3 and step["detail"]["grounded"] == 1
    assert [u["text"] for u in step["detail"]["ungrounded"]] == ["1 January 2031", "400 days"]
    assert turn["reply"].startswith("Today is")                        # a measurement: the reply is unchanged

    plain = (await me.send("POST", me.h("/agent/messages"), {"text": "Is my visa fine?"})).json()
    assert not [s for s in plain["trace"] if s["kind"] == "grounding"]  # nothing checkable, no step
    refused = (await me.send("POST", me.h("/agent/messages"), {"text": "Pay the Salik fine"})).json()
    assert not [s for s in refused["trace"] if s["kind"] == "grounding"]


# --- "Prepare Omar's renewals first", live on 30 December 2026: right day counts reported as not found.
# The turn held the expiry dates (records) and the pack, not the number of days.

DAY = date(2026, 12, 30)
RECORDS = [
    "Household records that match this message:\n"
    "- [document] Document: Omar Haddad's health insurance, expires 2027-01-11\n"
    "- [document] Document: Omar Haddad's residence visa, expires 2027-01-25\n"
    "- [document] Document: Omar Haddad's Emirates ID, expires 2027-01-25\n"
    "- [document] Document: Omar Haddad's car insurance, expires 2027-08-27",
    "Prepare Omar's renewals first",
    {"status": "waiting_for_approval", "summary": "I've prepared a renewal pack for Omar Haddad: health insurance, "
                                                  "residence visa and Emirates ID, in that order, with 3 reminders."},
]
ANSWER = ("1. Health insurance: expires in 12 days\n"
          "2. Residence visa: expires in 26 days\n"
          "3. Emirates ID: expires in 26 days")
ANSWER_AR = ("1. التأمين الصحي: ينتهي خلال ١٢ يومًا\n"
             "2. تأشيرة الإقامة: تنتهي خلال ٢٦ يومًا\n"
             "3. الهوية الإماراتية: تنتهي خلال ٢٦ يومًا")
ANSWER_DATES = ("1. Health insurance: expires on 11 January 2027\n"
                "2. Residence visa: expires on 25 January 2027\n"
                "3. Emirates ID: expires on January 25")


def _missing(reply: str, sources: list = RECORDS) -> list[str]:
    result = check(reply, sources, DAY, names=["Omar", "Lina", "Adam"], members=["Omar Haddad"])
    assert len(result.claims) == 3
    return [c.text for c in result.ungrounded]


@pytest.mark.parametrize("reply", [ANSWER, ANSWER_DATES, ANSWER_AR], ids=["days", "dates", "arabic"])
def test_right_expiries_are_found(reply: str) -> None:
    assert _missing(reply) == []


@pytest.mark.parametrize("old, new, missing", [
    # 27 is also the day in Omar's car insurance date: a part of a date proves nothing
    ("visa: expires in 26 days", "visa: expires in 27 days", ["27 days"]),
    ("insurance: expires in 12 days", "insurance: expires in 26 days", ["26 days"]),  # another document's count
    ("Emirates ID", "Car insurance", ["26 days"]),
    ("Emirates ID", "Passport", ["26 days"]),  # not in what SPIDY gave
    ("1. Health", "Adam's renewals:\n1. Health", ["12 days", "26 days", "26 days"]),
    ("Residence visa", "Lina's residence visa", ["26 days"]),
    ("Residence visa", "Sara's residence visa", ["26 days"]),  # nobody in this family
])
def test_a_wrong_number_document_or_person_is_not_found(old: str, new: str, missing: list[str]) -> None:
    assert old in ANSWER
    assert _missing(ANSWER.replace(old, new)) == missing


def test_a_wrong_expiry_in_arabic_or_as_a_date_is_not_found() -> None:
    assert _missing(ANSWER_AR.replace("٢٦", "٢٧", 1)) == ["27 يوم"]  # as the check reads it
    assert _missing(ANSWER_DATES.replace("25 January 2027", "26 January 2027")) == ["26 January 2027"]
    assert _missing(ANSWER_DATES.replace("25 January 2027", "11 January 2027")) == ["11 January 2027"]  # insurance's


def test_each_person_is_checked_against_their_own_documents() -> None:
    overview = {"members": [
        {"name": "Adam Haddad", "documents": [{"type": "residence visa", "days_left": 30}]},
        {"name": "Omar Haddad", "documents": [{"type": "residence visa", "days_left": 26}]}]}
    def missing(reply: str) -> list[str]:
        return [c.text for c in check(reply, [overview], DAY, names=["Omar", "Adam"]).ungrounded]
    assert missing("Omar's visa expires in 26 days. Adam's visa expires in 30 days.") == []
    assert missing("Omar's visa expires in 30 days. Adam's visa expires in 26 days.") == ["30 days", "26 days"]


async def test_the_live_answer_is_all_found_and_a_wrong_one_is_not(client: AsyncClient) -> None:
    """Through a whole turn, with the demo family and only the renewal pack called, as on the live site."""
    today = uae_today()
    auth = await _setup(client, "gr2@example.com")
    dates = ANSWER.replace("in 12 days", f"on {today + timedelta(days=12)}").replace(
        "in 26 days", f"on {today + timedelta(days=26)}")
    for reply, said in [(ANSWER, "6 facts in the answer: all found"), (ANSWER_AR, "6 facts in the answer: all found"),
                        (dates, "6 facts in the answer: all found"),
                        (ANSWER.replace("visa: expires in 26", "visa: expires in 27"), "1 not found"),
                        ("For Adam:\n" + ANSWER, "3 not found")]:
        _override_llm([LLMResponse(text=None, tool_calls=[_pack("Omar", "a")]), LLMResponse(text=reply, tool_calls=[])])
        turn = await _ask(client, auth, "Prepare Omar's renewals first, then tell me about them")
        [step] = [s for s in turn["trace"] if s["kind"] == "grounding"]
        assert said in step["title"], (reply, step)


def test_the_date_of_a_time_is_read() -> None:
    """A calendar item's "2027-01-04T16:00" proves "4 Jan", and nothing about another day."""
    sources = [{"items": [{"title": "Parent-teacher meeting", "at": "2027-01-04T16:00:00+04:00"}]}]
    assert check("The meeting is on Mon 4 Jan.", sources, date(2026, 12, 30)).ungrounded == []
    assert len(check("The meeting is on Tue 5 Jan.", sources, date(2026, 12, 30)).ungrounded) == 1
