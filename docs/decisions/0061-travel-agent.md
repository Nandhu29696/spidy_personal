# 0061. Travel agent: the family's documents against a trip, by fixed rules

- **Status:** Accepted (21 Dec 2026). The first of five agents in `docs/programme/AGENTS_PLAN.md`, on the
  user's "start with travel agent".
- **Relates to:** ADR 0012 (renewal planner), ADR 0058 (agent reliability), the weather and research tools
  (`docs/programme/DUBAI_DEMO_PLAN.md`).

## Context

- Dubai families travel often. The documents that decide whether a trip works are the ones SPIDY already
  keeps: passports, residence visas and Emirates IDs.
- Before this change SPIDY could answer entry-rule questions with web research and give the weather, but
  nothing checked the family's own documents against travel dates.
- The competition brief said no new outside services. This agent needs none.

## Decision

1. **A new read-only tool, `trip_check`** (`app/tools/travel.py`, risk level 0, specialist "travel").
   - It takes a destination, a departure date, a return date and optionally the travellers (default: the
     whole family).
   - It reads the household's own documents and returns, for each traveller and document: ready, check,
     caution or blocked, with a plain reason.
2. **Fixed rules, no model and no network.** The same documents and dates always give the same answer.
   The destination is only echoed back. The rules are SPIDY planning policy, labelled as such, like the
   renewal rules (ADR 0012):

   | Document | Blocked | Caution | Check |
   |---|---|---|---|
   | Passport | Expired, or expires before or during the trip | Fewer than 180 days left after the return | Not recorded |
   | Residence visa | Expires before the return | Fewer than 30 days left after the return; trip longer than 180 days | Not recorded |
   | Emirates ID | Never | Expires before the return | Not recorded |

3. **The agent composes the rest from existing tools.** The system prompt asks it to:
   - give who is blocked first;
   - call `weather_forecast` when the forecast is out (`forecast_available`, within 14 days);
   - ask `web_research` a general question about the destination's entry rules, with no names or numbers;
   - say that `trip_check` books nothing, and offer reminders for anything blocked.
4. **The app** names the specialist "Travel" (Arabic: السفر) in the activity steps. It adds a trip question
   to the Ask SPIDY and Chat suggestions, with dates 20 and 30 days ahead. With the synthetic demo family
   the check finds Adam's expired passport and Omar's visa running out during the trip.
5. **Not offered to MCP.** MCP keeps its own short list of tools; adding to it is a separate decision.

## Consequences

- Travel advice about the family's own documents is deterministic and testable (`tests/test_travel.py`,
  15 tests). Tests use the synthetic family and never reach the network.
- Entry rules still come from web research. They depend on Gemini's search quota, and SPIDY names the
  source and suggests the official site.
- No booking, flight status or hotel features: those would need new outside services.
- Nationality is not recorded, so `trip_check` cannot say whether a visa is needed for the destination. It
  says so through its `rules` note and leaves that to research.
