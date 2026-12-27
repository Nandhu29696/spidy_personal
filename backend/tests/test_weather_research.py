"""weather_forecast and web_research (Dubai demo plan). Both are read-only L0
tools. No test reaches the network: Open-Meteo and Gemini are faked."""

import uuid
from types import SimpleNamespace

import httpx
import pytest
from fastapi import HTTPException
from httpx import AsyncClient
from sqlalchemy import select

from app.db.models.usage import UsageRecord
from app.providers.gateway import Metered
from app.providers.gemini import GeminiProvider, ProviderUnavailable
from app.providers.llm import LLMResponse, ToolCall
from app.tools import ToolContext, build_default_registry, research, weather
from app.tools.research import clean_question
from tests.test_agent import _override_llm
from tests.test_household import _owner

USAGE = {"model": "gemini-3.5-flash-lite", "prompt_tokens": 900, "output_tokens": 120, "total_tokens": 1020}

_PLACE = {"results": [{"name": "London", "country": "United Kingdom", "latitude": 51.5, "longitude": -0.12}]}
_FORECAST = {
    "timezone": "Europe/London",
    "current": {"time": "2026-12-17T09:00", "temperature_2m": 7.4, "apparent_temperature": 4.9,
                "relative_humidity_2m": 81, "weather_code": 61, "wind_speed_10m": 18.0},
    "daily": {"time": ["2026-12-17", "2026-12-18"], "temperature_2m_max": [8.1, 9.0],
              "temperature_2m_min": [3.2, 4.4], "precipitation_probability_max": [70, 20],
              "weather_code": [61, 3]},
}


def _ctx(llm=None) -> ToolContext:
    return ToolContext(user_id=uuid.uuid4(), device_id=uuid.uuid4(), llm=llm)


def _open_meteo(seen: list[httpx.Request], place: dict = _PLACE, status: int = 200) -> httpx.MockTransport:
    def answer(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if request.url.host == "geocoding-api.open-meteo.com":
            return httpx.Response(200, json=place)
        return httpx.Response(status, json=_FORECAST)
    return httpx.MockTransport(answer)


# --- weather_forecast ---------------------------------------------------------

async def test_weather_for_a_named_city(db_session) -> None:
    seen: list[httpx.Request] = []
    weather.set_transport(_open_meteo(seen))
    result = await build_default_registry().invoke("weather_forecast", {"city": "London", "days": 2}, _ctx(),
                                                   db_session)
    assert result.ok, result.data
    assert result.data["city"] == "London" and result.data["current"]["temperature_c"] == 7.4
    assert result.data["current"]["conditions"] == "light rain"
    assert result.data["daily"][0] == {"date": "2026-12-17", "high_c": 8.1, "low_c": 3.2, "rain_chance_pct": 70,
                                       "conditions": "light rain", "weather_code": 61}
    assert "Open-Meteo" in result.data["source"]
    # Only the city name, then its coordinates, leave the server.
    assert seen[0].url.params["name"] == "London"
    assert seen[1].url.params["latitude"] == "51.5" and seen[1].url.params["forecast_days"] == "2"
    assert set(seen[0].url.params) == {"name", "count", "language", "format"}


async def test_weather_defaults_to_dubai_and_caps_the_days(db_session) -> None:
    seen: list[httpx.Request] = []
    weather.set_transport(_open_meteo(seen))
    await build_default_registry().invoke("weather_forecast", {"days": 90}, _ctx(), db_session)
    assert seen[0].url.params["name"] == "Dubai" and seen[1].url.params["forecast_days"] == "14"


async def test_weather_is_cached_for_a_while(db_session) -> None:
    seen: list[httpx.Request] = []
    weather.set_transport(_open_meteo(seen))
    registry = build_default_registry()
    for _ in range(2):
        assert (await registry.invoke("weather_forecast", {"city": "London"}, _ctx(), db_session)).ok
    assert len(seen) == 2  # one geocode and one forecast, not four


async def test_weather_for_an_unknown_city(db_session) -> None:
    weather.set_transport(_open_meteo([], place={}))
    result = await build_default_registry().invoke("weather_forecast", {"city": "Atlantis"}, _ctx(), db_session)
    assert not result.ok and result.data == {"error": "city_not_found", "city": "Atlantis"}


@pytest.mark.parametrize("status", [500, 429])
async def test_weather_says_so_when_the_service_fails(db_session, status: int) -> None:
    weather.set_transport(_open_meteo([], status=status))
    result = await build_default_registry().invoke("weather_forecast", {"city": "London"}, _ctx(), db_session)
    assert not result.ok and result.data == {"error": "weather_unavailable"}


async def test_tests_never_reach_open_meteo(db_session) -> None:
    # The autouse fixture refuses every request: the tool reports it, nothing leaves.
    result = await build_default_registry().invoke("weather_forecast", {"city": "Paris"}, _ctx(), db_session)
    assert result.data == {"error": "weather_unavailable"}


# --- web_research -------------------------------------------------------------

class _Researcher:
    """A fake provider with Google Search grounding."""

    can_research = True

    def __init__(self, answer: str | None = "Visitors need a UK ETA before travel.", fail: bool = False):
        self.answer, self.fail = answer, fail
        self.questions: list[str] = []

    async def research(self, *, question: str, instruction: str):
        self.questions.append(question)
        if self.fail:
            raise HTTPException(503, "The AI provider is unavailable right now (503). Nothing was changed.")
        return self.answer, [{"title": "gov.uk", "url": "https://example.test/gov-uk-eta"}], USAGE


def test_the_question_leaves_without_personal_numbers() -> None:
    q = clean_question("UK rules for passport N1234567, card 4111 1111 1111 1111, mail adam@example.com, "
                       "Emirates ID 784-1990-1234567-1, call +971 50 123 4567")
    assert "1234567" not in q and "4111" not in q.replace("[card ending 1111]", "")
    assert "adam@example.com" not in q and "784-1990" not in q and "123 4567" not in q
    assert q.startswith("UK rules for passport [number removed]")
    assert clean_question("Is 25 December 2026 a holiday in the UK?") == "Is 25 December 2026 a holiday in the UK?"


async def test_research_answers_with_sources(db_session) -> None:
    inner = _Researcher()
    result = await build_default_registry().invoke(
        "web_research", {"question": "UK entry rules for UAE residents, ref 12345678"}, _ctx(inner), db_session)
    assert result.ok and result.data["answer"].startswith("Visitors need a UK ETA")
    assert result.data["sources"] == [{"title": "gov.uk", "url": "https://example.test/gov-uk-eta"}]
    assert inner.questions == ["UK entry rules for UAE residents, ref [number removed]"]


async def test_research_without_a_model_is_unavailable(db_session) -> None:
    # MCP clients and other callers outside an agent turn have no metered model.
    result = await build_default_registry().invoke("web_research", {"question": "UK holidays"}, _ctx(), db_session)
    assert not result.ok and result.data["error"] == "research_unavailable"
    assert "Do not call web_research again" in result.data["note"]
    # Nor does a model without search grounding.
    plain = Metered(object(), db_session, user_id=uuid.uuid4(), kind="agent_turn", execution_id=uuid.uuid4())
    result = await build_default_registry().invoke("web_research", {"question": "UK holidays"}, _ctx(plain),
                                                   db_session)
    assert result.data["error"] == "research_unavailable"


async def test_research_when_google_fails_or_finds_nothing(db_session) -> None:
    registry = build_default_registry()
    empty = await registry.invoke("web_research", {"question": "UK holidays"}, _ctx(_Researcher(answer=None)),
                                  db_session)
    assert empty.data["error"] == "no_answer"
    blank = await registry.invoke("web_research", {"question": "   "}, _ctx(_Researcher()), db_session)
    assert blank.data == {"error": "empty_question"}


async def test_research_pauses_after_google_refuses(db_session) -> None:
    registry = build_default_registry()
    refusing = _Researcher(fail=True)
    failed = await registry.invoke("web_research", {"question": "UK holidays"}, _ctx(refusing), db_session)
    assert failed.data["error"] == "research_unavailable"
    # The next calls don't wait on Google again, even with a working model.
    working = _Researcher()
    again = await registry.invoke("web_research", {"question": "UK holidays"}, _ctx(working), db_session)
    assert again.data["error"] == "research_unavailable" and working.questions == []
    assert refusing.questions == ["UK holidays"]


@pytest.mark.parametrize(("failure", "pause", "logged"), [
    (ProviderUnavailable(429, "RESOURCE_EXHAUSTED"), 300, "429 RESOURCE_EXHAUSTED"),
    (ProviderUnavailable(503, "UNAVAILABLE"), 30, "503 UNAVAILABLE"),
    (httpx.ReadTimeout("secret question"), 30, "ReadTimeout"),
])
async def test_research_recovers_by_itself_after_the_pause(db_session, monkeypatch, caplog, failure, pause,
                                                           logged) -> None:
    clock = [1000.0]
    monkeypatch.setattr(research, "time", SimpleNamespace(monotonic=lambda: clock[0]))
    registry = build_default_registry()

    async def refuse(**_kwargs):
        raise failure

    broken = _Researcher()
    broken.research = refuse
    with caplog.at_level("WARNING", logger="spidy.research"):
        await registry.invoke("web_research", {"question": "UK holidays"}, _ctx(broken), db_session)
    assert logged in caplog.text and f"pausing {pause}s" in caplog.text
    assert "UK holidays" not in caplog.text and "secret question" not in caplog.text

    working = _Researcher()
    clock[0] += pause - 1
    early = await registry.invoke("web_research", {"question": "UK holidays"}, _ctx(working), db_session)
    assert early.data["error"] == "research_unavailable" and working.questions == []
    clock[0] += 1
    later = await registry.invoke("web_research", {"question": "UK holidays"}, _ctx(working), db_session)
    assert later.ok and working.questions == ["UK holidays"]


async def test_a_refused_search_tries_each_model_once_and_keeps_only_googles_code(monkeypatch) -> None:
    calls: list[str] = []

    def refuse(request: httpx.Request) -> httpx.Response:
        calls.append(request.url.path)
        return httpx.Response(429, json={"error": {"status": "RESOURCE_EXHAUSTED", "message": "project 123456789"}})

    real_client = httpx.AsyncClient
    monkeypatch.setattr("app.providers.gemini.httpx.AsyncClient",
                        lambda **kw: real_client(transport=httpx.MockTransport(refuse), **kw))
    provider = GeminiProvider(api_key="test-key-not-real", model="m1", fallback_model="m2")
    with pytest.raises(ProviderUnavailable) as caught:
        await provider.research(question="UK holidays", instruction="Be brief.")
    assert [c.rsplit("/", 1)[1] for c in calls] == ["m1:generateContent", "m2:generateContent"]
    assert (caught.value.upstream_status, caught.value.reason) == (429, "RESOURCE_EXHAUSTED")
    assert "123456789" not in str(caught.value.detail)


def test_both_tools_are_read_only_and_kept_from_mcp() -> None:
    from app.mcp.server import _EXPOSED

    registry = build_default_registry()
    for tool_id, agent in (("weather_forecast", "weather"), ("web_research", "scout")):
        spec = registry.get(tool_id)
        assert spec.risk_level == 0 and spec.exposed_to_model and spec.agent == agent
        assert tool_id not in _EXPOSED


async def test_gemini_research_sends_google_search_and_reads_the_sources(monkeypatch) -> None:
    provider = GeminiProvider(api_key="test-key-not-real", model="m1")
    sent: list[tuple[str, dict]] = []

    class _Reply:
        status_code = 200

        def json(self):
            return {
                "candidates": [{
                    "content": {"parts": [{"text": "UAE residents need a UK ETA."}]},
                    "groundingMetadata": {"groundingChunks": [
                        {"web": {"uri": "https://example.test/a", "title": "gov.uk"}},
                        {"web": {"uri": "https://example.test/a", "title": "gov.uk"}},
                        {"retrievedContext": {}},
                        {"web": {"uri": "https://example.test/b", "title": "embassy"}},
                    ]},
                }],
                "usageMetadata": {"promptTokenCount": 40, "toolUsePromptTokenCount": 300,
                                  "candidatesTokenCount": 30, "thoughtsTokenCount": 5, "totalTokenCount": 375},
            }

    async def fake_post(url, body, *, retry=True):
        sent.append((url, body))
        return _Reply()

    monkeypatch.setattr(provider, "_post", fake_post)
    answer, sources, usage = await provider.research(question="UK entry rules", instruction="Be brief.")
    assert answer == "UAE residents need a UK ETA."
    assert sources == [{"title": "gov.uk", "url": "https://example.test/a"},
                       {"title": "embassy", "url": "https://example.test/b"}]
    assert usage == {"model": "m1", "prompt_tokens": 340, "output_tokens": 35, "total_tokens": 375}
    url, body = sent[0]
    assert url.endswith("/models/m1:generateContent")
    assert body["tools"] == [{"google_search": {}}] and "functionDeclarations" not in str(body)


async def test_an_agent_turn_can_research_and_shows_the_sources(client: AsyncClient, db_session) -> None:
    me = await _owner(client, "scout1@example.com")
    fake = _override_llm([
        LLMResponse(text=None, tool_calls=[ToolCall(call_id="c1", name="web_research",
                                                    args={"question": "UK entry rules for UAE residents"})],
                    usage=USAGE),
        LLMResponse(text="You need a UK ETA before you fly, says gov.uk.", tool_calls=[], usage=USAGE),
    ])
    researcher = _Researcher()
    fake.research = researcher.research  # the same fake model, now with search grounding
    turn = await me.send("POST", me.h("/agent/messages"), {"text": "What do we need to enter the UK?"})
    assert turn.status_code == 200, turn.text
    steps = [s for s in turn.json()["trace"] if s["kind"] == "tool_result"]
    assert steps[0]["agent"] == "scout" and steps[0]["title"] == "web_research: ok"
    assert steps[0]["detail"]["sources"] == [{"title": "gov.uk", "url": "https://example.test/gov-uk-eta"}]
    rows = (await db_session.scalars(select(UsageRecord))).all()
    assert len(rows) == 3  # two turns of the conversation and one search, all one action
    assert {r.execution_id for r in rows} == {uuid.UUID(turn.json()["run_id"])}


async def test_the_sources_are_kept_with_the_reply(client: AsyncClient) -> None:
    me = await _owner(client, "scout2@example.com")
    fake = _override_llm([
        LLMResponse(text=None, tool_calls=[ToolCall(call_id="c1", name="web_research",
                                                    args={"question": "UK entry rules for UAE residents"})],
                    usage=USAGE),
        LLMResponse(text="You need a UK ETA before you fly, says gov.uk.", tool_calls=[], usage=USAGE),
        LLMResponse(text="Tokyo.", tool_calls=[], usage=USAGE),
    ])
    fake.research = _Researcher().research
    assert (await me.send("POST", me.h("/agent/messages"), {"text": "What do we need to enter the UK?"})).status_code == 200
    assert (await me.send("POST", me.h("/agent/messages"), {"text": "Capital of Japan?"})).status_code == 200
    convo = (await me.get("/api/v1/me/conversations")).json()[0]["id"]
    said = (await me.get(f"/api/v1/me/conversations/{convo}/messages")).json()["messages"]
    assert [(m["role"], m.get("sources")) for m in said] == [
        ("you", None), ("spidy", [{"title": "gov.uk", "url": "https://example.test/gov-uk-eta"}]),
        ("you", None), ("spidy", None)]  # after a reload, only the researched reply shows its sources


def test_only_web_links_are_kept_as_sources() -> None:
    from types import SimpleNamespace

    from app.agent.service import sources_of

    def step(kind, sources):
        return SimpleNamespace(kind=kind, detail={"sources": sources})

    steps = [
        step("tool_result", [{"title": "A", "url": "https://a.test/1"}, {"title": "", "url": "http://b.test"},
                             {"title": "bad", "url": "javascript:alert(1)"}, {"title": "A again", "url": "https://a.test/1"},
                             "not a source"]),
        step("heard", [{"title": "not a tool", "url": "https://c.test"}]),
        step("tool_result", [{"title": f"n{i}", "url": f"https://n.test/{i}"} for i in range(9)]),
    ]
    kept = sources_of(steps)
    assert kept[:2] == [{"title": "A", "url": "https://a.test/1"}, {"title": "http://b.test", "url": "http://b.test"}]
    assert len(kept) == 6 and all(s["url"].startswith(("http://", "https://")) for s in kept)
    assert sources_of([]) == []


def test_spidy_is_told_to_answer_general_questions_and_use_the_weather_tool() -> None:
    # The user asked (19 Dec 2026) that chat and voice answer general questions too.
    from app.agent.service import _SYSTEM_PROMPT

    assert "answer any harmless general question" in _SYSTEM_PROMPT
    assert "never refuse one just because it is not about the family" in _SYSTEM_PROMPT
    assert "Never say you cannot get the weather: call weather_forecast." in _SYSTEM_PROMPT
