"""weather_forecast: current weather and a daily forecast for a city (L0, read-only).

Data comes from Open-Meteo (https://open-meteo.com): no key, CC BY 4.0, and
its free tier is for non-commercial use, so a launch needs a commercial plan
or another provider (docs/programme/DUBAI_DEMO_PLAN.md). Only the city name,
then its coordinates, leave the server; nothing about the family does.

Tests never reach the network: `set_transport` swaps the HTTP transport, and
tests/conftest.py installs one that refuses every request unless a test
supplies its own.
"""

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
            "conditions": _describe(current.get("weather_code")),
            "weather_code": current.get("weather_code"),
        },
        "daily": [
            {"date": day, "high_c": highs[i], "low_c": lows[i], "rain_chance_pct": rain[i],
             "conditions": _describe(codes[i]), "weather_code": codes[i]}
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
