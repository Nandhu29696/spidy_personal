# Five more agents: Travel, Weather, News, Notification, Email

Written for: the SPIDY Personal team (Sugasini M, Nandhakumar M) and reviewers of the plan.

- **Agreed:** 21 Dec 2026, on "we need to include weather, Email, News, Travel, Notification agents also".
  This changes the competition brief's "no new agents": every agent here uses only services SPIDY already
  uses.
- **Order:** Travel, Weather, News, Notification, Email.

## How agents work in SPIDY today

SPIDY is one model turn with many tools. Each tool belongs to a named specialist (`agent` in
`app/tools/base.py`), and the activity steps show which one acted. The specialists so far are Listener,
Guardian, Planner, Doer, Scout and Memory. A new agent means:

- a specialist name;
- its tools;
- a line in the system prompt saying when to use them;
- its name in English and Arabic in the app.

Every action that touches other people, money or the outside world still goes through approval.

## What exists and what each agent adds

| Agent | Today | Adds | Size | Status |
|---|---|---|---|---|
| **Travel** | Nothing dedicated. Web research answers entry rules | `trip_check`: passports, residence visas and Emirates IDs against the trip dates, by fixed rules (ADR 0061). Weather and entry rules from the existing tools | Medium | **Built** (PR #25) |
| **Weather** | `weather_forecast` (Open-Meteo, no key), shown as "Scout" | Its own name. A "Dubai today" line in Today's brief. The Open-Meteo credit shown in the app (ADR 0062) | Small | **Built** (PR #26) |
| **News** | Web research can answer news questions | `news_brief`: UAE news on a topic, with dates and sources, through the same Google Search research and privacy filter | Small | **Built** (ADR 0063, PR #27). Needs Gemini search quota |
| **Notification** | In-app feed, live updates, quiet hours, expiry reminders | Today's summary in the feed each day (the brief and the weather), and `notifications_list` to read your own alerts (ADR 0064). A message to another member is held back: it needs a database permission decision | Medium | **Built** in part (ADR 0064, PR #28) |
| **Email** | Renewal pack emailed to your own verified address after approval | `email_draft`: an email drafted as a card (school, landlord, PRO). You send it from your own mail app, or SPIDY sends it to your own address after approval (ADR 0065) | Medium | **Built** (branch `feat/email-agent`) |

## Left out on purpose

- **Phone push notifications.** They need a new service (Expo push or Firebase). The app's own feed is used
  instead.
- **Reading the inbox.** It needs Google's restricted-scope review, which takes weeks.
- **Flights, hotels and booking.** They need new providers and payments. SPIDY never pays.

## Shared work

- Name the agents in the activity steps and the Tour, in English and Arabic.
- A decision record (ADR) for each agent that changes behaviour.
- Tests use stand-ins only: they never reach Google, Open-Meteo or a mailbox.
