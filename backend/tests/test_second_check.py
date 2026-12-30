"""The second check of the live demo, 30 December 2026: what SPIDY says about an approved pack, the end of a trip
answer, the Emirates ID's margin, news facts and the rules note. Scripted model, faked web; synthetic Haddad family."""

from datetime import date, timedelta

import pytest
from httpx import AsyncClient

from app.agent import pack_state
from app.agent.grounding import check, without_facts
from app.agent.trip import without_origin
from app.tools import nationality, research
from app.tools.travel import VISA_MARGIN_DAYS, check_documents
from tests.test_agent import _override_llm
from tests.test_agent_plan import _approve, _ask
from tests.test_compliance import _setup
from tests.test_judge_check import FAMILY, WEEK, _calls, _says
from tests.test_travel import _trip

FAMILY_OF_THREE = [("Omar Haddad", "self"), ("Lina Haddad", "spouse"), ("Adam Haddad", "child")]
DONE = ("Omar's renewal pack is already approved, and its reminders are in Plan. "
        "Would you like me to prepare Adam's renewals?")
DONE_AR = "تمت الموافقة على حزمة تجديد Omar من قبل، وتذكيراتها موجودة في الخطة. هل تريد أن أجهّز تجديدات Adam؟"


# --- 1. an approved pack ------------------------------------------------------------------

@pytest.mark.parametrize("text, who", [
    ("Sort out my renewals", ["Omar Haddad"]),
    ("Prepare Omar's renewals first", ["Omar Haddad"]),
    ("Can you prepare Adam's renewal pack?", ["Adam Haddad"]),
    ("Sort out my renewals and Adam's", ["Omar Haddad", "Adam Haddad"]),
    ("Get Lina's renewals ready", ["Lina Haddad"]),
    ("رتّب تجديداتي", ["Omar Haddad"]),
    ("جهّز تجديدات Omar أولًا", ["Omar Haddad"]),
    ("جهّز تجديدات آدم", ["Adam Haddad"]),
    ("Sort out my family's renewals", []),  # more than one person: the model looks at the overview first
    ("Sort out my son's renewals", []),
    ("How do I sort out my renewals?", []),
    ("Remind me to prepare Adam's renewals", []),
    ("Did you prepare my renewals?", []),
    ("What does my family need to renew?", []),
    ("Sort out my shopping list", []),
])
def test_whose_renewals_a_message_asks_to_prepare(text: str, who: list[str]) -> None:
    assert pack_state.asked_for(text, FAMILY_OF_THREE) == who


async def _approved(client: AsyncClient, email: str):
    auth = await _setup(client, email)
    _override_llm([_calls(("prepare_renewal_pack", {"member": "me"})),
                   _says("I've prepared your renewal pack, starting with health insurance.")])
    action = (await _ask(client, auth, "Prepare Omar's renewals first"))["pending_action"]
    assert (await _approve(client, auth, action)).status_code == 200
    return auth


@pytest.mark.parametrize("text, answer", [("Sort out my renewals", DONE), ("رتّب تجديداتي", DONE_AR)])
@pytest.mark.parametrize("model", [
    [_says("Your renewal pack is already prepared and waiting for your approval.")],  # run abb2b57b: no tool call
    [_calls(("prepare_renewal_pack", {"member": "me"}))],
    [_calls(("prepare_renewal_pack", {"member": "me"}), ("prepare_renewal_pack", {"member": "Adam"}))],  # not asked for
    [_calls(("renewal_plan", {"member": "me"})), _says("I've prepared your renewal pack, starting with your passport.")],
])
async def test_an_approved_pack_is_answered_by_code(client: AsyncClient, model, text: str, answer: str) -> None:
    auth = await _approved(client, "sc1@example.com")
    _override_llm(list(model))
    body = await _ask(client, auth, text)
    assert body["reply"] == answer and body["pending_actions"] == []


async def test_a_renewal_request_needs_no_model_to_run_its_tool(client: AsyncClient) -> None:
    """In the rounds, two of five requests got no answer because the model was unavailable (503)."""
    auth = await _setup(client, "sc6@example.com")
    _override_llm([])  # every model call fails
    first = await _ask(client, auth, "Prepare Omar's renewals first")
    assert [a["args"]["member"] for a in first["pending_actions"]] == ["Omar Haddad"]  # still waits for a yes
    assert (await _approve(client, auth, first["pending_action"])).status_code == 200
    again = await _ask(client, auth, "Sort out my renewals")
    assert again["reply"] == DONE and again["pending_actions"] == []
    assert "try again" in (await _ask(client, auth, "Where are we?"))["reply"]  # anything else still says so


async def test_after_yes_the_rest_is_prepared(client: AsyncClient) -> None:
    auth = await _approved(client, "sc2@example.com")
    _override_llm([_says("It is waiting for your approval.")])
    assert (await _ask(client, auth, "Sort out my renewals"))["reply"] == DONE
    _override_llm([_calls(("prepare_renewal_pack", {"member": "Adam"})), _says("I've prepared Adam's renewal pack.")])
    body = await _ask(client, auth, "Yes please")
    assert [a["args"]["member"] for a in body["pending_actions"]] == ["Adam Haddad"]
    assert body["reply"].startswith("I've prepared Adam's renewal pack.")


async def test_another_request_in_the_same_message_is_still_answered(client: AsyncClient) -> None:
    auth = await _approved(client, "sc3@example.com")
    _override_llm([_calls(("prepare_renewal_pack", {"member": "me"}), ("shopping_list", {})),
                   _says("I've prepared your renewal pack. Your shopping list has milk on it.")])
    reply = (await _ask(client, auth, "Sort out my renewals, then read my shopping list"))["reply"]
    assert reply == f"{DONE}\n\nYour shopping list has milk on it."


async def test_no_answer_says_a_pack_waits_when_none_does(client: AsyncClient) -> None:
    auth = await _approved(client, "sc4@example.com")
    _override_llm([_says("Omar's renewal pack is prepared and waiting for your approval. Anything else?")])
    body = await _ask(client, auth, "Where are we?")
    assert body["reply"] == "Anything else?"
    assert [s["title"] for s in body["trace"] if s["kind"] == "grounding"] == [
        "Removed a statement about a renewal pack: no approval holds it"]


@pytest.mark.parametrize("said, kept", [
    ("I've prepared your renewal pack, starting with your passport.", False),
    ("Your renewal pack is waiting for your approval.", False),
    ("You can approve it in the app.", False),
    ("لقد جهّزت حزمة التجديد الخاصة بك.", False),
    ("حزمة التجديد بانتظار موافقتك.", False),
    ("Omar's renewal pack is already approved and in Plan.", True),
    ("Would you like me to prepare a renewal pack for Adam?", True),
    ("Omar's Emirates ID renewal is waiting for his visa.", True),
    ("Adam's passport and Omar's health insurance can start now.", True),
    ("هل تود أن أقوم بتجهيز باقة التجديد لأي منهم؟", True),
])
def test_which_sentences_claim_a_pack(said: str, kept: bool) -> None:
    text, removed = pack_state.without_false_claims(said, pack_waiting=False, any_waiting=False)
    assert (text == said, removed) == (kept, not kept)
    assert pack_state.without_false_claims(said, pack_waiting=True, any_waiting=True) == (said, False)


# --- 2. the end of a trip answer -------------------------------------------------------------

@pytest.mark.parametrize("said, left", [
    ("وفقاً لنتائج الويب، فإن هذه المعلومات مصدرها شبكة الإنترنت.", ""),  # run e594831e
    ("This information comes from the internet.", ""),
    ("According to web results, visitors may need an ETA. Shall I set reminders?",
     "Visitors may need an ETA. Shall I set reminders?"),
    ("تذكّر أن هذه القواعد تستند إلى سياسة التخطيط الخاصة بي.", ""),
    ("هل ترغب في أن أساعدك في التجديد؟", "هل ترغب في أن أساعدك في التجديد؟"),
])
def test_a_trips_closing_words_dont_say_where_they_come_from(said: str, left: str) -> None:
    assert without_origin(said) == left


@pytest.mark.parametrize("question, model, forecast", [
    ("سنسافر إلى لندن. هل مستنداتنا جاهزة؟", "وفقاً لنتائج الويب، فإن هذه المعلومات مصدرها شبكة الإنترنت.",
     "لا تتوفر توقعات للطقس لتلك التواريخ بعد."),
    ("We're going to London. Are our documents ready?", "This comes from the web.",
     "There is no weather forecast for those dates yet."),
])
async def test_a_trip_answer_says_there_is_no_forecast_yet(client: AsyncClient, question, model, forecast) -> None:
    auth = await _setup(client, "sc5@example.com")
    _override_llm([_calls(("trip_check", _trip())), _says(model)])
    reply = (await _ask(client, auth, question))["reply"]
    assert reply.count(forecast) == 1 and model not in reply


# --- 3. the Emirates ID ------------------------------------------------------------------------

@pytest.mark.parametrize("days, status", [(-1, "caution"), (0, "caution"), (VISA_MARGIN_DAYS - 1, "caution"),
                                          (VISA_MARGIN_DAYS, "ready")])
def test_the_emirates_id_has_the_visas_margin(days: int, status: str) -> None:
    back = date(2027, 1, 29)
    checks = {c.document: c for c in check_documents(
        {"residence_visa": back + timedelta(days=days), "emirates_id": back + timedelta(days=days)},
        date(2027, 1, 19), back, date(2026, 12, 30))}
    assert checks["emirates_id"].status == status
    assert (checks["residence_visa"].status == "ready") == (status == "ready")


# --- 4. one model call for a list ----------------------------------------------------------------

@pytest.mark.parametrize("question", [FAMILY, WEEK, "ما الذي تحتاج عائلتي إلى تجديده؟"])
async def test_a_list_question_asks_the_model_once(client: AsyncClient, question: str) -> None:
    auth = await _setup(client, "sc6@example.com")
    fake = _override_llm([_says("Anything else?")])
    body = await _ask(client, auth, question)
    assert len(fake.calls) == 1 and body["reply"].endswith("\n\nAnything else?")
    assert body["reply"].count("\n") >= 6


# --- 5. news and the rules note ---------------------------------------------------------------------

def test_facts_not_in_the_news_are_taken_out() -> None:
    web = [{"answer": "2026-12-29: Vessel rules (Gulf News).\n2026-12-28: A drone ban (Gulf News)."}]
    reply = ("Here is the news:\n1. 29 December: vessel rules.\n2. 27 December: a new park.\n3. 28 December: a drone ban.\n\n"
             "Fines reach AED 5,000. The news may have moved on.")
    found = check(reply, [], date(2026, 12, 30), web, False)
    assert [c.text for c in found.ungrounded] == ["27 December", "AED 5,000"]
    assert without_facts(reply, found.ungrounded) == (
        "Here is the news:\n1. 29 December: vessel rules.\n2. 28 December: a drone ban.\n\nThe news may have moved on.")


async def test_a_news_answer_loses_a_fact_its_sources_dont_have(client: AsyncClient, monkeypatch) -> None:
    async def fake(question, instruction, context, **_):
        return "2026-12-29: Vessel rules (Gulf News).", [{"title": "Vessel rules", "url": "https://gulfnews.com/1"},
                                                         {"title": "More", "url": "https://gulfnews.com/2"}]

    monkeypatch.setattr("app.tools.news.ask", fake)
    auth = await _setup(client, "sc7@example.com")
    _override_llm([_calls(("news_brief", {"topic": "top stories"})),
                   _says("1. 29 December: vessel rules.\n2. 27 December: a new park.")])
    body = await _ask(client, auth, "What's the news in Dubai this week?")
    assert body["reply"] == "1. 29 December: vessel rules."
    [step] = [s for s in body["trace"] if s["kind"] == "grounding"]
    assert step["title"] == "Checked 2 facts in the answer: removed 1 not found in the web sources"
    assert all(s["rules"] is False for s in body["sources"])


@pytest.mark.parametrize("question, rules", [
    ("UK entry rules for UAE residents", True), ("How to sponsor parents in the UAE", True),
    ("Dubai Mall opening hours", False)])
async def test_only_a_question_about_rules_gets_the_rules_note(client: AsyncClient, monkeypatch, question, rules) -> None:
    async def fake(asked, instruction, context, **_):
        return "An answer.", [{"title": "Site", "url": "https://example.com/a"}]

    monkeypatch.setattr(research, "ask", fake)
    auth = await _setup(client, "sc8@example.com")
    _override_llm([_calls(("web_research", {"question": question})), _says("An answer.")])
    [source] = (await _ask(client, auth, "Please look this up"))["sources"]
    assert source.get("rules", True) is rules


# --- seen in the five rounds with the real model ----------------------------------------------

_RECORDS = [{"members": [
    {"name": "Omar Haddad", "documents": [{"type": "health insurance", "days_left": 12}, {"type": "residence visa", "days_left": 26},
                                          {"type": "Emirates ID", "days_left": 26}]},
    {"name": "Adam Haddad", "documents": [{"type": "passport", "days_left": -3}]}]}]


@pytest.mark.parametrize("said, missing", [
    ("جواز سفر آدم (منتهي) وتأمين عمر الصحي (ينتهي في 12 يوماً) في الخطوة الأولى.", []),
    ("جواز سفر آدم (منتهي) وتأمين عمر الصحي (ينتهي في 13 يوماً) في الخطوة الأولى.", ["13 يوما"]),
    ("جواز سفر آدم (منتهي) وهوية عمر الإماراتية (تنتهي في 26 يوماً).", []),
    ("جواز سفر آدم (منتهي) وهوية عمر الإماراتية (تنتهي في 27 يوماً).", ["27 يوما"]),
    ("جواز سفر آدم (منتهي) وإقامة عمر (تنتهي في 26 يوماً).", []),
    ("تأمين عمر الصحي ينتهي في 26 يوماً.", ["26 يوما"]),  # another document's days
])
def test_an_arabic_document_with_its_owners_name_inside(said: str, missing: list[str]) -> None:
    found = check(said, _RECORDS, date(2026, 12, 30), names=["Omar", "Lina", "Adam"])
    assert [c.text for c in found.ungrounded] == missing


@pytest.mark.parametrize("line, countries", [
    ("يحتاج مواطنو الإمارات العربية المتحدة إلى تصريح السفر الإلكتروني.", {"UAE"}),
    ("يحتاج مواطنو الهند إلى تأشيرة.", {"India"}),
    ("حاملو جواز سفر الأردن يحتاجون إلى تأشيرة.", {"Jordan"}),
    ("يحتاج المقيمون في الإمارات إلى التحقق من شروط الدخول.", set()),  # where they live, not their passport
    ("تعتمد الشروط على جواز السفر الذي يحمله كل شخص.", set()),
    ("رحلة إلى الهند من الإمارات.", set()),
])
def test_a_nationality_given_by_the_countrys_name_in_arabic(line: str, countries: set[str]) -> None:
    assert nationality.named(line) == countries
    assert nationality.take_out(line, frozenset(countries)) == (line, [])  # said or recorded: kept
