# Dubai demo plan (17 Dec 2026)

**Goal:** show SPIDY as a personal AI agent, not a chatbot. It listens, remembers, finds facts, plans, and does one real task after the family approves it.

**Source:** two feature lists from the user (16–17 Dec 2026):

- a ten-item agent list;
- "5 key features for the Dubai demo".

**Status:** a plan. Only the rows marked *Built* exist today. Every estimate assumes one developer and is a guess, not a commitment.

## The five demo features

| # | Feature | Today | Gap to close | Estimate |
|---|---|---|---|---|
| 1 | 3D assistant | A 2D animated orb | A stylised 3D SPIDY character that reacts to listening, thinking and speaking. Not a realistic human face | 1–2 weeks |
| 2 | Voice AI | *Built:* step 1, replies read by a natural Gemini AI voice (PR #11, ADR 0055). Step 2, a live two-way call with Gemini Live through SPIDY's server, on branch `feat/live-voice` (ADR 0056): web only, off by default, and each person must turn on Live voice in Privacy | Try a live call in a browser on the demo server, which needs the Nginx WebSocket location. Phones later | testing only |
| 3 | Memory | *Built:* "remember that…", recall, forget, and the memory screen | Demo polish only | 2–3 days |
| 4 | Smart agent | *Built:* task management, record lookup, general questions, weather and web research (PR #9, #10). Research is refused by the current key's quota until billing is on | Polish after demo rehearsal | about 1 week |
| 5 | Live automation | *Built (PR #10, ADR 0054):* email and Google Calendar after approval, only to the person's own verified address or calendar. Not yet tried with a real mailbox or Google account | Set up a real mailbox and the Google OAuth callback with named test users, then try both end to end. A WhatsApp test number is possible but untested | setup only |

**Total:** about 4–6 weeks.

### Rules that stay in force

- SPIDY never pays or submits.
- SPIDY sends only after approval, and only to the family's own verified addresses.
- The demo family stays synthetic.

## Demo story (about 90 seconds)

1. The presenter speaks to 3D SPIDY: "We're going to London next week."
2. SPIDY answers aloud with London's weather.
3. It finds that Adam's passport has expired.
4. It shows the UK entry rules with the official source link.
5. The presenter says, "Remember we prefer morning appointments." The plan changes.
6. The presenter says, "Prepare it." The approval appears on the phone.
7. The calendar event and the email arrive live.

## Build order

1. **Weather and research tools.** Done (PR #9); see below.
2. **Live automation:** calendar and email after approval. Done (PR #10).
3. **Voice.** Step 1, natural speaking voice: done (PR #11). Step 2, live two-way voice: built on `feat/live-voice`.
4. **3D assistant.**
5. **Memory polish.**

## The wider ten-item plan

| Phase | When | What |
|---|---|---|
| 0 | Now | A page that reads without JavaScript, for reviewers whose tools can't run the app. A README section. Call SPIDY an "agent", not a "chatbot" |
| 1 | January 2027 | ADR 0053 encryption steps 3–9; push notifications |
| 2 | February–March | Travel and weather, research, voice, routines, finance |
| 3 | From March | Emergency card. Email and WhatsApp as drafts. Apply to Google and Meta early, because their reviews take weeks |
| 4 | Later | 3D assistant, if it hasn't moved earlier for the demo |

## Weather and research: what this branch builds

| Tool | Level | What leaves the server | Notes |
|---|---|---|---|
| `weather_forecast` | L0, read-only | Only the city name and its coordinates, sent to Open-Meteo | Open-Meteo needs no key. Its free tier is for non-commercial use and needs attribution (CC BY 4.0). Before launch, buy a commercial plan or switch provider. Default city: Dubai |
| `web_research` | L0, read-only | The research question, sent to Google Gemini with Google Search grounding | Runs as a separate model call; the turn's meter counts its tokens. Google bills search grounding separately, and the meter does not count that charge. Card numbers are masked; the model is told to keep family names and document numbers out of the question. The answer lists its source links. Not offered to MCP clients |

**Live check, 17 Dec 2026:**

- **Weather works.** Open-Meteo returned real London and Dubai weather. SPIDY chose the weather tool on its own and answered in English and Arabic.
- **Research is blocked.** Google refused every Google Search request from the current key: "You exceeded your current quota, please check your plan and billing details." Ordinary Gemini calls on the same key work. Search grounding seems to need billing turned on in Google AI Studio. Until then, SPIDY says it couldn't look the question up and points to the official site.
- **Research is not yet proven live.** Google's real research reply has not been seen yet. The code follows Google's documentation, and the tests use a fake.
- **Research pauses after a refusal.** After Google refuses, research pauses for five minutes, so one message doesn't wait on Google again and again.

**Before launch, still open:**

- **Google Search grounding terms.** Google asks apps to show the "Search Suggestions" it returns. Check the current terms and show them if they're required.
- **Source links.** Google returns them as redirect links. SPIDY shows the site name Google gives, as a "Sources from the web" line under the reply, and in "Why?". Since 19 Dec 2026 (migration 0034) the links are stored with the reply, so the line stays after a reload; they are also in the activity trace.

## Decisions waiting for the user

- The Dubai demo date.
- The live automation channel:
  - calendar plus email (recommended);
  - or WhatsApp.
- The 3D style: a SPIDY character or a 3D orb.
- Whether voice audio may go to Google.
- Whether to start the Google and Meta applications in January.
