# 0063. News agent: recent news with dates and sources, through the same grounded search

- **Status:** Accepted (21 Dec 2026). The third of five agents in `docs/programme/AGENTS_PLAN.md`, on the
  user's "yes start the news agent".
- **Relates to:** ADR 0061 (Travel agent), ADR 0062 (Weather agent), the research tool
  (`docs/programme/DUBAI_DEMO_PLAN.md`), ADR 0058 (no retry for paid searches).

## Context

- `web_research` (Gemini with Google Search grounding) could answer news questions, but it was told to answer
  in five sentences with no dates required. A news answer without dates or outlets can't be checked and can be
  out of date without saying so.
- No new outside service was wanted. Research already goes through the turn's metered model, with a privacy
  filter and a pause after Google refuses.

## Decision

1. **A new read-only tool, `news_brief`** (`app/tools/news.py`, risk level 0, specialist "news").
   - It takes a topic, a place (default: the UAE) and how many days back (default 7, at most 30).
2. **The same search as research.**
   - `research.ask()` is now shared: one grounded call through the turn's model.
   - The same filter on what leaves the server: card numbers masked; emails and long numbers removed.
   - The same five-minute pause after Google refuses, shared with `web_research`.
   - No search outside an agent turn, so MCP gets none.
3. **Dated items only.** The model is told:
   - today's date and the period;
   - to list up to five items, newest first, each with its date, one sentence and the outlet;
   - to prefer established outlets and official sources such as WAM;
   - never to invent a headline, a date or an outlet;
   - to say so when nothing was published.
4. **The agent's prompt** sends news questions to `news_brief` instead of `web_research`. It asks the agent to
   give each item's date and outlet, to say the news may have moved on, and never to add items the tool didn't
   return.
5. **Never tried twice.** `news_brief` joins `web_research` in `_NO_RETRY`: each call is a paid search.
6. **The app.** The specialist is named "News" (Arabic: الأخبار). "What's the news in Dubai this week?" is
   added to the Ask SPIDY and Chat suggestions. Sources show under the reply as for research.
7. **Not offered to MCP.**

## Consequences

- News works only while the Gemini key's search quota allows it. Earlier, research was refused by the quota.
  When it is refused, SPIDY says it can't get the news and points to a news site, without retrying.
- The model's summary is still a model's summary. The dates and outlets make it checkable, and the sources are
  shown.
- Tests never reach Google (`tests/test_news.py`, 7 tests).
