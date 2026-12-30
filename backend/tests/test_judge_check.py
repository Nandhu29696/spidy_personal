"""The points of the judge check of 30 December 2026: guessed nationalities, a trip's weather, a pack approved twice,
complete lists, signed emails, broken words and time limits. Scripted model, faked web; synthetic Haddad family."""

import asyncio
from datetime import date, timedelta

import httpx
import pytest
from httpx import AsyncClient
from sqlalchemy import select

from app.agent import arabic, lists
from app.compliance.service import uae_today
from app.core.config import get_settings
from app.db.models.compliance import FamilyMember
from app.db.models.household import Task
from app.db.models.reminder import Reminder
from app.providers import tavily
from app.providers.gemini import GeminiProvider, join_parts
from app.providers.llm import ConversationTurn, LLMResponse, ToolCall, ToolDeclaration
from app.tools import build_default_registry, nationality, research, weather
from app.tools.placeholders import left_in, sign
from tests.test_agent import _override_llm
from tests.test_agent_plan import _approve, _ask, _pack
from tests.test_compliance import _setup
from tests.test_household import _owner
from tests.test_travel import _trip
from tests.test_weather_research import _ctx, _open_meteo

LONDON = "We're going to London. Are our documents ready?"
FAMILY = "What does my family need to renew?"
WEEK = "What's coming up this week?"
FAMILY_AR = "ما الذي تحتاج عائلتي إلى تجديده؟"


def _calls(*calls: tuple[str, dict]) -> LLMResponse:
    return LLMResponse(text=None, tool_calls=[ToolCall(call_id=str(n), name=name, args=args)
                                              for n, (name, args) in enumerate(calls)])


def _says(text: str | None) -> LLMResponse:
    return LLMResponse(text=text, tool_calls=[])


async def _turn(me, text: str, *responses: LLMResponse):
    fake = _override_llm(list(responses))
    r = await me.send("POST", me.h("/agent/messages"), {"text": text})
    assert r.status_code == 200, r.text
    return r.json(), fake


@pytest.fixture
def asked(monkeypatch) -> list[str]:
    """The questions that reach the web search; nothing leaves the test."""
    seen: list[str] = []

    async def fake(question, instruction, context, **_):
        seen.append(question)
        return "Many visitors need a visa or an ETA.", [{"title": "GOV.UK", "url": "https://www.gov.uk/check-uk-visa"}]

    monkeypatch.setattr(research, "ask", fake)
    return seen


# --- 1. no guessed nationality -------------------------------------------------

@pytest.mark.parametrize("question, sent", [
    ("UK entry rules for UAE residents holding Indian passports", "UK entry rules for UAE residents holding passports"),
    ("UK entry rules for an Indian passport holder living in the UAE",
     "UK entry rules for a passport holder living in the UAE"),
    ("UK visa rules for Indians living in the UAE", "UK visa rules for people living in the UAE"),
    ("UK rules for nationals of India", "UK rules for nationals"),
    ("شروط دخول بريطانيا لحاملي جواز السفر الهندي", "شروط دخول بريطانيا لحاملي جواز السفر"),
    ("UK entry rules for UAE residents", "UK entry rules for UAE residents"),
    ("best Indian food in Dubai", "best Indian food in Dubai"),
    ("visa for a trip to India from the UAE", "visa for a trip to India from the UAE"),
])
def test_a_search_loses_only_a_nationality_nobody_gave(question: str, sent: str) -> None:
    assert nationality.strip(question, frozenset()) == sent
    assert nationality.strip(question, nationality.named(question)) == question  # the user said it


async def test_a_guessed_nationality_reaches_neither_the_search_nor_the_answer(client: AsyncClient, asked) -> None:
    me = await _owner(client, "jc1@example.com")
    body, _ = await _turn(
        me, LONDON, _calls(("trip_check", _trip())),
        _calls(("web_research", {"question": "UK entry rules for UAE residents holding Indian passports"})),
        _says("Indian nationals living in the UAE generally need a visitor visa for the UK. Allow a few weeks."))
    assert asked == ["UK entry rules for UAE residents holding passports"]
    assert "Indian" not in body["reply"] and body["reply"].endswith("Allow a few weeks.")
    assert "Entry rules depend on the passport each person holds: check GOV.UK" in body["reply"]
    [check] = [s for s in body["trace"] if s["kind"] == "grounding"]
    assert {"kind": "nationality", "text": "India"} in check["detail"]["ungrounded"]
    assert "all found" not in check["title"] and "nationality" in check["title"]


async def test_a_nationality_the_user_said_or_a_record_holds_is_kept(client: AsyncClient, db_session, asked) -> None:
    me = await _owner(client, "jc2@example.com")
    search = _calls(("web_research", {"question": "UK entry rules for Indian passport holders"}))
    answer = _says("Indian nationals need a visitor visa.")
    body, _ = await _turn(me, "We hold Indian passports. Do we need a visa for London?", search, answer)
    assert asked[-1] == "UK entry rules for Indian passport holders" and "Indian nationals" in body["reply"]

    other = await _owner(client, "jc3@example.com")
    member = await db_session.scalar(select(FamilyMember).order_by(FamilyMember.created_at.desc()).limit(1))
    member.nationality = "Indian"
    await db_session.commit()
    body, _ = await _turn(other, "Do we need a visa for London?", search, answer)
    assert asked[-1] == "UK entry rules for Indian passport holders" and "Indian nationals" in body["reply"]


async def test_a_general_question_about_nationalities_is_still_answered(client: AsyncClient, asked) -> None:
    me = await _owner(client, "jc4@example.com")
    said = "Many can, for example British citizens and Indian nationals with a US visa."
    body, _ = await _turn(me, "Which nationalities get a UAE visa on arrival?",
                          _calls(("web_research", {"question": "UAE visa on arrival nationalities"})), _says(said))
    assert body["reply"] == said


# --- 2. the weather on the trip's dates ------------------------------------------

async def test_a_trip_past_the_forecast_gets_no_weather(client: AsyncClient) -> None:
    seen: list[httpx.Request] = []
    weather.set_transport(_open_meteo(seen))
    me = await _owner(client, "jc5@example.com")
    body, fake = await _turn(me, LONDON, _calls(("trip_check", _trip()), ("weather_forecast", {"city": "London"})),
                             _says("Have a good trip."))
    told = next(t.tool_response for t in fake.calls[1] if t.role == "tool" and t.tool_name == "weather_forecast")
    assert told["error"] == "no_forecast_yet" and told["start_date"] == _trip()["depart_date"]
    assert "current" not in told and "daily" not in told and seen == []
    assert all("open-meteo" not in s["url"] for s in body.get("sources") or [])


async def test_a_forecast_for_given_dates_has_only_those_dates(db_session, monkeypatch) -> None:
    weather.set_transport(_open_meteo([]))
    monkeypatch.setattr(weather, "uae_today", lambda: date(2026, 12, 17))
    run = build_default_registry().invoke
    got = await run("weather_forecast", {"city": "London", "start_date": "2026-12-18", "end_date": "2027-01-20"},
                    _ctx(), db_session)
    assert [d["date"] for d in got.data["daily"]] == ["2026-12-18"] and "current" not in got.data
    assert "none yet" in got.data["note"]
    late = await run("weather_forecast", {"city": "London", "start_date": "2026-12-31"}, _ctx(), db_session)
    assert late.ok is False and late.data["error"] == "no_forecast_yet"
    now = await run("weather_forecast", {"city": "London"}, _ctx(), db_session)
    assert now.data["current"]["temperature_c"] == 7.4  # a plain weather question is as before


async def test_weather_at_home_is_not_moved_to_the_trip(client: AsyncClient) -> None:
    seen: list[httpx.Request] = []
    weather.set_transport(_open_meteo(seen))
    me = await _owner(client, "jc6@example.com")
    _, fake = await _turn(me, LONDON, _calls(("trip_check", _trip()), ("weather_forecast", {"city": "Dubai"})),
                          _says("Ok."))
    told = next(t.tool_response for t in fake.calls[1] if t.role == "tool" and t.tool_name == "weather_forecast")
    assert told["current"]["temperature_c"] == 7.4 and seen


# --- 3. a pack approved twice ------------------------------------------------------

async def _open(db) -> list[str]:
    db.expire_all()
    return sorted((await db.scalars(select(Reminder.title).where(Reminder.status == "active"))).all())


async def test_an_approved_pack_is_not_prepared_again(client: AsyncClient, db_session) -> None:
    auth = await _setup(client, "jc7@example.com")
    _override_llm([_calls(("prepare_renewal_pack", {"member": "me"})), _says("Ready.")])
    action = (await _ask(client, auth, "Prepare Omar's renewals first"))["pending_action"]
    assert (await _approve(client, auth, action)).status_code == 200
    before = await _open(db_session)

    fake = _override_llm([_calls(("prepare_renewal_pack", {"member": "me"})), _says("Shall I prepare Adam's?")])
    body = await _ask(client, auth, "Sort out my renewals")
    assert body["pending_actions"] == [] and await _open(db_session) == before
    told = next(t.tool_response for t in fake.calls[1] if t.role == "tool")
    assert told["error"] == "already_prepared" and told["left_to_prepare"] == ["Adam Haddad"]
    assert body["reply"] == ("Omar's renewal pack is already approved, and its reminders are in Plan.\n\n"
                             "Shall I prepare Adam's?")
    # Once a date changes it is prepared again.
    reminder = await db_session.scalar(select(Reminder).where(Reminder.title.like("%residence visa%")))
    reminder.due_at = reminder.due_at + timedelta(days=2)
    await db_session.commit()
    _override_llm([_calls(("prepare_renewal_pack", {"member": "me"})), _says("Ready.")])
    assert len((await _ask(client, auth, "Sort out my renewals"))["pending_actions"]) == 1


async def test_running_a_pack_twice_never_adds_a_second_open_reminder(client: AsyncClient, db_session) -> None:
    from app.compliance import service

    auth = await _setup(client, "jc8@example.com")
    _override_llm([LLMResponse(text=None, tool_calls=[_pack("me", "a")]), _says("Ready.")])
    action = (await _ask(client, auth, "Sort out my renewals"))["pending_action"]
    assert (await _approve(client, auth, action)).status_code == 200
    before, tasks = await _open(db_session), len((await db_session.scalars(select(Task))).all())
    user_id = await db_session.scalar(select(Reminder.user_id).limit(1))
    again = await service.execute_pack(db_session, user_id, action["args"])
    assert len(again["reminder_ids"]) == len(action["args"]["reminders"])
    assert await _open(db_session) == before and len((await db_session.scalars(select(Task))).all()) == tasks


async def test_after_the_users_pack_the_next_one_is_named_for_its_member(client: AsyncClient) -> None:
    auth = await _setup(client, "jc9c@example.com")
    _override_llm([LLMResponse(text=None, tool_calls=[_pack("me", "a")]), _says("Ready.")])
    action = (await _ask(client, auth, "Sort out my renewals"))["pending_action"]
    assert (await _approve(client, auth, action)).status_code == 200
    _override_llm([_calls(("prepare_renewal_pack", {"member": "me"})), _calls(("prepare_renewal_pack", {"member": "Adam"})),
                   _says("I've prepared your renewal pack, starting with your passport.")])
    reply = (await _ask(client, auth, "Sort out my renewals"))["reply"]
    assert "I've prepared Adam's renewal pack, starting with Adam's passport." in reply


async def test_a_pack_is_prepared_again_when_it_would_go_to_another_address(client: AsyncClient, db_session) -> None:
    from app.compliance import service

    auth = await _setup(client, "jc9b@example.com")
    _override_llm([LLMResponse(text=None, tool_calls=[_pack("me", "a")]), _says("Ready.")])
    action = (await _ask(client, auth, "Sort out my renewals"))["pending_action"]
    assert (await _approve(client, auth, action)).status_code == 200
    user_id, before = await db_session.scalar(select(Reminder.user_id).limit(1)), await _open(db_session)
    pack = dict(action["args"])
    assert not await service.sending_changed(db_session, user_id, pack)
    assert await service.sending_changed(db_session, user_id, {**pack, "email_to": "new@example.com"})
    # Approving it again for the new address still saves no second reminder.
    await service.execute_pack(db_session, user_id, pack)
    assert await _open(db_session) == before


# --- 4. everything the family needs to renew ----------------------------------------

_SIX = ["Adam's passport: expired 3 days ago", "Omar's health insurance: expires in 12 days",
        "Omar's residence visa: expires in 26 days", "Omar's Emirates ID: expires in 26 days",
        "Adam's residence visa: expires in 30 days", "Adam's Emirates ID: expires in 30 days"]


@pytest.mark.parametrize("reply, after", [
    ("Start with these:\n1. Adam's passport\n2. Omar's health insurance\nWould you like me to prepare them?",
     "Would you like me to prepare them?"),
    (None, ""),
])
@pytest.mark.parametrize("called", [True, False])
async def test_the_family_list_has_all_six_whatever_the_model_writes(client: AsyncClient, reply, after, called) -> None:
    me = await _owner(client, f"jc9{called}{bool(reply)}@example.com")
    body, _ = await _turn(me, FAMILY, *([_calls(("compliance_overview", {}))] if called else []), _says(reply))
    listed, _, said = body["reply"].partition("\n\n")
    lines = listed.split("\n")[1:]
    assert len(lines) == 6 and [f"{n}. " for n in range(1, 7)] == [line[:3] for line in lines]
    assert all(any(item in line for line in lines) for item in _SIX), listed
    assert said == after  # its own paragraph
    [check] = [s for s in body["trace"] if s["kind"] == "grounding"]
    assert check["detail"]["ungrounded"] == []


async def test_the_family_list_in_arabic(client: AsyncClient) -> None:
    me = await _owner(client, "jc10@example.com")
    body, _ = await _turn(me, FAMILY_AR, _calls(("compliance_overview", {})), _says("هل أجهّزها لك؟"))
    lines = body["reply"].split("\n\n")[0].split("\n")
    assert len(lines) == 7 and "جواز السفر، Adam: انتهى منذ 3 أيام" in lines[1]
    assert body["reply"].endswith("\n\nهل أجهّزها لك؟")
    [check] = [s for s in body["trace"] if s["kind"] == "grounding"]
    assert check["detail"]["ungrounded"] == []


@pytest.mark.parametrize("text, wanted", [
    (FAMILY, True), ("Which documents does our family need to renew?", True), ("What needs renewing?", True),
    (FAMILY_AR, True), ("What does Adam need to renew?", False), ("Sort out my family's renewals", False),
    ("How do we renew a passport?", False), ("Why does the visa need to be renewed?", False),
    ("What do I need to renew?", False), ("Remind me to renew the family's documents", False), (WEEK, False),
])
def test_which_questions_get_the_family_list(text: str, wanted: bool) -> None:
    assert lists.asks_renewals(text, ["Omar", "Lina", "Adam"]) is wanted


# --- 5. what is coming up, as in Plan ------------------------------------------------

@pytest.mark.parametrize("called", [True, False])
async def test_the_week_has_every_item_of_the_plan_calendar(client: AsyncClient, called) -> None:
    me = await _owner(client, f"jc11{called}@example.com")
    today = uae_today()
    until = today + timedelta(days=7)
    plan = (await me.get(me.h("/calendar"), **{"from": today.isoformat(), "to": until.isoformat()})).json()["items"]
    assert len(plan) >= 3
    body, _ = await _turn(me, WEEK, *([_calls(("calendar_list", {"days": 7}))] if called else []),
                          _says("1. Something the model picked\n\nHave a good week."))
    listed, _, said = body["reply"].partition("\n\n")
    lines = listed.split("\n")[1:]
    assert len(lines) == len(plan) and said == "Have a good week."
    for line, item in zip(lines, plan, strict=True):
        assert item["title"] in line
    [check] = [s for s in body["trace"] if s["kind"] == "grounding"]
    assert check["detail"]["ungrounded"] == []


@pytest.mark.parametrize("text, days", [
    (WEEK, 7), ("What's coming up tomorrow?", 1), ("What do we have on our calendar this month?", 30),
    ("ماذا لدينا هذا الأسبوع؟", 7), ("What's the news in Dubai this week?", None),
    ("What's the weather this week?", None), ("What's coming up for Adam?", None), (FAMILY, None),
    ("Add a dentist visit this week", None),
])
def test_which_questions_get_the_calendar(text: str, days) -> None:
    assert lists.asks_coming_up(text, ["Omar", "Lina", "Adam"]) == days


# --- 6. a signed email, and no placeholder on a card ----------------------------------

_BODY = "Dear Teacher,\n\nAdam will be absent on Thursday.\n\nThank you,"


@pytest.mark.parametrize("body", [f"{_BODY}\n[Your Name]", _BODY, f"{_BODY}\n[Parent's Name]"])
async def test_the_school_email_is_signed_by_the_user(client: AsyncClient, body: str) -> None:
    me = await _owner(client, f"jc12{len(body)}@example.com")
    out, _ = await _turn(me, "Draft an email to the school that Adam is off on Thursday",
                         _calls(("email_draft", {"to": "the school", "subject": "Absence", "body": body})),
                         _says("Ready."))
    assert out["pending_action"]["args"]["body"] == f"{_BODY}\nOmar Haddad"


def test_an_email_already_signed_is_left_alone() -> None:
    for signed in ("Kind regards,\nOmar", "Thanks,\nOmar Haddad", "Thank you,\nThe Haddad family"):
        assert sign(f"Hello.\n\n{signed}", "Omar Haddad") == f"Hello.\n\n{signed}"
    assert sign("مرحباً.\n\nمع التحية،\n[اسمك]", "Omar Haddad").endswith("مع التحية،\nOmar Haddad")


@pytest.mark.parametrize("tool, args", [
    ("email_draft", {"to": "the school", "subject": "Absence", "body": "Dear [Teacher's Name],\n\nAdam is off."}),
    ("task_create", {"title": "Call [clinic name]", "member": "Adam"}),
])
async def test_a_placeholder_never_reaches_an_approval_card(client: AsyncClient, tool: str, args: dict) -> None:
    me = await _owner(client, f"jc13{tool}@example.com")
    out, fake = await _turn(me, "Please do it", _calls((tool, args)), _says("Who is it for?"))
    assert out["pending_actions"] == []
    assert next(t.tool_response for t in fake.calls[1] if t.role == "tool")["error"] == "placeholder_left"
    # Brackets the user wrote themselves are theirs.
    assert left_in({"title": "[urgent] call"}, "add '[urgent] call'") == []


# --- 7. words are joined exactly as sent -----------------------------------------------

def _gemini(monkeypatch, answer) -> list[dict]:
    import json

    seen: list[dict] = []
    real = httpx.AsyncClient

    async def reply(request: httpx.Request) -> httpx.Response:
        seen.append({"url": str(request.url), **json.loads(request.content)})
        return await answer(len(seen))

    monkeypatch.setattr("app.providers.gemini.httpx.AsyncClient",
                        lambda **kw: real(transport=httpx.MockTransport(reply), **kw))
    return seen


def _parts(*texts: str, **extra) -> httpx.Response:
    return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": t, **extra} for t in texts]}}]})


_ASK = [ConversationTurn(role="user", text="hi")]
_TOOL = [ToolDeclaration(name="t", description="d", parameters={"type": "object", "properties": {}})]


async def test_arabic_split_anywhere_is_joined_as_it_was(monkeypatch) -> None:
    text = "جواز سفر آدم وتأشيرته ينتهيان قريبًا."
    assert all(join_parts([text[:n], text[n:]]) == text for n in range(len(text) + 1))
    cut = text.index("يان")

    async def answer(_):
        return _parts(text[:cut], text[cut:])

    _gemini(monkeypatch, answer)
    provider = GeminiProvider(api_key="test-key-not-real", model="gemini-3-a")
    assert (await provider.complete(system_prompt="s", history=_ASK, tools=[])).text == text
    assert (await provider.research(question="q", instruction="i"))[0] == text


# --- time limits -------------------------------------------------------------------------

async def test_a_slow_model_call_is_cut_off_and_asked_once_more(monkeypatch) -> None:
    async def answer(n):
        if n == 1:
            await asyncio.sleep(5)
        return _parts("Hello.")

    seen = _gemini(monkeypatch, answer)
    provider = GeminiProvider(api_key="k-not-real", model="gemini-3-a", fallback_model="gemini-3-b", first_try_seconds=0.1)
    got = await provider.complete(system_prompt="s", history=_ASK, tools=_TOOL)
    assert got.text == "Hello." and got.usage["model"] == "gemini-3-b" and len(seen) == 2
    assert [s["generationConfig"]["thinkingConfig"]["thinkingLevel"] for s in seen] == ["minimal", "minimal"]


async def test_a_model_call_refused_for_good_ends(monkeypatch) -> None:
    async def answer(_):
        return httpx.Response(400, json={"error": {"status": "INVALID_ARGUMENT"}})

    seen = _gemini(monkeypatch, answer)
    provider = GeminiProvider(api_key="k-not-real", model="gemini-3-a", fallback_model="gemini-3-b")
    with pytest.raises(Exception):
        await provider.complete(system_prompt="s", history=_ASK, tools=[])
    assert len(seen) == 2


async def test_when_the_fallback_is_refused_the_first_model_is_asked_again_after_the_wait(monkeypatch) -> None:
    waited: list[float] = []

    async def sleep(seconds):
        waited.append(seconds)

    async def answer(n):
        if n < 3:
            return httpx.Response(429, text='{"error": {"status": "RESOURCE_EXHAUSTED", "details": [{"retryDelay": "3s"}]}}')
        return _parts("Hello.")

    seen = _gemini(monkeypatch, answer)
    monkeypatch.setattr("app.providers.gemini.asyncio.sleep", sleep)
    provider = GeminiProvider(api_key="k-not-real", model="gemini-3-a", fallback_model="gemini-3-b")
    got = await provider.complete(system_prompt="s", history=_ASK, tools=[])
    assert got.text == "Hello." and got.usage["model"] == "gemini-3-a" and waited == [3.0]
    assert ["gemini-3-b" in s["url"] for s in seen] == [False, True, False]


async def test_a_quota_used_up_for_the_day_is_not_waited_for(monkeypatch) -> None:
    async def answer(_):
        return httpx.Response(429, text='{"error": {"status": "RESOURCE_EXHAUSTED", "details": [{"retryDelay": "54390s"}]}}')

    seen = _gemini(monkeypatch, answer)
    provider = GeminiProvider(api_key="k-not-real", model="gemini-3-a", fallback_model="gemini-3-b")
    with pytest.raises(Exception):
        await provider.complete(system_prompt="s", history=_ASK, tools=[])
    assert len(seen) == 2


def test_a_general_rule_in_arabic_names_no_nationality_either() -> None:
    from app.tools import nationality

    line = "المواطنون الإماراتيون يحتاجون إلى تصريح سفر إلكتروني."
    assert nationality.named(line) == {"UAE"}
    assert nationality.take_out(f"تحقّق من GOV.UK. {line}", frozenset())[0] == "تحقّق من GOV.UK."


def test_a_source_date_at_the_start_of_a_line_is_found() -> None:
    from datetime import date

    from app.agent.grounding import check

    web = [{"answer": "2026-12-29: Vessel rules.\n\n2026-12-28: Family business rules."}]
    assert check("1. 28 Dec: family business rules", [], date(2026, 12, 30), web, False).ungrounded == []
    assert len(check("1. 27 Dec: family business rules", [], date(2026, 12, 30), web, False).ungrounded) == 1


class _SlowWriter:
    can_research = False

    async def complete(self, **_):
        await asyncio.sleep(5)


@pytest.mark.parametrize("slow_search", [True, False])
async def test_a_web_lookup_stops_at_its_limit(db_session, monkeypatch, slow_search: bool) -> None:
    monkeypatch.setattr(research, "LIMIT_SECONDS", 0.2)
    monkeypatch.setattr(get_settings(), "tavily_api_key", "tvly-test-not-real")

    async def answer(_):
        if slow_search:
            await asyncio.sleep(5)
        return httpx.Response(200, json={"results": [{"title": "GOV.UK", "url": "https://gov.uk/a", "content": "ETA"}]})

    tavily.set_transport(httpx.MockTransport(answer))
    got = await build_default_registry().invoke("web_research", {"question": "UK rules"}, _ctx(_SlowWriter()), db_session)
    assert got.data["unfinished"] is True and got.ok is not slow_search
    if not slow_search:  # the pages found are still used
        assert "ETA" in got.data["answer"] and got.data["sources"][0]["url"] == "https://gov.uk/a"


async def test_an_unfinished_lookup_is_said(client: AsyncClient, monkeypatch) -> None:
    async def fake(question, instruction, context, **_):
        return research._unfinished(question, [])

    monkeypatch.setattr(research, "ask", fake)
    me = await _owner(client, "jc14@example.com")
    body, _ = await _turn(me, "What are the UK holidays?", _calls(("web_research", {"question": "UK holidays"})),
                          _says("Check the official site."))
    assert body["reply"].endswith(arabic.fixed("web_unfinished", "en"))
