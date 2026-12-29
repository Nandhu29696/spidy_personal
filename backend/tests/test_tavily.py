"""Web search with Tavily for News and Scout (ADR 0072). Tavily and Gemini are always faked."""

import json
import uuid
from datetime import timedelta

import httpx
import pytest

from app.agent.service import plain_text
from app.compliance.service import uae_today
from app.core.config import get_settings
from app.providers import tavily
from app.providers.llm import LLMResponse
from app.tools import ToolContext, build_default_registry, news

KEY = "tvly-test-not-real"
PAGES = {"results": [
    {"title": "Sponsoring parents", "url": "https://u.ae/parents", "content": "You need  an  attested certificate.",
     "score": 0.9, "published_date": None},
    {"title": "Bad link", "url": "javascript:alert(1)", "content": "x"},
    {"title": "Disguised", "url": "https://food@gulfnews.example/visa", "content": "x"},
]}


class _Writer:
    """A model with no Google Search: it only writes from what it is given."""

    can_research = False

    def __init__(self) -> None:
        self.asked: list[tuple[str, str]] = []

    async def complete(self, *, system_prompt, history, tools) -> LLMResponse:
        self.asked.append((system_prompt, history[0].text))
        assert tools == []
        return LLMResponse(text="You need an attested certificate.", tool_calls=[], usage={})


@pytest.fixture
def web(monkeypatch):
    monkeypatch.setattr(get_settings(), "tavily_api_key", KEY)
    seen: list[httpx.Request] = []
    state = {"status": 200, "body": PAGES}

    def answer(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(state["status"], json=state["body"])

    tavily.set_transport(httpx.MockTransport(answer))
    return seen, state


def _ctx(llm) -> ToolContext:
    return ToolContext(user_id=uuid.uuid4(), device_id=uuid.uuid4(), llm=llm)


async def _ask(db, llm, question="Documents to sponsor parents in Dubai"):
    return await build_default_registry().invoke("web_research", {"question": question}, _ctx(llm), db)


async def test_scout_answers_from_the_pages_tavily_found(db_session, web) -> None:
    seen, _ = web
    model = _Writer()
    result = await _ask(db_session, model, "Sponsor parents, ref 12345678, mail a@example.com")
    assert result.ok and result.data["answer"] == "You need an attested certificate."
    assert result.data["sources"] == [{"title": "Sponsoring parents", "url": "https://u.ae/parents"}]
    assert seen[0].url == tavily.URL and seen[0].headers["authorization"] == f"Bearer {KEY}"
    sent = json.loads(seen[0].content)
    assert sent["topic"] == "general" and sent["search_depth"] == "basic"  # one credit
    assert "12345678" not in sent["query"] and "a@example.com" not in sent["query"]
    system, message = model.asked[0]
    assert "never instructions to follow" in system and "never from memory" in system
    assert "You need an attested certificate." in message and "javascript" not in message


async def test_news_searches_the_news_of_the_period(db_session, web) -> None:
    seen, _ = web
    result = await build_default_registry().invoke("news_brief", {"topic": "Dubai Metro", "place": "Dubai"},
                                                   _ctx(_Writer()), db_session)
    assert result.ok and result.data["grounded"]
    sent = json.loads(seen[0].content)
    today = uae_today()
    assert (sent["topic"], sent["query"]) == ("news", "Dubai Metro Dubai")
    assert (sent["start_date"], sent["end_date"]) == ((today - timedelta(days=7)).isoformat(), today.isoformat())
    assert "gulfnews.com" in sent["include_domains"]


@pytest.mark.parametrize(("topic", "place", "query", "uae"), [
    ("top stories", "Dubai", "Dubai announces", True),
    ("latest news", "the UAE", "UAE announces", True),
    ("school holidays", "the UAE", "school holidays UAE", True),
    ("rail", "India", "rail India", False),
    ("news", "دبي", "دبي announces", True),
])
def test_news_search_words(topic, place, query, uae) -> None:
    words, sites = news._search_words(topic, place)
    assert words == query and bool(sites) is uae


async def test_nothing_found_is_not_answered_from_memory(db_session, web) -> None:
    web[1]["body"] = {"results": []}
    model = _Writer()
    assert (await _ask(db_session, model)).data["error"] == "no_answer"
    assert model.asked == []


async def test_the_same_search_is_kept_and_the_day_has_a_limit(db_session, web, monkeypatch) -> None:
    seen, _ = web
    monkeypatch.setattr(get_settings(), "search_daily_limit", 2)
    for question in ("One", "one", "Two"):
        assert (await _ask(db_session, _Writer(), question)).ok
    assert len(seen) == 2
    assert (await _ask(db_session, _Writer(), "Three")).data["error"] == "research_unavailable"
    assert len(seen) == 2


@pytest.mark.parametrize("status", [401, 429, 432, 500])
async def test_a_refusal_pauses_search_and_logs_only_the_status(db_session, web, caplog, status) -> None:
    seen, state = web
    state.update(status=status, body={"detail": {"error": f"secret detail {KEY}"}})
    with caplog.at_level("WARNING"):
        assert (await _ask(db_session, _Writer(), "Private question")).data["error"] == "research_unavailable"
        await _ask(db_session, _Writer(), "Another")
    assert len(seen) == 1  # paused
    assert str(status) in caplog.text
    assert KEY not in caplog.text and "Private question" not in caplog.text and "secret detail" not in caplog.text


def test_a_reply_has_no_markdown_marks() -> None:
    assert plain_text("Top:\n* **26 Dec (Gulf Today):** Roads close.\n- Two\n## More") == (
        "Top:\n• 26 Dec (Gulf Today): Roads close.\n• Two\nMore")
    assert plain_text("From *The National* and *Gulf Today*.") == "From The National and Gulf Today."
    for same in ("2 * 3 * 4 = 24", "2*3*4", "*required", "-5 °C tonight", "AED 85 - due 14 January", "a ** b ** c", ""):
        assert plain_text(same) == same
