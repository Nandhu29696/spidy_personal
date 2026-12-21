"""The Weather agent (docs/programme/AGENTS_PLAN.md): weather_forecast as its own
specialist, the Open-Meteo credit as a source under the reply, and today's
weather for the brief. Open-Meteo is always faked: tests never reach it."""

import uuid

import httpx
from httpx import AsyncClient

from app.providers.llm import LLMResponse, ToolCall
from app.tools import ToolContext, build_default_registry, weather
from tests.test_agent import _override_llm
from tests.test_household import _owner
from tests.test_weather_research import _open_meteo

_DUBAI = {"results": [{"name": "Dubai", "country": "United Arab Emirates", "latitude": 25.07, "longitude": 55.17}]}
CREDIT = [{"title": "Weather data by Open-Meteo.com (CC BY 4.0)", "url": "https://open-meteo.com"}]


def _ctx() -> ToolContext:
    return ToolContext(user_id=uuid.uuid4(), device_id=uuid.uuid4())


async def test_the_forecast_carries_the_open_meteo_credit_as_a_source(db_session) -> None:
    weather.set_transport(_open_meteo([]))
    result = await build_default_registry().invoke("weather_forecast", {"city": "London"}, _ctx(), db_session)
    assert result.ok and result.data["sources"] == CREDIT
    assert result.data["current"]["weather_code"] == 61


def test_the_home_city_is_the_household_emirate_or_dubai() -> None:
    assert weather.home_city("Abu Dhabi") == "Abu Dhabi"
    assert weather.home_city("  ras al   khaimah ") == "Ras Al Khaimah"
    assert weather.home_city(None) == "Dubai"
    assert weather.home_city("Atlantis") == "Dubai"  # never sends a free-text place from the record


async def test_todays_weather_for_the_brief(client: AsyncClient) -> None:
    me = await _owner(client, "wx1@example.com")
    seen: list[httpx.Request] = []
    weather.set_transport(_open_meteo(seen, place=_DUBAI))
    body = (await me.get("/api/v1/compliance/briefing/weather")).json()
    assert body == {
        "available": True, "city": "Dubai", "date": "2026-12-17", "now_c": 7.4, "high_c": 8.1, "low_c": 3.2,
        "rain_chance_pct": 70, "conditions": "light rain", "weather_code": 61,
        "source": "Weather data by Open-Meteo.com (CC BY 4.0)", "source_url": "https://open-meteo.com",
    }
    # Only the emirate's name, then its coordinates, leave the server; the family is never sent.
    assert seen[0].url.params["name"] == "Dubai" and set(seen[0].url.params) == {"name", "count", "language", "format"}
    assert seen[1].url.params["forecast_days"] == "1"
    # Cached: opening Home again does not call Open-Meteo again.
    assert (await me.get("/api/v1/compliance/briefing/weather")).json()["available"] is True
    assert len(seen) == 2


async def test_the_brief_weather_is_quietly_absent_when_open_meteo_fails(client: AsyncClient) -> None:
    me = await _owner(client, "wx2@example.com")
    # The autouse fixture refuses every request, as a failing service would.
    response = await me.get("/api/v1/compliance/briefing/weather")
    assert response.status_code == 200 and response.json() == {"available": False}


async def test_the_brief_weather_needs_a_signed_in_user(client: AsyncClient) -> None:
    assert (await client.get("/api/v1/compliance/briefing/weather")).status_code == 401


async def test_a_weather_turn_runs_the_weather_agent_and_keeps_the_credit(client: AsyncClient) -> None:
    me = await _owner(client, "wx3@example.com")
    weather.set_transport(_open_meteo([]))
    _override_llm([
        LLMResponse(text=None, tool_calls=[ToolCall(call_id="w1", name="weather_forecast", args={"city": "London"})]),
        LLMResponse(text="London is 7°C with light rain, 70% chance of rain.", tool_calls=[]),
    ])
    turn = await me.send("POST", me.h("/agent/messages"), {"text": "Weather in London?"})
    assert turn.status_code == 200, turn.text
    steps = [s for s in turn.json()["trace"] if s["kind"] == "tool_result"]
    assert steps[0]["agent"] == "weather" and steps[0]["title"] == "weather_forecast: ok"
    convo = (await me.get("/api/v1/me/conversations")).json()[0]["id"]
    said = (await me.get(f"/api/v1/me/conversations/{convo}/messages")).json()["messages"]
    assert said[-1]["role"] == "spidy" and said[-1]["sources"] == CREDIT
