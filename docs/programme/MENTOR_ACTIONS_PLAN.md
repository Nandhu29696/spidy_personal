# Mentor actions plan (12 Dec 2026)

Source: mentor session with Jeff Nelly, 11 Dec 2026 (`deliverables/Mentor_Session_2026-12-11_Notes.md`, untracked).
Deadline: **Tue 15 Dec 2026**, SPIDY Personal entry.

## Decisions (user, 12 Dec 2026)

| Question | Choice |
|---|---|
| Where the public judge demo runs | Render + Neon (`render.yaml`), separate from the dev Supabase project |
| Live AI in the demo | Live Gemini, capped: small allowance per demo account; the user sets a spending limit on a separate demo-only key |
| "SPIDY learns" scope | All three patterns: repeating bills, renewal lead times, late payments |

## Slices

| Slice | What | Mentor point | Priority |
|---|---|---|---|
| 39 | Judge demo with no login: `SPIDY_DEMO_MODE` (off by default), `POST /demo/start` creates a 24 h demo account and seeds the synthetic family; per-IP and daily caps; small AI allowance; worker purge of expired demo accounts; app skips sign-in when `EXPO_PUBLIC_SPIDY_DEMO=1`, shows a synthetic-data banner and Start over; approvals stay device-signed. Proofread the seed data | No login, realistic test data | Must |
| 40 | "SPIDY learns": `app/agent/insights.py` (plain code, no model call) finds repeating bills, renewal lead times and late payments; "Learn from my activity" toggle, off by default; "SPIDY noticed" cards with evidence, Accept through the approval levels, Dismiss remembered; daily 07:00 Dubai job; 6 months of synthetic history in the seed | Agent gets smarter with use | Must |
| 41 | Trust labels: "AI agent" badge on replies, brief and suggestions; first-run note; truthful toggle wording (patterns stay in the household, never used to train AI models); EN and AR | Disclosure and data toggle | Should |
| 42 | MCP read-only `family_outlook` (upcoming renewals and suggestions) for use inside Claude or ChatGPT | MCP must offer what only SPIDY has | Could |

## Submission

- Deploy the demo on Render + Neon (the user sets the secrets; nothing is deployed without the user's go-ahead).
- Deck: 7-second one-liner, vision first, then built today → next → after that; Arabic shown; "SPIDY learns" slide; one line on duplicate protection (approvals run once, `core.consumed_events`, outbox).
- 2-minute video script; the user records it.
- Built, next and planned stay clearly separate in every claim. Weather, news, medical and travel agents are roadmap items.
- Team titles (user, 12 Dec 2026): **Sugasini M**, founder and CEO; **Nandhakumar M**, CTO.

## Schedule

| Day | Work |
|---|---|
| Sat 12 | Slice 39 |
| Sun 13 | Slices 40 and 41 |
| Mon 14 | Deploy (with the user's OK), check the live link, deck and script; the user records |
| Tue 15 | Buffer, submit |

## Status (12 Dec 2026)

| Slice | Status | Notes |
|---|---|---|
| 39 | Built (98732a9), ADR 0048 | Not deployed: needs the user |
| 40 | Built, ADR 0049 | Differs from the plan above: suggestions are found when Home opens, not by a daily job; 3 months of synthetic history, not 6; the code is in `app/household/insights.py`. ADR 0049 says why |
| 41 | Built | "AI agent" tag on SPIDY's replies (Home and Chat), the brief and the suggestions card; a first-run note, once per device; the `learning` consent wording (EN, draft AR) |
| 42 | Built | MCP `family_outlook`: read-only; renewals without numbers, dated tasks, and what SPIDY noticed (only with consent, computed without writing) |
| Deck and script | Done (untracked, `deliverables/`) | The deck has the one-liner with names, a vision slide, "built today, next, later", a SPIDY learns slide and the runs-once line. The 2-minute script is in `deliverables/SPIDY_2min_Video_Script.md` |
