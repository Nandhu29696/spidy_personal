"""The grounding check on replies (W36, ADR 0037): dates, amounts, day counts
and percentages in the model's answer, looked up in what SPIDY gave it.
Synthetic data; the model is scripted."""

from datetime import date
from decimal import Decimal

from httpx import AsyncClient

from app.agent.grounding import check, claims
from app.compliance.service import uae_today
from app.providers.llm import LLMResponse, ToolCall
from tests.test_agent import _override_llm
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
