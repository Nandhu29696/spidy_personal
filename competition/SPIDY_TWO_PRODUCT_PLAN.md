# SPIDY: Two Products, Two Award Categories (draft plan, 9 Dec 2026)

| Product | Category | Who it serves |
|---|---|---|
| **SPIDY Personal AI Agent** | Best Personal AI Agent: "enhance everyday life through personalised assistance, productivity and accessibility" | A UAE resident and their family |
| **SPIDY Business AI Agent** | Best Business AI Agent: "solve business challenges, streamline operations, boost productivity" | UAE SME owners, office managers, PRO businesses |

**Client for both:** React Native with Expo. One codebase gives the **website** (Expo web) and the **Android/iOS app**.

## 0. Decisions (confirmed 9 Dec 2026)

- **Two entries:** allowed by the rules (confirmed by the user).
- **Official deadline:** **15 Dec 2026**. That leaves 6 days.
- **Clients:** React Native with Expo, for both web and mobile.
- **Backend:** both products run on **one tested SPIDY backend**, deployed twice with separate databases. A second stack (Daftar's or Nivora's backend) wouldn't fit in 6 days.
- **Still to confirm:**
  - Daftar is **not** entered separately; its ideas go into SPIDY Personal. *(Assumed.)*
  - Ownership of the three repos.
  - Nivora's git history holds database backups: don't reuse that repo as-is.

## 1. Making the two products clearly different

| | Personal | Business |
|---|---|---|
| **Main user** | Individual (and family sponsor) | Company owner / office manager (plus PRO businesses managing client companies) |
| **Core job** | "Run my life admin": my family's documents, renewals, bills to remember, calendar, email triage, daily brief | "Keep my company compliant": employees' passport, visa, Emirates ID, trade licence; renewal packs; team overview; audit |
| **Agent's actions** | Reminders, calendar events, email *drafts*, checklists | Renewal packs, employee messages, calendar for the office, compliance report |
| **Signature screens** | Daily brief, family wallet, Ask SPIDY, approvals | Mission console (workflow graph, live trace), team grid, approval queue, audit log |
| **Key data** | Personal / family | Company / employees (multi-user, roles) |
| **Accessibility** | Arabic + English, voice in and out, large-text mode | Arabic + English; mainly desktop web, with mobile for approvals |

Both products share an **engine**, not a product. The shared engine is:
- the agent loop with a trace;
- the Guardian;
- payload-bound approvals with device signing;
- the document Reader;
- the rules planner;
- the MCP server.

## 2. What comes from where

| Source | Goes into |
|---|---|
| **SPIDY backend** (the Compliance Desk) | Shared engine. The business domain (planner, packs, MCP) becomes **Business**. |
| **SPIDY web console** | Its design ideas move into the React Native web app for Business. The console itself retires afterwards. |
| **Daftar** | **Personal:** Arabic/English reader with date checks, sourced rules, family members, watcher plus push, 41-case eval. Flutter screens are only a design reference. |
| **Nivora** (React Native / Expo) | **Starting point for both apps:** Expo setup, web shell, approval cards, chat with tool cards, brief. **Personal backend features:** tasks, Gmail/Calendar (drafts only), worker, conversation memory, field encryption (AES-GCM), MFA and refresh-token rotation. |
| **SPIDY Flutter app** | Frozen: voice and avatar parked. Its Android Keystore signing code is ported into a React Native native module. |

**Dropped:**
- Nivora's health, UK news and travel features;
- Supabase auth;
- the keyword "multi-agent" router.

## 3. Architecture

```
apps/
  personal/        Expo app: Android, iOS, web
  business/        Expo app: Android, iOS, web
packages/
  ui/              shared components: approval card, trace timeline, workflow graph
  client/          API client + request signing (native: Keystore module; web: WebCrypto)
backend/
  core/            agent loop, guardian, approvals, trace, reader, LLM providers, MCP
  personal/        family docs, tasks, calendar/email drafts, brief
  business/        companies, employees, renewal packs, team, PRO accounts
```

- **Deployment:** two separate deployments (Personal and Business), each with its own database, from one repo.
- **Device signing in React Native:** reuse the Kotlin Keystore code from SPIDY as an Expo native module, which needs an Expo *dev build* (not Expo Go). The web app keeps WebCrypto keys that can't be extracted (already working in the console).
- **AI:** Gemini (measured) as the main model, with an OpenAI-compatible fallback (Daftar's or Nivora's gateway) and cost tracking.

## 4. Six-day schedule (deadline 15 Dec)

| Day | Build | Owner |
|---|---|---|
| **Wed 9** | Plan; Expo monorepo (`apps/business`, `apps/personal`, `packages/ui`, `packages/client`); request signing in TypeScript (WebCrypto for web) | Claude |
| **Thu 10** | **Mentor meeting** (see `SPIDY_MENTOR_BRIEF.md`). Business app (web): login, briefing, command, live trace and workflow graph, approval cards, results, team, audit, document scan | User: meeting. Claude: build |
| **Fri 11** | Business app (Android): Expo dev build with a Keystore signing module. Render + Neon: Business deployment live | User: Render/Neon accounts, install on the phone |
| **Sat 12** | Personal backend: household + family members, sponsor → dependant visa link, personal reminders, daily brief; tests; live eval | Claude |
| **Sun 13** | Personal app (web + Android): daily brief read aloud, family wallet, scan, ask by voice, approvals, Arabic labels; second deployment | Claude; user tests on the phone |
| **Mon 14** | Both: live evals, test results, decks, demo scripts. **Record** both 2-minute demos and both 6-minute pitches | User records |
| **Tue 15** | Buffer, final checks, **submit** | User |

**Fallback if React Native slips:**
- **Business:** submit with the existing web console and Flutter app (already working, tested live).
- **Personal:** keep it web-first.

**What each entry's demo shows (kept different on purpose):**
- **Business:** owner at a desktop, mission console, team of employees, renewal pack, approval on the phone, audit.
- **Personal:** a resident on the phone, spoken morning brief, family wallet (spouse and child depend on the sponsor's visa), scan a document, approve reminders, everything in Arabic and English.

## 5. Risks
- **Rules:** two entries from one team, or shared code, may not be allowed. This decides everything else.
- **React Native rewrite:** the Business features already work in Flutter and the web console; rewriting them costs time without adding value for judges.
- **Device signing on React Native needs native code.** Without it, approvals lose hardware-backed keys on mobile.
- **External verification:** Gmail and WhatsApp need Google and Meta verification, so they stay as drafts and links.
