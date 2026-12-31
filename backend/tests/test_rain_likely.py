"""A day with a 50% chance of rain or more is "rain likely", never "clear sky": in chat, for the brief on Home and in
trip answers, in English and Arabic; and "an 85% chance". Scripted model, faked weather service."""

import httpx
import pytest
from httpx import AsyncClient

from app.tools import weather
from tests.test_agent import _override_llm
from tests.test_agent_plan import _ask
from tests.test_compliance import _setup
from tests.test_judge_check import _calls, _says

EN = {5: "clear sky, 19 to 22°C, with a 5% chance of rain", 49: "clear sky, 19 to 22°C, with a 49% chance of rain",
      50: "rain likely (50%), 19 to 22°C", 85: "rain likely (85%), 19 to 22°C"}
AR = {5: "سماء صافية، والحرارة بين 19 و22°C، واحتمال المطر 5%", 49: "سماء صافية، والحرارة بين 19 و22°C، واحتمال المطر 49%",
      50: "مطر محتمل (50%)، والحرارة بين 19 و22°C", 85: "مطر محتمل (85%)، والحرارة بين 19 و22°C"}


@pytest.fixture
def sky():
    """The weather service, with one chance of rain and one weather code for every day."""
    def use(rain, code=0):
        def answer(request: httpx.Request) -> httpx.Response:
            if "geocoding" in request.url.host:
                return httpx.Response(200, json={"results": [{"name": "Dubai", "latitude": 25.2, "longitude": 55.3}]})
            days = [(weather.uae_today() + weather.timedelta(days=i)).isoformat() for i in range(14)]
            return httpx.Response(200, json={"current": {"temperature_2m": 21.0, "weather_code": 0}, "daily": {
                "time": days, "temperature_2m_max": [22.0] * 14, "temperature_2m_min": [19.0] * 14,
                "precipitation_probability_max": [rain] * 14, "weather_code": [code] * 14}})
        weather.set_transport(httpx.MockTransport(answer))
    yield use
    weather.set_transport(None)


@pytest.mark.parametrize("rain", [5, 49, 50, 85])
@pytest.mark.parametrize("question, start, said", [
    ("What's the weather in Dubai tomorrow?", "Tomorrow in Dubai: ", EN),
    ("ما حالة الطقس في دبي غدًا؟", "غدًا في دبي: ", AR),
])
async def test_the_chat_answer(client: AsyncClient, sky, rain, question, start, said) -> None:
    sky(rain)
    auth = await _setup(client, "rain1@example.com")
    _override_llm([_calls(("weather_forecast", {"city": "Dubai"}))])
    body = await _ask(client, auth, question)
    assert body["reply"] == f"{start}{said[rain]}."
    assert all(not s["detail"]["ungrounded"] for s in body["trace"] if s["kind"] == "grounding")


@pytest.mark.parametrize("rain, words", [(5, "clear sky"), (49, "clear sky"), (50, "rain likely"), (85, "rain likely"), (None, "clear sky")])
async def test_the_brief_and_a_trip_get_the_same_words(sky, rain, words) -> None:
    sky(rain)
    assert (await weather.today_in("Dubai"))["conditions"] == words
    data = await weather.forecast("Dubai", 3)
    assert {d["conditions"] for d in data["daily"]} == {data["current"]["conditions"]} == {words}


@pytest.mark.parametrize("code, words", [(3, "rain likely"), (61, "light rain"), (95, "thunderstorm")])
async def test_a_wet_day_keeps_its_own_word(sky, code, words) -> None:
    sky(85, code)
    assert (await weather.today_in("Dubai"))["conditions"] == words


@pytest.mark.parametrize("text, said", [
    ("Expect clear skies with a 85% chance of rain.", "Expect rain likely with an 85% chance of rain."),
    ("Clear sky, with a 49% chance of rain.", "Clear sky, with a 49% chance of rain."),
    ("Monday: clear sky, 5% rain. Tuesday: clear sky, 85% rain.", "Monday: clear sky, 5% rain. Tuesday: rain likely, 85% rain."),
    ("سماء صافية واحتمال المطر 85%.", "مطر محتمل واحتمال المطر 85%."), ("سماء صافية واحتمال المطر 5%.", "سماء صافية واحتمال المطر 5%."),
    ("A 8% chance, a 11% chance, a 18% chance, a 80% chance.", "An 8% chance, an 11% chance, an 18% chance, an 80% chance."),
    ("a 5% chance, a 50% chance, a 70% chance", "a 5% chance, a 50% chance, a 70% chance"),
])
def test_the_models_own_weather_words(text: str, said: str) -> None:
    assert weather.tidy(text) == said


@pytest.mark.parametrize("question, model, said", [
    ("We're going to Dubai. What should we pack for the weather?", "Clear sky, with a 85% chance of rain.", "Rain likely, with an 85% chance of rain."),
    ("سنسافر إلى دبي. ماذا نحضر معنا للطقس؟", "سماء صافية واحتمال المطر 85%.", "مطر محتمل واحتمال المطر 85%."),
])
async def test_a_trip_answer(client: AsyncClient, sky, question, model, said) -> None:
    sky(85)
    auth = await _setup(client, "rain2@example.com")
    start = weather.uae_today() + weather.timedelta(days=3)
    _override_llm([_calls(("weather_forecast", {"city": "Dubai", "start_date": start.isoformat()})), _says(model)])
    assert said in (await _ask(client, auth, question))["reply"]
