"""news_brief, the News agent's tool (docs/programme/AGENTS_PLAN.md). Read-only, one
grounded search per call through the turn's model. Gemini is always faked:
no test reaches Google."""

import uuid
from datetime import timedelta

from httpx import AsyncClient

from app.compliance.service import uae_today
from app.mcp.server import _EXPOSED
from app.providers.llm import LLMResponse, ToolCall
from app.tools import ToolContext, build_default_registry
from tests.test_agent import _override_llm
from tests.test_household import _owner
from tests.test_weather_research import USAGE, _Researcher

NEWS = "2026-12-20: Dubai schools start the winter break on 22 December (Khaleej Times)."
SOURCE = [{"title": "gov.uk", "url": "https://example.test/gov-uk-eta"}]
NOT_RULES = [{**s, "rules": False} for s in SOURCE]  # no "Rules change" note under news


def _ctx(llm=None) -> ToolContext:
    return ToolContext(user_id=uuid.uuid4(), device_id=uuid.uuid4(), llm=llm)


class _Instructed(_Researcher):
    """Also keeps the instruction each search was given."""

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.instructions: list[str] = []

    async def research(self, *, question: str, instruction: str):
        self.instructions.append(instruction)
        return await super().research(question=question, instruction=instruction)


async def test_news_on_a_topic_with_dates_and_sources(db_session) -> None:
    inner = _Instructed(answer=NEWS)
    result = await build_default_registry().invoke("news_brief", {"topic": "school holidays"}, _ctx(inner), db_session)
    assert result.ok, result.data
    today = uae_today()
    since = (today - timedelta(days=7)).isoformat()
    assert result.data["answer"] == NEWS and result.data["sources"] == NOT_RULES and result.data["grounded"] is True
    assert (result.data["topic"], result.data["place"]) == ("school holidays", "the UAE")
    assert (result.data["from"], result.data["to"]) == (since, today.isoformat())
    assert inner.questions == [f"News about school holidays in the UAE, published from {since} to {today.isoformat()}"]
    # The model is told the period, to date every item and to invent nothing.
    assert f"published from {since} to {today.isoformat()}" in inner.instructions[0]
    assert "Never invent a headline, a date or an outlet" in inner.instructions[0]


async def test_a_named_place_and_period(db_session) -> None:
    inner = _Instructed(answer=NEWS)
    await build_default_registry().invoke("news_brief", {"topic": "rail", "place": "India", "days": 90},
                                          _ctx(inner), db_session)
    since = (uae_today() - timedelta(days=30)).isoformat()  # capped at 30 days
    assert inner.questions[0].startswith(f"News about rail in India, published from {since}")


async def test_personal_details_never_leave_with_the_topic(db_session) -> None:
    inner = _Instructed(answer=NEWS)
    await build_default_registry().invoke(
        "news_brief", {"topic": "passport N12345678 delays, mail adam@example.com"}, _ctx(inner), db_session)
    asked = inner.questions[0]
    assert "12345678" not in asked and "adam@example.com" not in asked
    assert asked.startswith("News about passport [number removed] delays, mail [email removed]")


async def test_no_topic_no_model_or_nothing_found(db_session) -> None:
    registry = build_default_registry()
    assert (await registry.invoke("news_brief", {"topic": "  "}, _ctx(_Researcher()), db_session)).data == {
        "error": "empty_topic"}
    offline = await registry.invoke("news_brief", {"topic": "Dubai Metro"}, _ctx(), db_session)
    assert not offline.ok and offline.data["error"] == "research_unavailable"
    assert "Do not call news_brief or web_research again" in offline.data["note"]
    assert offline.spoken_hint == "I can't get the news right now."
    empty = await registry.invoke("news_brief", {"topic": "Dubai Metro"}, _ctx(_Researcher(answer=None)), db_session)
    assert empty.data == {"error": "no_news", "topic": "Dubai Metro", "place": "the UAE"}


async def test_news_and_research_pause_together_after_google_refuses(db_session) -> None:
    registry = build_default_registry()
    refused = await registry.invoke("news_brief", {"topic": "top stories"}, _ctx(_Researcher(fail=True)), db_session)
    assert refused.data["error"] == "research_unavailable"
    working = _Researcher()
    again = await registry.invoke("web_research", {"question": "UK holidays"}, _ctx(working), db_session)
    assert again.data["error"] == "research_unavailable" and working.questions == []


def test_news_brief_is_read_only_belongs_to_the_news_agent_and_is_kept_from_mcp() -> None:
    from app.agent.service import _NO_RETRY

    spec = build_default_registry().get("news_brief")
    assert spec.risk_level == 0 and spec.agent == "news" and spec.exposed_to_model
    assert "news_brief" not in _EXPOSED
    assert "news_brief" in _NO_RETRY  # each call is a paid search: never tried twice


async def test_an_agent_turn_runs_the_news_agent_and_keeps_the_sources(client: AsyncClient) -> None:
    me = await _owner(client, "news1@example.com")
    fake = _override_llm([
        LLMResponse(text=None, tool_calls=[ToolCall(call_id="n1", name="news_brief", args={"topic": "school holidays"})],
                    usage=USAGE),
        LLMResponse(text="On 20 Dec, Khaleej Times said Dubai schools break up on 22 December.", tool_calls=[],
                    usage=USAGE),
    ])
    fake.research = _Researcher(answer=NEWS).research
    turn = await me.send("POST", me.h("/agent/messages"), {"text": "Any news about school holidays?"})
    assert turn.status_code == 200, turn.text
    steps = [s for s in turn.json()["trace"] if s["kind"] == "tool_result"]
    assert steps[0]["agent"] == "news" and steps[0]["title"] == "news_brief: ok"
    convo = (await me.get("/api/v1/me/conversations")).json()[0]["id"]
    said = (await me.get(f"/api/v1/me/conversations/{convo}/messages")).json()["messages"]
    assert said[-1]["role"] == "spidy" and said[-1]["sources"] == NOT_RULES
