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

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from app.tools.base import SimpleToolSpec, ToolContext, ToolResult

_GEOCODE_URL = "https://geocoding-api.open-meteo.com/v1/search"
_FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
_TIMEOUT_SECONDS = 8.0
_CACHE_SECONDS = 600
_MAX_DAYS = 14
ATTRIBUTION = "Weather data by Open-Meteo.com (CC BY 4.0)"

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
        },
        "daily": [
            {"date": day, "high_c": highs[i], "low_c": lows[i], "rain_chance_pct": rain[i],
             "conditions": _describe(codes[i])}
            for i, day in enumerate(dates)
        ],
        "source": ATTRIBUTION,
    }


async def _handle(args: dict, context: ToolContext, db: AsyncSession) -> ToolResult:
    city = " ".join(str(args.get("city") or "Dubai").split())[:80] or "Dubai"
    try:
        days = max(1, min(_MAX_DAYS, int(args.get("days") or 3)))
    except (TypeError, ValueError):
        days = 3

    key = (city.lower(), days)
    cached = _cache.get(key)
    if cached is not None and time.monotonic() - cached[0] < _CACHE_SECONDS:
        data = cached[1]
    else:
        try:
            fetched = await _fetch(city, days)
        except (httpx.HTTPError, ValueError, KeyError):
            failed = _unavailable("weather_unavailable")
            failed.data["retryable"] = True  # a network hiccup: the agent may try once more (ADR 0058)
            return failed
        if fetched == "city_not_found":
            return ToolResult(ok=False, data={"error": "city_not_found", "city": city},
                              spoken_hint=f"I couldn't find a place called {city}.")
        if isinstance(fetched, str):
            return _unavailable(fetched)
        data = fetched
        _cache[key] = (time.monotonic(), data)

    now = data["current"]
    hint = f"In {data['city']} it's {now['temperature_c']}°C and {now['conditions']}."
    return ToolResult(ok=True, data=data, spoken_hint=hint)


WEATHER_FORECAST_TOOL = SimpleToolSpec(
    tool_id="weather_forecast",
    description=(
        "Current weather and a daily forecast (high, low, chance of rain, conditions) for a city. "
        "Defaults to Dubai. Use it for weather questions and when planning travel or outdoor plans. "
        "Forecasts go up to 14 days ahead; for later dates say the forecast isn't out yet."
    ),
    input_schema={
        "type": "object",
        "properties": {
            "city": {"type": "string", "description": "City name in English, e.g. 'London'. Default Dubai."},
            "days": {"type": "integer", "description": "Days of forecast, 1 to 14. Default 3."},
        },
    },
    risk_level=0,
    handler=_handle,
    agent="scout",
)
