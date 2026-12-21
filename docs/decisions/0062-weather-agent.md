# 0062. Weather agent: its own specialist, today's weather in the brief, the credit shown

- **Status:** Accepted (21 Dec 2026). The second of five agents in `docs/programme/AGENTS_PLAN.md`, on the
  user's "yes start the weather agent".
- **Relates to:** ADR 0061 (Travel agent), the weather tool (`docs/programme/DUBAI_DEMO_PLAN.md`).

## Context

- `weather_forecast` (Open-Meteo, no key) was built for the Dubai demo. It appeared as "Scout" in the
  activity steps, together with web research.
- Open-Meteo's data is CC BY 4.0, which asks for a credit. The tool returned the credit, but the app never
  showed it.
- The brief on Home said what needs attention, but nothing about the day itself.

## Decision

1. **Its own specialist.** `weather_forecast` belongs to "weather", named "Weather" (Arabic: الطقس) in the
   app. Web research stays with "Scout".
2. **The credit is shown.**
   - Every forecast carries `sources: [{"title": "Weather data by Open-Meteo.com (CC BY 4.0)",
     "url": "https://open-meteo.com"}]`, so the credit appears under SPIDY's reply like a web source, and is
     kept with the reply.
   - The brief's weather line has the credit as a link under it.
3. **Today's weather in the brief.**
   - A new endpoint, `GET /api/v1/compliance/briefing/weather`, returns today's high, low, chance of rain
     and sky for the household's emirate. Dubai is the default, and only the seven emirates' names are ever
     sent.
   - It is its own request, so a slow weather service never holds up the brief.
   - When Open-Meteo can't be reached, it returns `{"available": false}` and the line is left out.
   - It shares the tool's ten-minute cache, so opening Home again doesn't call Open-Meteo again.
   - "Read my brief" reads the weather after the brief.
   - The sky is worded in the app from the WMO weather code, in English and Arabic.
4. **No new service.** It uses the same Open-Meteo calls as before. Only a city name, then its coordinates,
   leave the server.

## Consequences

- Open-Meteo's free tier is for non-commercial use. A launch still needs a commercial plan or another
  provider (unchanged from the demo plan).
- The brief makes one more request on Home. It is cached and fails quietly.
- Tests never reach Open-Meteo (`tests/test_weather_agent.py`, 6 tests, plus the existing weather tests).
