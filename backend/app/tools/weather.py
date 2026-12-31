"""weather_forecast: current weather and a daily forecast for a city (L0, read-only).

Data comes from Open-Meteo (https://open-meteo.com): no key, CC BY 4.0, and
its free tier is for non-commercial use, so a launch needs a commercial plan
or another provider (docs/programme/DUBAI_DEMO_PLAN.md). Only the city name,
then its coordinates, leave the server; nothing about the family does.

Tests never reach the network: `set_transport` swaps the HTTP transport, and
tests/conftest.py installs one that refuses every request unless a test
supplies its own.
"""

import re
import time
from datetime import date, timedelta

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from app.compliance.service import uae_today
from app.tools.base import SimpleToolSpec, ToolContext, ToolResult

_GEOCODE_URL = "https://geocoding-api.open-meteo.com/v1/search"
_FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
_TIMEOUT_SECONDS = 8.0
_CACHE_SECONDS = 600
_MAX_DAYS = 14
ATTRIBUTION = "Weather data by Open-Meteo.com (CC BY 4.0)"
SOURCE_URL = "https://open-meteo.com"
# The emirates, as the household records them; anything else falls back to Dubai.
EMIRATES = ("Dubai", "Abu Dhabi", "Sharjah", "Ajman", "Umm Al Quwain", "Ras Al Khaimah", "Fujairah")

_transport: httpx.AsyncBaseTransport | None = None
_cache: dict[tuple[str, int], tuple[float, dict]] = {}

# WMO weather interpretation codes, as Open-Meteo documents them.
_WMO = {
    0: "clear sky", 1: "mainly clear", 2: "partly cloudy", 3: "overcast",
    45: "fog", 48: "freezing fog",
    51: "light drizzle", 53: "drizzle", 55: "heavy drizzle", 56: "freezing drizzle", 57: "freezing drizzle",
    61: "light rain", 63: "rain", 65: "heavy rain", 66: "freezing rain", 67: "freezing rain",
    71: "light snow", 73: "snow", 75: "heavy snow", 77: "snow grains",
    80: "light showers", 81: "showers", 82: "heavy showers", 85: "snow showers", 86: "heavy snow showers",
    95: "thunderstorm", 96: "thunderstorm with hail", 99: "thunderstorm with hail",
}


_DRY = {"clear sky", "mainly clear", "partly cloudy", "overcast"}
RAIN_LIKELY = "rain likely"
RAIN_LIKELY_PCT = 50  # Home uses the same limit (app/src/lib/weather.ts)


def set_transport(transport: httpx.AsyncBaseTransport | None) -> None:
    """For tests: route every weather request through `transport`."""
    global _transport
    _transport = transport
    _cache.clear()


def _describe(code) -> str:
    try:
        return _WMO.get(int(code), "unknown")
    except (TypeError, ValueError):
        return "unknown"


def _day_words(code, rain_chance) -> str:
    """A day's conditions. The code can say "clear sky" for a day that will probably be wet: with a 50% chance of
    rain or more, a dry sky is "rain likely"."""
    words = _describe(code)
    return RAIN_LIKELY if words in _DRY and (rain_chance or 0) >= RAIN_LIKELY_PCT else words


def _unavailable(error: str) -> ToolResult:
    return ToolResult(ok=False, data={"error": error}, spoken_hint="I can't get the weather right now.")


async def _fetch(city: str, days: int) -> dict | str:
    """The forecast as the tool returns it, or an error code."""
    async with httpx.AsyncClient(timeout=_TIMEOUT_SECONDS, transport=_transport) as client:
        found = await client.get(_GEOCODE_URL, params={"name": city, "count": 1, "language": "en",
                                                        "format": "json"})
        if found.status_code != 200:
            return "weather_unavailable"
        places = found.json().get("results") or []
        if not places:
            return "city_not_found"
        place = places[0]
        forecast = await client.get(_FORECAST_URL, params={
            "latitude": place["latitude"], "longitude": place["longitude"],
            "current": "temperature_2m,apparent_temperature,relative_humidity_2m,weather_code,wind_speed_10m",
            "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max",
            "timezone": "auto", "forecast_days": days,
        })
        if forecast.status_code != 200:
            return "weather_unavailable"
        body = forecast.json()

    current = body.get("current") or {}
    daily = body.get("daily") or {}
    dates = daily.get("time") or []

    def column(name: str) -> list:
        values = daily.get(name) or []
        return values + [None] * (len(dates) - len(values))

    highs, lows = column("temperature_2m_max"), column("temperature_2m_min")
    rain, codes = column("precipitation_probability_max"), column("weather_code")
    return {
        "city": place.get("name", city),
        "country": place.get("country", ""),
        "timezone": body.get("timezone", ""),
        "units": {"temperature": "°C", "wind": "km/h", "rain_chance": "%", "humidity": "%"},
        "current": {
            "time": current.get("time"),
            "temperature_c": current.get("temperature_2m"),
            "feels_like_c": current.get("apparent_temperature"),
            "humidity_pct": current.get("relative_humidity_2m"),
            "wind_kmh": current.get("wind_speed_10m"),
            # Beside a wet day "clear sky now" reads as a contradiction.
            "conditions": _day_words(current.get("weather_code"), rain[0] if rain else None),
            "weather_code": current.get("weather_code"),
        },
        "daily": [
            {"date": day, "high_c": highs[i], "low_c": lows[i], "rain_chance_pct": rain[i],
             "conditions": _day_words(codes[i], rain[i]), "weather_code": codes[i]}
            for i, day in enumerate(dates)
        ],
        "source": ATTRIBUTION,
        # Shown under SPIDY's reply like web sources: the credit CC BY 4.0 asks for.
        "sources": [{"title": ATTRIBUTION, "url": SOURCE_URL}],
    }


async def forecast(city: str, days: int) -> dict | str:
    """The forecast for a city (cached for ten minutes), or an error code:
    city_not_found, weather_unavailable, or network_error for a hiccup."""
    key = (city.lower(), days)
    cached = _cache.get(key)
    if cached is not None and time.monotonic() - cached[0] < _CACHE_SECONDS:
        return cached[1]
    try:
        fetched = await _fetch(city, days)
    except (httpx.HTTPError, ValueError, KeyError):
        return "network_error"
    if isinstance(fetched, dict):
        _cache[key] = (time.monotonic(), fetched)
    return fetched


# --- "What's the weather in Dubai tomorrow?", answered by code -------------------------------

_PLAIN = re.compile(r"^\W*(?:(?:hi|hello|hey|spidy|please)\W+)*(?:what(?:['’]?s| is| will)|how(?:['’]?s| is| will)|tell me|"
                    r"show me|give me)\b.*\b(?:weather|forecast)\b|طقس", re.IGNORECASE)
_NOT_PLAIN = re.compile(
    r"\b(?:and|or|should|need|week\w*|month|trips?|travel\w*|days?|next|after|before|than|compared?|news|hour\w*|morning|"
    r"afternoon|evening|night|tonight|wind\w*|humid\w*|feels?|sea|why|usually|(?:mon|tues|wednes|thurs|fri|satur|sun)day)\b"
    r"|\d|[,،;:]|أسبوع|شهر|رحل|سفر|بعد|هل|صباح|مساء|ليل|رياح|رطوبة|يوم ال|الاثنين|الثلاثاء|الأربعاء|الخميس|الجمعة|السبت|الأحد|أيام",
    re.IGNORECASE)
_TOMORROW = re.compile(r"\btomorrow\b|(?<!\w)غد[اًا]*(?!\w)|بكرة", re.IGNORECASE)
_CITY_AR = {"Dubai": "دبي", "Abu Dhabi": "أبوظبي", "Sharjah": "الشارقة", "Ajman": "عجمان", "Umm Al Quwain": "أم القيوين",
            "Ras Al Khaimah": "رأس الخيمة", "Fujairah": "الفجيرة", "London": "لندن"}
_WMO_AR = {
    RAIN_LIKELY: "مطر محتمل",
    "clear sky": "سماء صافية", "mainly clear": "صافٍ غالبًا", "partly cloudy": "غائم جزئيًا", "overcast": "غائم",
    "fog": "ضباب", "freezing fog": "ضباب متجمد", "light drizzle": "رذاذ خفيف", "drizzle": "رذاذ",
    "heavy drizzle": "رذاذ كثيف", "freezing drizzle": "رذاذ متجمد", "light rain": "مطر خفيف", "rain": "مطر",
    "heavy rain": "مطر غزير", "freezing rain": "مطر متجمد", "light snow": "ثلج خفيف", "snow": "ثلج",
    "heavy snow": "ثلج كثيف", "snow grains": "حبيبات ثلج", "light showers": "زخات خفيفة", "showers": "زخات مطر",
    "heavy showers": "زخات غزيرة", "snow showers": "زخات ثلج", "heavy snow showers": "زخات ثلج كثيفة",
    "thunderstorm": "عاصفة رعدية", "thunderstorm with hail": "عاصفة رعدية مع برد",
}


def plain_day(text: str) -> int | None:
    """0 or 1 when the message asks only for the weather today or tomorrow, else None: the model answers the rest."""
    if not _PLAIN.search(text) or _NOT_PLAIN.search(text) or len(text.split()) > 12:
        return None
    return 1 if _TOMORROW.search(text) else 0


def sentence(data: dict, ahead: int, lang: str) -> str:
    """The forecast for today or tomorrow in one sentence; "" when a figure is missing. The Arabic is a DRAFT, written
    by Claude; not reviewed by a native speaker (W53)."""
    wanted = (uae_today() + timedelta(days=ahead)).isoformat()
    day = next((d for d in data.get("daily") or [] if d["date"] == wanted), None)
    if day is None or None in (day["high_c"], day["low_c"], day["rain_chance_pct"]) or day["conditions"] == "unknown":
        return ""
    low, high, rain = round(day["low_c"]), round(day["high_c"]), round(day["rain_chance_pct"])
    now = (data.get("current") or {}).get("temperature_c") if ahead == 0 else None
    likely = day["conditions"] == RAIN_LIKELY  # the chance then stands beside the words, and is said once
    if lang == "ar":
        sky = _WMO_AR.get(day["conditions"], day["conditions"]) + (f" ({rain}%)" if likely else "")
        said = (f"{'غدًا' if ahead else 'اليوم'} في {_CITY_AR.get(data['city'], data['city'])}: "
                f"{sky}، والحرارة بين {low} و{high}°C" + ("" if likely else f"، واحتمال المطر {rain}%"))
        return said + (f"، والحرارة الآن {round(now)}°C." if now is not None else ".")
    sky = f"{day['conditions']} ({rain}%)" if likely else day["conditions"]
    said = tidy(f"{'Tomorrow' if ahead else 'Today'} in {data['city']}: {sky}, {low} to {high}°C"
                + ("" if likely else f", with a {rain}% chance of rain"))
    return said + (f"; it is {round(now)}°C now." if now is not None else ".")


_ARTICLE = re.compile(r"\b([Aa]) (?=(?:8|11|18|8\d)\s?(?:%|per ?cent\b))")
_CHANCE = re.compile(r"(\d{1,3})\s?%")
_CLEAR = re.compile(r"\b(?:clear sk(?:y|ies)|mainly clear)\b|سماء صافية|صافٍ غالبًا", re.IGNORECASE)


def tidy(text: str) -> str:
    """Weather words, the model's too: "an 85% chance", and no clear sky in a sentence that gives rain 50% or more."""
    def wet(sentence: str) -> str:
        chances = [int(n) for n in _CHANCE.findall(sentence)]
        if not chances or min(chances) < RAIN_LIKELY_PCT or not re.search(r"\brain\b|مطر", sentence, re.IGNORECASE):
            return sentence
        return _CLEAR.sub(lambda m: _WMO_AR[RAIN_LIKELY] if m[0][0] > "z" else
                          RAIN_LIKELY.capitalize() if m[0][0].isupper() else RAIN_LIKELY, sentence)

    return _ARTICLE.sub(r"\1n ", "".join(wet(s) for s in re.split(r"(?<=[.!?؟\n])", text)))


def home_city(emirate: str | None) -> str:
    """The city for a household's "today" weather: its emirate, or Dubai."""
    wanted = " ".join(str(emirate or "").split()).lower()
    return next((e for e in EMIRATES if e.lower() == wanted), "Dubai")


async def today_in(city: str) -> dict | None:
    """Today's weather for the brief, or None when it can't be had. Only the
    city name leaves the server."""
    data = await forecast(city, 1)
    if not isinstance(data, dict) or not data.get("daily"):
        return None
    day, now = data["daily"][0], data["current"]
    return {
        "city": data["city"], "date": day["date"], "now_c": now["temperature_c"],
        "high_c": day["high_c"], "low_c": day["low_c"], "rain_chance_pct": day["rain_chance_pct"],
        "conditions": day["conditions"], "weather_code": day["weather_code"],
        "source": ATTRIBUTION, "source_url": SOURCE_URL,
    }


def _date(value) -> date | None:
    try:
        return date.fromisoformat(str(value or "")[:10])
    except ValueError:
        return None


def _no_forecast(city: str, start: date, end: date, last: date) -> ToolResult:
    return ToolResult(ok=False, data={
        "error": "no_forecast_yet", "city": city, "start_date": start.isoformat(), "end_date": end.isoformat(),
        "forecast_until": last.isoformat(),
        "note": "No forecast yet for these dates. Say that in a few words or leave the weather out; give no "
                "temperature and no chance of rain for the trip."},
        spoken_hint="There is no forecast yet for these dates.")


async def _handle(args: dict, context: ToolContext, db: AsyncSession) -> ToolResult:
    city = " ".join(str(args.get("city") or "Dubai").split())[:80] or "Dubai"
    try:
        days = max(1, min(_MAX_DAYS, int(args.get("days") or 3)))
    except (TypeError, ValueError):
        days = 3

    # For given dates, only those dates: today's weather is not the weather on a trip in three weeks.
    today, start, end = uae_today(), _date(args.get("start_date")), _date(args.get("end_date"))
    start = start or end
    if start is not None:
        end = max(end or start, start)
        last = today + timedelta(days=_MAX_DAYS - 1)
        if start > last or end < today:
            return _no_forecast(city, start, end, last)
        days = (min(end, last) - today).days + 1

    data = await forecast(city, days)
    if start is not None and isinstance(data, dict):
        daily = [d for d in data["daily"] if start.isoformat() <= d["date"] <= end.isoformat()]
        if not daily:
            return _no_forecast(city, start, end, last)
        data = {**{k: v for k, v in data.items() if k != "current"}, "daily": daily}
        if end > last:
            data["note"] = f"The forecast ends on {last.isoformat()}: there is none yet for the days after it."
        return ToolResult(ok=True, data=data, spoken_hint=f"The forecast for {data['city']} on those dates is ready.")
    if data == "network_error":
        failed = _unavailable("weather_unavailable")
        failed.data["retryable"] = True  # a network hiccup: the agent may try once more (ADR 0058)
        return failed
    if data == "city_not_found":
        return ToolResult(ok=False, data={"error": "city_not_found", "city": city},
                          spoken_hint=f"I couldn't find a place called {city}.")
    if isinstance(data, str):
        return _unavailable(data)

    now = data["current"]
    hint = f"In {data['city']} it's {now['temperature_c']}°C and {now['conditions']}."
    return ToolResult(ok=True, data=data, spoken_hint=hint)


WEATHER_FORECAST_TOOL = SimpleToolSpec(
    tool_id="weather_forecast",
    description=(
        "Current weather and a daily forecast (high, low, chance of rain, conditions) for a city. "
        "Defaults to Dubai. Use it for weather questions and when planning travel or outdoor plans. "
        "For a trip or any later day, give start_date and end_date: the result then covers only those dates. "
        "Forecasts go up to 14 days ahead; for later dates say the forecast isn't out yet."
    ),
    input_schema={
        "type": "object",
        "properties": {
            "city": {"type": "string", "description": "City name in English, e.g. 'London'. Default Dubai."},
            "days": {"type": "integer", "description": "Days of forecast, 1 to 14. Default 3."},
            "start_date": {"type": "string", "description": "First day wanted, YYYY-MM-DD, for a trip or a later day."},
            "end_date": {"type": "string", "description": "Last day wanted, YYYY-MM-DD."},
        },
    },
    risk_level=0,
    handler=_handle,
    agent="weather",
)
