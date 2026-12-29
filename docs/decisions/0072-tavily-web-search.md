# 0072. News and Scout search the web with Tavily

- **Status:** Accepted (29 Dec 2026). The owner asked for the setup and added the key. Checked with real searches on
  the laptop; not deployed.
- **Relates to:** ADR 0063 (News agent), ADR 0069 (AI limits), `docs/programme/TAVILY_SEARCH_PLAN.md`.

## Context

- News and Scout used Gemini's Google Search, which the free Gemini key does not allow, so both always failed.
- The owner cannot pay for billing. Tavily's free plan is 1,000 searches a month, with no card; requests stop when
  they are used up.
- Tavily's terms (read 29 Dec 2026, not in full) allow use inside a customer's own application. They do not mention
  public demos. The customer must tell its users. Tavily says it may use query data to improve its responses and
  may share queries with search index providers.

## Decision

1. **`TAVILY_API_KEY` turns it on.** Empty means Gemini's Google Search, as before.
2. **Tavily finds pages; Gemini writes the answer** only from their extracts, treated as data. No pages means no
  answer from memory.
3. **What leaves the server** is the cleaned question, without emails, card numbers or long numbers.
   News about the UAE is searched only in six UAE outlets: without them, "Dubai news" found home pages and videos.
4. **Limits:** `SPIDY_SEARCH_DAILY_LIMIT` searches a Dubai day (30), one credit each. The same search within 15
   minutes is answered from memory. Both are per server process and restart from zero with it.
5. **Refusals** pause search as before, and only the status code is logged.
6. **The app says so:** the text for "AI processing outside the UAE" names Tavily, in English and draft Arabic.

## Consequences

- One key is shared by everyone who uses the server.
- The "Try it" buttons of News and Scout are back. A server without `TAVILY_API_KEY` must not get this version:
  the buttons would lead to "can't search right now".
