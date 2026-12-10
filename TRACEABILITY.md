# SPIDY Personal: traceability

One row per blueprint item. Gap check: `python docs/scripts/trace_check.py`. The script reads the required items straight from `SPIDY_PERSONAL_BLUEPRINT.md` and `design/FIGMA_SPEC.md`, so no row can be left out silently.

**Status values.**

| Status | Meaning | What the row must show |
|---|---|---|
| **Done** | Meets the definition of done in `SPIDY_PERSONAL_BUILD_PROMPT.md`. | Evidence: Figma frame link, file paths, test names and the date of the phone check. |
| **In progress** | Work has started in this programme. | What exists and what is still missing. |
| **Built** | A [Built] slice was already in the code before this programme. It does not yet meet the definition of done. | The code path and the tests. |
| **Not started** | In scope for a programme phase. Nothing has been done yet. | The target phase. |
| **Deferred** | [Advanced] or [Future], or moved out of the current scope. | The reason and the target blueprint phase. |
| **N/A** | The item does not apply. For example, a static screen has no empty state. | The reason. |

**Phase column.** `D` is the Figma design phase. `0` to `5` are the blueprint phases in §24. `D/2` means designed in D and built in Phase 2. A `-` means no phase applies.

**ID prefixes.**

| Prefix | What it covers |
|---|---|
| SCR | Screen × state |
| CMP | §19.3 component |
| MOD | Module A to K |
| PM | §5.13.1 permission-matrix row |
| WF | §16 workflow |
| AG | Agent P0 to P11 |
| TBL | §12 table |
| API | §14.10 endpoint (`B` built, `T` target) |
| INT | §15.2 integration, with its tier in the Item column |
| GATE | §25.5 release gate |
| PP | §29.2 pre-pitch task |
| FRM | Figma frame named in `design/FIGMA_SPEC.md` §6 |

Last updated: 10 Dec 2026, Phase 0 (branch `phase-0-competition`). **The user waived the Figma file on 10 Dec 2026** and asked for sample screen images instead; the user approved the 13 sample images on 10 Dec 2026, so their `FRM-…` rows are Done. `AR/05 Home/Default` stays In progress until a native speaker reviews the Arabic, and the new `ARW/05 Home/Default` image awaits approval. The other frame rows are N/A: those states are built in code straight from `design/FIGMA_SPEC.md` and tracked by their `SCR-…` rows. Submission date: 15 Dec 2026 (confirmed by the user).

| ID | Blueprint ref | Item | Phase | Status | Evidence |
|---|---|---|---|---|---|
| SCR-01-DEFAULT | §19.4 | Splash: default | D/2 | In progress | Spec design/FIGMA_SPEC.md §6.1; frame `M/01 Splash/Default`: Figma waived by the user on 10 Dec 2026. Code: app/src/app/index.tsx (spinner while session restores) |
| SCR-01-LOADING | §19.4 | Splash: loading | D/2 | In progress | Spec design/FIGMA_SPEC.md §6.1; frame `M/01 Splash/Loading`: Figma waived by the user on 10 Dec 2026. Code: app/src/app/index.tsx (spinner while session restores) |
| SCR-01-EMPTY | §19.4 | Splash: empty | D/2 | N/A | Reason: No data on this screen (§19.4). Spec design/FIGMA_SPEC.md §6.1 |
| SCR-01-ERROR | §19.4 | Splash: error | D/2 | In progress | Spec design/FIGMA_SPEC.md §6.1; frame `M/01 Splash/Error`: Figma waived by the user on 10 Dec 2026. Code: app/src/app/index.tsx (spinner while session restores) |
| SCR-01-OFFLINE | §19.4 | Splash: offline | D/2 | In progress | Spec design/FIGMA_SPEC.md §6.1; frame `M/01 Splash/Offline`: Figma waived by the user on 10 Dec 2026. Code: app/src/app/index.tsx (spinner while session restores) |
| SCR-01-DENIED | §19.4 | Splash: denied | D/2 | N/A | Reason: No data on this screen (§19.4). Spec design/FIGMA_SPEC.md §6.1 |
| SCR-02-DEFAULT | §19.5 | Onboarding: default | D/2 | In progress | Spec design/FIGMA_SPEC.md §6.2; frame `M/02 Onboarding/Language`: Figma waived by the user on 10 Dec 2026. Code: none (promises appear on the sign-in card) |
| SCR-02-LOADING | §19.5 | Onboarding: loading | D/2 | N/A | Reason: Static pages before sign-up (§19.5: 'No loading'). Spec design/FIGMA_SPEC.md §6.2 |
| SCR-02-EMPTY | §19.5 | Onboarding: empty | D/2 | N/A | Reason: Static pages before sign-up (§19.5: 'No loading'). Spec design/FIGMA_SPEC.md §6.2 |
| SCR-02-ERROR | §19.5 | Onboarding: error | D/2 | N/A | Reason: Static pages before sign-up (§19.5: 'No loading'). Spec design/FIGMA_SPEC.md §6.2 |
| SCR-02-OFFLINE | §19.5 | Onboarding: offline | D/2 | In progress | Spec design/FIGMA_SPEC.md §6.2; frame `M/02 Onboarding/Offline`: Figma waived by the user on 10 Dec 2026. Code: none (promises appear on the sign-in card) |
| SCR-02-DENIED | §19.5 | Onboarding: denied | D/2 | N/A | Reason: Static pages before sign-up (§19.5: 'No loading'). Spec design/FIGMA_SPEC.md §6.2 |
| SCR-03-DEFAULT | §19.6 | Registration and login: default | D/1/2 | In progress | Spec design/FIGMA_SPEC.md §6.3; frame `M/03 Auth/SignIn`: Figma waived by the user on 10 Dec 2026. Code: app/src/ui/signin.tsx; backend/app/auth/router.py |
| SCR-03-LOADING | §19.6 | Registration and login: loading | D/1/2 | In progress | Spec design/FIGMA_SPEC.md §6.3; frame `M/03 Auth/Busy`: Figma waived by the user on 10 Dec 2026. Code: app/src/ui/signin.tsx; backend/app/auth/router.py |
| SCR-03-EMPTY | §19.6 | Registration and login: empty | D/1/2 | N/A | Reason: Pre-auth screen: nothing to be empty or denied. Spec design/FIGMA_SPEC.md §6.3 |
| SCR-03-ERROR | §19.6 | Registration and login: error | D/1/2 | In progress | Spec design/FIGMA_SPEC.md §6.3; frame `M/03 Auth/Error`: Figma waived by the user on 10 Dec 2026. Code: app/src/ui/signin.tsx; backend/app/auth/router.py |
| SCR-03-OFFLINE | §19.6 | Registration and login: offline | D/1/2 | In progress | Spec design/FIGMA_SPEC.md §6.3; frame `M/03 Auth/Offline`: Figma waived by the user on 10 Dec 2026. Code: app/src/ui/signin.tsx; backend/app/auth/router.py |
| SCR-03-DENIED | §19.6 | Registration and login: denied | D/1/2 | N/A | Reason: Pre-auth screen: nothing to be empty or denied. Spec design/FIGMA_SPEC.md §6.3 |
| SCR-04-DEFAULT | §19.7 | Personalization (household setup): default | D/2 | In progress | Spec design/FIGMA_SPEC.md §6.4; frame `M/04 Setup/Step1-You`: Figma waived by the user on 10 Dec 2026. Code: only 'Load the demo family' (app/src/app/index.tsx) |
| SCR-04-LOADING | §19.7 | Personalization (household setup): loading | D/2 | In progress | Spec design/FIGMA_SPEC.md §6.4; frame `M/04 Setup/Saving`: Figma waived by the user on 10 Dec 2026. Code: only 'Load the demo family' (app/src/app/index.tsx) |
| SCR-04-EMPTY | §19.7 | Personalization (household setup): empty | D/2 | In progress | Spec design/FIGMA_SPEC.md §6.4; frame `M/04 Setup/Empty`: Figma waived by the user on 10 Dec 2026. Code: only 'Load the demo family' (app/src/app/index.tsx) |
| SCR-04-ERROR | §19.7 | Personalization (household setup): error | D/2 | In progress | Spec design/FIGMA_SPEC.md §6.4; frame `M/04 Setup/Error`: Figma waived by the user on 10 Dec 2026. Code: only 'Load the demo family' (app/src/app/index.tsx) |
| SCR-04-OFFLINE | §19.7 | Personalization (household setup): offline | D/2 | In progress | Spec design/FIGMA_SPEC.md §6.4; frame `M/04 Setup/Offline`: Figma waived by the user on 10 Dec 2026. Code: only 'Load the demo family' (app/src/app/index.tsx) |
| SCR-04-DENIED | §19.7 | Personalization (household setup): denied | D/2 | In progress | Spec design/FIGMA_SPEC.md §6.4; frame `M/04 Setup/Denied`: Figma waived by the user on 10 Dec 2026. Code: only 'Load the demo family' (app/src/app/index.tsx) |
| SCR-05-DEFAULT | §19.8 | AI home dashboard: default | D/0/2 | In progress | Spec design/FIGMA_SPEC.md §6.5; frame `M/05 Home/Default`; AR twin `AR/05 Home/Default`: Figma waived by the user on 10 Dec 2026; sample image design/screens/01-home.png, design/screens/07-home-arabic.png, design/screens/08-home-web.png. Code: app/src/app/index.tsx (HomeScreen) Phase 0 (10 Dec 2026): restyled to SPIDY Night with readiness ring, 90-day timeline, approval card with fingerprint strip, English/Arabic bundle (app/src/i18n/) and RTL; Arabic web image design/screens/14-home-web-arabic.png. Still missing: phone check |
| SCR-05-LOADING | §19.8 | AI home dashboard: loading | D/0/2 | In progress | Spec design/FIGMA_SPEC.md §6.5; frame `M/05 Home/Loading`; AR twin `AR/05 Home/Loading`: Figma waived by the user on 10 Dec 2026. Code: app/src/app/index.tsx (HomeScreen) |
| SCR-05-EMPTY | §19.8 | AI home dashboard: empty | D/0/2 | In progress | Spec design/FIGMA_SPEC.md §6.5; frame `M/05 Home/Empty`; AR twin `AR/05 Home/Empty`: Figma waived by the user on 10 Dec 2026. Code: app/src/app/index.tsx (HomeScreen) |
| SCR-05-ERROR | §19.8 | AI home dashboard: error | D/0/2 | In progress | Spec design/FIGMA_SPEC.md §6.5; frame `M/05 Home/Error`; AR twin `AR/05 Home/Error`: Figma waived by the user on 10 Dec 2026. Code: app/src/app/index.tsx (HomeScreen) |
| SCR-05-OFFLINE | §19.8 | AI home dashboard: offline | D/0/2 | In progress | Spec design/FIGMA_SPEC.md §6.5; frame `M/05 Home/Offline`; AR twin `AR/05 Home/Offline`: Figma waived by the user on 10 Dec 2026. Code: app/src/app/index.tsx (HomeScreen) |
| SCR-05-DENIED | §19.8 | AI home dashboard: denied | D/0/2 | In progress | Spec design/FIGMA_SPEC.md §6.5; frame `M/05 Home/Denied`: Figma waived by the user on 10 Dec 2026. Code: app/src/app/index.tsx (HomeScreen) |
| SCR-06-DEFAULT | §19.9 | AI chat: default | D/2 | In progress | Spec design/FIGMA_SPEC.md §6.6; frame `M/06 Chat/Thread`; AR twin `AR/06 Chat/Thread`: Figma waived by the user on 10 Dec 2026; sample image design/screens/02-chat.png. Code: single-turn chat inside Home: app/src/ui/command.tsx, trace.tsx |
| SCR-06-LOADING | §19.9 | AI chat: loading | D/2 | In progress | Spec design/FIGMA_SPEC.md §6.6; frame `M/06 Chat/Loading`; AR twin `AR/06 Chat/Loading`: Figma waived by the user on 10 Dec 2026. Code: single-turn chat inside Home: app/src/ui/command.tsx, trace.tsx |
| SCR-06-EMPTY | §19.9 | AI chat: empty | D/2 | In progress | Spec design/FIGMA_SPEC.md §6.6; frame `M/06 Chat/Empty`; AR twin `AR/06 Chat/Empty`: Figma waived by the user on 10 Dec 2026. Code: single-turn chat inside Home: app/src/ui/command.tsx, trace.tsx |
| SCR-06-ERROR | §19.9 | AI chat: error | D/2 | In progress | Spec design/FIGMA_SPEC.md §6.6; frame `M/06 Chat/Error-Model`; AR twin `AR/06 Chat/Error-Model`: Figma waived by the user on 10 Dec 2026. Code: single-turn chat inside Home: app/src/ui/command.tsx, trace.tsx |
| SCR-06-OFFLINE | §19.9 | AI chat: offline | D/2 | In progress | Spec design/FIGMA_SPEC.md §6.6; frame `M/06 Chat/Offline`; AR twin `AR/06 Chat/Offline`: Figma waived by the user on 10 Dec 2026. Code: single-turn chat inside Home: app/src/ui/command.tsx, trace.tsx |
| SCR-06-DENIED | §19.9 | AI chat: denied | D/2 | In progress | Spec design/FIGMA_SPEC.md §6.6; frame `M/06 Chat/Denied`: Figma waived by the user on 10 Dec 2026. Code: single-turn chat inside Home: app/src/ui/command.tsx, trace.tsx |
| SCR-07-DEFAULT | §19.10 | Voice assistant: default | D/2/4 | In progress | Spec design/FIGMA_SPEC.md §6.7; frame `M/07 Voice/Idle`: Figma waived by the user on 10 Dec 2026. Code: app/src/home/voice.ts (web mic and read-aloud, not verified) |
| SCR-07-LOADING | §19.10 | Voice assistant: loading | D/2/4 | In progress | Spec design/FIGMA_SPEC.md §6.7; frame `M/07 Voice/Loading`: Figma waived by the user on 10 Dec 2026. Code: app/src/home/voice.ts (web mic and read-aloud, not verified) |
| SCR-07-EMPTY | §19.10 | Voice assistant: empty | D/2/4 | In progress | Spec design/FIGMA_SPEC.md §6.7; frame `M/07 Voice/Empty`: Figma waived by the user on 10 Dec 2026. Code: app/src/home/voice.ts (web mic and read-aloud, not verified) |
| SCR-07-ERROR | §19.10 | Voice assistant: error | D/2/4 | In progress | Spec design/FIGMA_SPEC.md §6.7; frame `M/07 Voice/Error-MicDenied`: Figma waived by the user on 10 Dec 2026. Code: app/src/home/voice.ts (web mic and read-aloud, not verified) |
| SCR-07-OFFLINE | §19.10 | Voice assistant: offline | D/2/4 | In progress | Spec design/FIGMA_SPEC.md §6.7; frame `M/07 Voice/Offline`: Figma waived by the user on 10 Dec 2026. Code: app/src/home/voice.ts (web mic and read-aloud, not verified) |
| SCR-07-DENIED | §19.10 | Voice assistant: denied | D/2/4 | In progress | Spec design/FIGMA_SPEC.md §6.7; frame `M/07 Voice/Denied`: Figma waived by the user on 10 Dec 2026. Code: app/src/home/voice.ts (web mic and read-aloud, not verified) |
| SCR-08-DEFAULT | §19.11 | Agent marketplace: default | D/2 | In progress | Spec design/FIGMA_SPEC.md §6.8; frame `M/08 Agents/Default`: Figma waived by the user on 10 Dec 2026. Code: none |
| SCR-08-LOADING | §19.11 | Agent marketplace: loading | D/2 | In progress | Spec design/FIGMA_SPEC.md §6.8; frame `M/08 Agents/Loading`: Figma waived by the user on 10 Dec 2026. Code: none |
| SCR-08-EMPTY | §19.11 | Agent marketplace: empty | D/2 | In progress | Spec design/FIGMA_SPEC.md §6.8; frame `M/08 Agents/Empty`: Figma waived by the user on 10 Dec 2026. Code: none |
| SCR-08-ERROR | §19.11 | Agent marketplace: error | D/2 | In progress | Spec design/FIGMA_SPEC.md §6.8; frame `M/08 Agents/Error`: Figma waived by the user on 10 Dec 2026. Code: none |
| SCR-08-OFFLINE | §19.11 | Agent marketplace: offline | D/2 | In progress | Spec design/FIGMA_SPEC.md §6.8; frame `M/08 Agents/Offline`: Figma waived by the user on 10 Dec 2026. Code: none |
| SCR-08-DENIED | §19.11 | Agent marketplace: denied | D/2 | In progress | Spec design/FIGMA_SPEC.md §6.8; frame `M/08 Agents/Denied`: Figma waived by the user on 10 Dec 2026. Code: none |
| SCR-09-DEFAULT | §19.12 | Personal memory: default | D/2 | In progress | Spec design/FIGMA_SPEC.md §6.9; frame `M/09 Memory/Default`: Figma waived by the user on 10 Dec 2026. Code: none (short-term memory in backend only) |
| SCR-09-LOADING | §19.12 | Personal memory: loading | D/2 | In progress | Spec design/FIGMA_SPEC.md §6.9; frame `M/09 Memory/Loading`: Figma waived by the user on 10 Dec 2026. Code: none (short-term memory in backend only) |
| SCR-09-EMPTY | §19.12 | Personal memory: empty | D/2 | In progress | Spec design/FIGMA_SPEC.md §6.9; frame `M/09 Memory/Empty`: Figma waived by the user on 10 Dec 2026. Code: none (short-term memory in backend only) |
| SCR-09-ERROR | §19.12 | Personal memory: error | D/2 | In progress | Spec design/FIGMA_SPEC.md §6.9; frame `M/09 Memory/Error`: Figma waived by the user on 10 Dec 2026. Code: none (short-term memory in backend only) |
| SCR-09-OFFLINE | §19.12 | Personal memory: offline | D/2 | In progress | Spec design/FIGMA_SPEC.md §6.9; frame `M/09 Memory/Offline`: Figma waived by the user on 10 Dec 2026. Code: none (short-term memory in backend only) |
| SCR-09-DENIED | §19.12 | Personal memory: denied | D/2 | In progress | Spec design/FIGMA_SPEC.md §6.9; frame `M/09 Memory/Denied`: Figma waived by the user on 10 Dec 2026. Code: none (short-term memory in backend only) |
| SCR-10-DEFAULT | §19.13 | Calendar: default | D/2 | In progress | Spec design/FIGMA_SPEC.md §6.10; frame `M/10 Calendar/Agenda`: Figma waived by the user on 10 Dec 2026. Code: .ics export only: backend/app/compliance/ics.py |
| SCR-10-LOADING | §19.13 | Calendar: loading | D/2 | In progress | Spec design/FIGMA_SPEC.md §6.10; frame `M/10 Calendar/Loading`: Figma waived by the user on 10 Dec 2026. Code: .ics export only: backend/app/compliance/ics.py |
| SCR-10-EMPTY | §19.13 | Calendar: empty | D/2 | In progress | Spec design/FIGMA_SPEC.md §6.10; frame `M/10 Calendar/Empty`: Figma waived by the user on 10 Dec 2026. Code: .ics export only: backend/app/compliance/ics.py |
| SCR-10-ERROR | §19.13 | Calendar: error | D/2 | In progress | Spec design/FIGMA_SPEC.md §6.10; frame `M/10 Calendar/Error`: Figma waived by the user on 10 Dec 2026. Code: .ics export only: backend/app/compliance/ics.py |
| SCR-10-OFFLINE | §19.13 | Calendar: offline | D/2 | In progress | Spec design/FIGMA_SPEC.md §6.10; frame `M/10 Calendar/Offline`: Figma waived by the user on 10 Dec 2026. Code: .ics export only: backend/app/compliance/ics.py |
| SCR-10-DENIED | §19.13 | Calendar: denied | D/2 | In progress | Spec design/FIGMA_SPEC.md §6.10; frame `M/10 Calendar/Denied`: Figma waived by the user on 10 Dec 2026. Code: .ics export only: backend/app/compliance/ics.py |
| SCR-11-DEFAULT | §19.14 | Tasks: default | D/2 | In progress | Spec design/FIGMA_SPEC.md §6.11; frame `M/11 Tasks/Default`: Figma waived by the user on 10 Dec 2026; sample image design/screens/05-tasks.png. Code: none (reminders created by the agent) |
| SCR-11-LOADING | §19.14 | Tasks: loading | D/2 | In progress | Spec design/FIGMA_SPEC.md §6.11; frame `M/11 Tasks/Loading`: Figma waived by the user on 10 Dec 2026. Code: none (reminders created by the agent) |
| SCR-11-EMPTY | §19.14 | Tasks: empty | D/2 | In progress | Spec design/FIGMA_SPEC.md §6.11; frame `M/11 Tasks/Empty`: Figma waived by the user on 10 Dec 2026. Code: none (reminders created by the agent) |
| SCR-11-ERROR | §19.14 | Tasks: error | D/2 | In progress | Spec design/FIGMA_SPEC.md §6.11; frame `M/11 Tasks/Error`: Figma waived by the user on 10 Dec 2026. Code: none (reminders created by the agent) |
| SCR-11-OFFLINE | §19.14 | Tasks: offline | D/2 | In progress | Spec design/FIGMA_SPEC.md §6.11; frame `M/11 Tasks/Offline`: Figma waived by the user on 10 Dec 2026. Code: none (reminders created by the agent) |
| SCR-11-DENIED | §19.14 | Tasks: denied | D/2 | In progress | Spec design/FIGMA_SPEC.md §6.11; frame `M/11 Tasks/Denied`: Figma waived by the user on 10 Dec 2026. Code: none (reminders created by the agent) |
| SCR-12-DEFAULT | §19.15 | Finance dashboard: default | D/2 | In progress | Spec design/FIGMA_SPEC.md §6.12; frame `M/12 Finance/Default`: Figma waived by the user on 10 Dec 2026; sample image design/screens/06-finance.png. Code: none |
| SCR-12-LOADING | §19.15 | Finance dashboard: loading | D/2 | In progress | Spec design/FIGMA_SPEC.md §6.12; frame `M/12 Finance/Loading`: Figma waived by the user on 10 Dec 2026. Code: none |
| SCR-12-EMPTY | §19.15 | Finance dashboard: empty | D/2 | In progress | Spec design/FIGMA_SPEC.md §6.12; frame `M/12 Finance/Empty`: Figma waived by the user on 10 Dec 2026. Code: none |
| SCR-12-ERROR | §19.15 | Finance dashboard: error | D/2 | In progress | Spec design/FIGMA_SPEC.md §6.12; frame `M/12 Finance/Error`: Figma waived by the user on 10 Dec 2026. Code: none |
| SCR-12-OFFLINE | §19.15 | Finance dashboard: offline | D/2 | In progress | Spec design/FIGMA_SPEC.md §6.12; frame `M/12 Finance/Offline`: Figma waived by the user on 10 Dec 2026. Code: none |
| SCR-12-DENIED | §19.15 | Finance dashboard: denied | D/2 | In progress | Spec design/FIGMA_SPEC.md §6.12; frame `M/12 Finance/Denied`: Figma waived by the user on 10 Dec 2026. Code: none |
| SCR-13-DEFAULT | §19.16 | Health dashboard: default | D/4 | In progress | Spec design/FIGMA_SPEC.md §6.13; frame `M/13 Health/Default`: Figma waived by the user on 10 Dec 2026. Code: none (health-insurance expiry inside the wallet) |
| SCR-13-LOADING | §19.16 | Health dashboard: loading | D/4 | In progress | Spec design/FIGMA_SPEC.md §6.13; frame `M/13 Health/Loading`: Figma waived by the user on 10 Dec 2026. Code: none (health-insurance expiry inside the wallet) |
| SCR-13-EMPTY | §19.16 | Health dashboard: empty | D/4 | In progress | Spec design/FIGMA_SPEC.md §6.13; frame `M/13 Health/Empty`: Figma waived by the user on 10 Dec 2026. Code: none (health-insurance expiry inside the wallet) |
| SCR-13-ERROR | §19.16 | Health dashboard: error | D/4 | In progress | Spec design/FIGMA_SPEC.md §6.13; frame `M/13 Health/Error`: Figma waived by the user on 10 Dec 2026. Code: none (health-insurance expiry inside the wallet) |
| SCR-13-OFFLINE | §19.16 | Health dashboard: offline | D/4 | In progress | Spec design/FIGMA_SPEC.md §6.13; frame `M/13 Health/Offline`: Figma waived by the user on 10 Dec 2026. Code: none (health-insurance expiry inside the wallet) |
| SCR-13-DENIED | §19.16 | Health dashboard: denied | D/4 | In progress | Spec design/FIGMA_SPEC.md §6.13; frame `M/13 Health/Denied`: Figma waived by the user on 10 Dec 2026. Code: none (health-insurance expiry inside the wallet) |
| SCR-14-DEFAULT | §19.17 | Travel dashboard: default | D/4 | In progress | Spec design/FIGMA_SPEC.md §6.14; frame `M/14 Travel/List`: Figma waived by the user on 10 Dec 2026. Code: none (planner logic reusable) |
| SCR-14-LOADING | §19.17 | Travel dashboard: loading | D/4 | In progress | Spec design/FIGMA_SPEC.md §6.14; frame `M/14 Travel/Loading`: Figma waived by the user on 10 Dec 2026. Code: none (planner logic reusable) |
| SCR-14-EMPTY | §19.17 | Travel dashboard: empty | D/4 | In progress | Spec design/FIGMA_SPEC.md §6.14; frame `M/14 Travel/Empty`: Figma waived by the user on 10 Dec 2026. Code: none (planner logic reusable) |
| SCR-14-ERROR | §19.17 | Travel dashboard: error | D/4 | In progress | Spec design/FIGMA_SPEC.md §6.14; frame `M/14 Travel/Error`: Figma waived by the user on 10 Dec 2026. Code: none (planner logic reusable) |
| SCR-14-OFFLINE | §19.17 | Travel dashboard: offline | D/4 | In progress | Spec design/FIGMA_SPEC.md §6.14; frame `M/14 Travel/Offline`: Figma waived by the user on 10 Dec 2026. Code: none (planner logic reusable) |
| SCR-14-DENIED | §19.17 | Travel dashboard: denied | D/4 | In progress | Spec design/FIGMA_SPEC.md §6.14; frame `M/14 Travel/Denied`: Figma waived by the user on 10 Dec 2026. Code: none (planner logic reusable) |
| SCR-15-DEFAULT | §19.18 | Document manager: default | D/0/2 | In progress | Spec design/FIGMA_SPEC.md §6.15; frame `M/15 Documents/Default`; AR twin `AR/15 Documents/Default`: Figma waived by the user on 10 Dec 2026; sample image design/screens/03-documents.png. Code: app/src/home/Family.tsx, app/src/ui/scan.tsx |
| SCR-15-LOADING | §19.18 | Document manager: loading | D/0/2 | In progress | Spec design/FIGMA_SPEC.md §6.15; frame `M/15 Documents/Loading`; AR twin `AR/15 Documents/Loading`: Figma waived by the user on 10 Dec 2026. Code: app/src/home/Family.tsx, app/src/ui/scan.tsx |
| SCR-15-EMPTY | §19.18 | Document manager: empty | D/0/2 | In progress | Spec design/FIGMA_SPEC.md §6.15; frame `M/15 Documents/Empty`; AR twin `AR/15 Documents/Empty`: Figma waived by the user on 10 Dec 2026. Code: app/src/home/Family.tsx, app/src/ui/scan.tsx |
| SCR-15-ERROR | §19.18 | Document manager: error | D/0/2 | In progress | Spec design/FIGMA_SPEC.md §6.15; frame `M/15 Documents/Error`; AR twin `AR/15 Documents/Error`: Figma waived by the user on 10 Dec 2026. Code: app/src/home/Family.tsx, app/src/ui/scan.tsx |
| SCR-15-OFFLINE | §19.18 | Document manager: offline | D/0/2 | In progress | Spec design/FIGMA_SPEC.md §6.15; frame `M/15 Documents/Offline`; AR twin `AR/15 Documents/Offline`: Figma waived by the user on 10 Dec 2026. Code: app/src/home/Family.tsx, app/src/ui/scan.tsx |
| SCR-15-DENIED | §19.18 | Document manager: denied | D/0/2 | In progress | Spec design/FIGMA_SPEC.md §6.15; frame `M/15 Documents/Denied`: Figma waived by the user on 10 Dec 2026. Code: app/src/home/Family.tsx, app/src/ui/scan.tsx |
| SCR-16-DEFAULT | §19.19 | Notifications: default | D/2 | In progress | Spec design/FIGMA_SPEC.md §6.16; frame `M/16 Notifications/Default`; AR twin `AR/16 Notifications/Default`: Figma waived by the user on 10 Dec 2026; sample image design/screens/04-approval.png. Code: approval queue on Home: app/src/ui/actions.tsx |
| SCR-16-LOADING | §19.19 | Notifications: loading | D/2 | In progress | Spec design/FIGMA_SPEC.md §6.16; frame `M/16 Notifications/Loading`; AR twin `AR/16 Notifications/Loading`: Figma waived by the user on 10 Dec 2026. Code: approval queue on Home: app/src/ui/actions.tsx |
| SCR-16-EMPTY | §19.19 | Notifications: empty | D/2 | In progress | Spec design/FIGMA_SPEC.md §6.16; frame `M/16 Notifications/Empty`; AR twin `AR/16 Notifications/Empty`: Figma waived by the user on 10 Dec 2026. Code: approval queue on Home: app/src/ui/actions.tsx |
| SCR-16-ERROR | §19.19 | Notifications: error | D/2 | In progress | Spec design/FIGMA_SPEC.md §6.16; frame `M/16 Notifications/Error`; AR twin `AR/16 Notifications/Error`: Figma waived by the user on 10 Dec 2026. Code: approval queue on Home: app/src/ui/actions.tsx |
| SCR-16-OFFLINE | §19.19 | Notifications: offline | D/2 | In progress | Spec design/FIGMA_SPEC.md §6.16; frame `M/16 Notifications/Offline`; AR twin `AR/16 Notifications/Offline`: Figma waived by the user on 10 Dec 2026. Code: approval queue on Home: app/src/ui/actions.tsx |
| SCR-16-DENIED | §19.19 | Notifications: denied | D/2 | In progress | Spec design/FIGMA_SPEC.md §6.16; frame `M/16 Notifications/Denied`: Figma waived by the user on 10 Dec 2026. Code: approval queue on Home: app/src/ui/actions.tsx |
| SCR-17-DEFAULT | §19.20 | Settings: default | D/2 | In progress | Spec design/FIGMA_SPEC.md §6.17; frame `M/17 Settings/Default`; AR twin `AR/17 Settings/Default`: Figma waived by the user on 10 Dec 2026. Code: only 'Sign out' (app/src/app/index.tsx) |
| SCR-17-LOADING | §19.20 | Settings: loading | D/2 | In progress | Spec design/FIGMA_SPEC.md §6.17; frame `M/17 Settings/Loading`; AR twin `AR/17 Settings/Loading`: Figma waived by the user on 10 Dec 2026. Code: only 'Sign out' (app/src/app/index.tsx) |
| SCR-17-EMPTY | §19.20 | Settings: empty | D/2 | In progress | Spec design/FIGMA_SPEC.md §6.17; frame `M/17 Settings/Empty`; AR twin `AR/17 Settings/Empty`: Figma waived by the user on 10 Dec 2026. Code: only 'Sign out' (app/src/app/index.tsx) |
| SCR-17-ERROR | §19.20 | Settings: error | D/2 | In progress | Spec design/FIGMA_SPEC.md §6.17; frame `M/17 Settings/Error`; AR twin `AR/17 Settings/Error`: Figma waived by the user on 10 Dec 2026. Code: only 'Sign out' (app/src/app/index.tsx) |
| SCR-17-OFFLINE | §19.20 | Settings: offline | D/2 | In progress | Spec design/FIGMA_SPEC.md §6.17; frame `M/17 Settings/Offline`; AR twin `AR/17 Settings/Offline`: Figma waived by the user on 10 Dec 2026. Code: only 'Sign out' (app/src/app/index.tsx) |
| SCR-17-DENIED | §19.20 | Settings: denied | D/2 | In progress | Spec design/FIGMA_SPEC.md §6.17; frame `M/17 Settings/Denied`: Figma waived by the user on 10 Dec 2026. Code: only 'Sign out' (app/src/app/index.tsx) |
| SCR-18-DEFAULT | §19.21 | Subscription: default | D/3 | In progress | Spec design/FIGMA_SPEC.md §6.18; frame `M/18 Subscription/Default`: Figma waived by the user on 10 Dec 2026. Code: none (users.tier column exists, unenforced) |
| SCR-18-LOADING | §19.21 | Subscription: loading | D/3 | In progress | Spec design/FIGMA_SPEC.md §6.18; frame `M/18 Subscription/Loading`: Figma waived by the user on 10 Dec 2026. Code: none (users.tier column exists, unenforced) |
| SCR-18-EMPTY | §19.21 | Subscription: empty | D/3 | In progress | Spec design/FIGMA_SPEC.md §6.18; frame `M/18 Subscription/Empty`: Figma waived by the user on 10 Dec 2026. Code: none (users.tier column exists, unenforced) |
| SCR-18-ERROR | §19.21 | Subscription: error | D/3 | In progress | Spec design/FIGMA_SPEC.md §6.18; frame `M/18 Subscription/Error`: Figma waived by the user on 10 Dec 2026. Code: none (users.tier column exists, unenforced) |
| SCR-18-OFFLINE | §19.21 | Subscription: offline | D/3 | In progress | Spec design/FIGMA_SPEC.md §6.18; frame `M/18 Subscription/Offline`: Figma waived by the user on 10 Dec 2026. Code: none (users.tier column exists, unenforced) |
| SCR-18-DENIED | §19.21 | Subscription: denied | D/3 | In progress | Spec design/FIGMA_SPEC.md §6.18; frame `M/18 Subscription/Denied`: Figma waived by the user on 10 Dec 2026. Code: none (users.tier column exists, unenforced) |
| CMP-Card | §19.3 | Card | D/0 | Built | app/src/ui/basics.tsx. Spec design/FIGMA_SPEC.md §4 C01 (restyle to tokens); Figma waived by the user on 10 Dec 2026 |
| CMP-Button | §19.3 | Button | D/0 | Built | app/src/ui/basics.tsx. Spec design/FIGMA_SPEC.md §4 C02 (restyle to tokens); Figma waived by the user on 10 Dec 2026 |
| CMP-Badge | §19.3 | Badge | D/0 | Built | app/src/ui/basics.tsx. Spec design/FIGMA_SPEC.md §4 C03 (restyle to tokens); Figma waived by the user on 10 Dec 2026 |
| CMP-Chip | §19.3 | Chip | D/0 | Built | app/src/ui/basics.tsx. Spec design/FIGMA_SPEC.md §4 C04 (restyle to tokens); Figma waived by the user on 10 Dec 2026 |
| CMP-Metric | §19.3 | Metric | D/0 | Built | app/src/ui/basics.tsx. Spec design/FIGMA_SPEC.md §4 C05 (restyle to tokens); Figma waived by the user on 10 Dec 2026 |
| CMP-CommandBar | §19.3 | CommandBar | D/0 | Built | app/src/ui/command.tsx. Spec design/FIGMA_SPEC.md §4 C06 (restyle to tokens); Figma waived by the user on 10 Dec 2026 |
| CMP-TraceTimeline | §19.3 | TraceTimeline | D/0 | Built | app/src/ui/trace.tsx. Spec design/FIGMA_SPEC.md §4 C07 (restyle to tokens); Figma waived by the user on 10 Dec 2026 |
| CMP-WorkflowGraph | §19.3 | WorkflowGraph | D/0 | Built | app/src/ui/graph.tsx. Spec design/FIGMA_SPEC.md §4 C08 (restyle to tokens); Figma waived by the user on 10 Dec 2026 |
| CMP-ApprovalCard | §19.3 | ApprovalCard | D/0 | Built | app/src/ui/actions.tsx. Spec design/FIGMA_SPEC.md §4 C09 (restyle to tokens); Figma waived by the user on 10 Dec 2026 |
| CMP-ResultCard | §19.3 | ResultCard | D/0 | Built | app/src/ui/actions.tsx. Spec design/FIGMA_SPEC.md §4 C13 (restyle to tokens); Figma waived by the user on 10 Dec 2026 |
| CMP-ScanPanel | §19.3 | ScanPanel | D/0 | Built | app/src/ui/scan.tsx. Spec design/FIGMA_SPEC.md §4 C14 (restyle to tokens); Figma waived by the user on 10 Dec 2026 |
| CMP-SignInCard | §19.3 | SignInCard | D/0 | Built | app/src/ui/signin.tsx. Spec design/FIGMA_SPEC.md §4 C15 (restyle to tokens); Figma waived by the user on 10 Dec 2026 |
| CMP-FamilyWallet | §19.3 | FamilyWallet | D/0 | Built | app/src/home/Family.tsx. Spec design/FIGMA_SPEC.md §4 C16 (restyle to tokens); Figma waived by the user on 10 Dec 2026 |
| CMP-ConfirmCard | §19.3 | ConfirmCard | D/2 | In progress | Spec design/FIGMA_SPEC.md §4 C11; Figma waived by the user on 10 Dec 2026. Code: none ([MVP]) |
| CMP-ApprovalSheet | §19.3 | ApprovalSheet | D/2 | In progress | Spec design/FIGMA_SPEC.md §4 C10; Figma waived by the user on 10 Dec 2026. Code: none ([MVP]) |
| CMP-UndoToast | §19.3 | UndoToast | D/2 | In progress | Spec design/FIGMA_SPEC.md §4 C12; Figma waived by the user on 10 Dec 2026. Code: none ([MVP]) |
| CMP-SourceChip | §19.3 | SourceChip | D/2 | In progress | Spec design/FIGMA_SPEC.md §4 C17; Figma waived by the user on 10 Dec 2026. Code: none ([MVP]) |
| CMP-HandOffButton | §19.3 | HandOffButton | D/2 | In progress | Spec design/FIGMA_SPEC.md §4 C18; Figma waived by the user on 10 Dec 2026. Code: none ([MVP]) |
| CMP-SyntheticBanner | §19.3 | SyntheticBanner | D/2 | In progress | Spec design/FIGMA_SPEC.md §4 C19; Figma waived by the user on 10 Dec 2026. Code: none ([MVP]) |
| CMP-Skeleton | §19.3 | Skeleton | D/2 | In progress | Spec design/FIGMA_SPEC.md §4 C20; Figma waived by the user on 10 Dec 2026. Code: none ([MVP]) |
| CMP-EmptyState | §19.3 | EmptyState | D/2 | In progress | Spec design/FIGMA_SPEC.md §4 C21; Figma waived by the user on 10 Dec 2026. Code: none ([MVP]) |
| CMP-ErrorState | §19.3 | ErrorState | D/2 | In progress | Spec design/FIGMA_SPEC.md §4 C22; Figma waived by the user on 10 Dec 2026. Code: none ([MVP]) |
| CMP-OfflineBanner | §19.3 | OfflineBanner | D/2 | In progress | Spec design/FIGMA_SPEC.md §4 C23; Figma waived by the user on 10 Dec 2026. Code: none ([MVP]) |
| MOD-A | §5.3 | Command Center | 2 | Built | Built slice: text chat, briefing sentence, activity log, image input (app/src/app/index.tsx, backend/app/agent/). Rest [MVP]: P1 routing, voice, conversations |
| MOD-B | §5.4 | Memory and Intelligence | 2 | Built | Built slice: short-term memory, last 10 turns (test_short_term_memory_carries_previous_turns). Rest [MVP]: consented long-term memory, P2 |
| MOD-C | §5.5 | Daily Life Management | 2 | Built | Built slice: reminder_create L1, reminder_delete L3, .ics (test_full_reminder_delete_confirmation_flow, test_calendar_is_valid_icalendar). Rest [MVP]: tasks, calendar, P3 |
| MOD-D | §5.6 | Dubai Lifestyle Agent | 4 | Deferred | [Advanced] P7. Target Phase 4 |
| MOD-E | §5.7 | Personal Finance Assistant | 2 | Not started | [MVP] P5. Only the Guardian payment refusal exists (test_guard_blocks_payments_submissions_and_mass_deletes) |
| MOD-F | §5.8 | Health and Wellness Agent | 4 | Deferred | [Advanced] P9. Target Phase 4. Health-insurance expiry already tracked as a document type (module I) |
| MOD-G | §5.9 | Travel and Mobility Agent | 4 | Deferred | [Advanced] P8. Target Phase 4. Reuses the built planner |
| MOD-H | §5.10 | Shopping Agent | 5 | Deferred | [Future] P10. Target Phase 5. Shopping lists (screen 11) are [MVP] and tracked under TBL-personal.shopping_lists |
| MOD-I | §5.11 | Document Intelligence Agent | 0/2 | Built | Built slice: 8 document types, gates, Reader for 3 identity types (backend/app/compliance/; test_personal_document_types_accepted, test_reader_*). Rest [MVP]: Reader for all 8, vault, masking, encryption |
| MOD-J | §5.12 | Family and Productivity Agent | 0/2 | Built | Built slice: household, relationships, sponsor link, wallet (test_household_overview_and_sponsor_link, test_dependant_visa_waits_for_sponsor). Rest [MVP]: roles, invitations, P6 |
| MOD-K | §5.13 | Proactive Agent | 2/4 | Built | Built slice: Watcher briefing on open, approval gate (test_end_to_end_plan_propose_approve_execute). Rest: scheduled scan and push [MVP] Phase 2; P11 [Advanced] Phase 4 |
| PM-01 | §5.13.1 | Read the household's own data | 0/2 | Built | datetime_now, compliance_overview, renewal_plan L0 (test_agent_executes_level0_tool_then_returns_final_phrasing). Expense summary, memory search [MVP] Phase 2 |
| PM-02 | §5.13.1 | Read connected external data | 2 | Not started | [MVP] calendar free/busy; Places, Routes [Advanced] Phase 4 |
| PM-03 | §5.13.1 | Draft text that stays on screen | 4 | Deferred | [Advanced]. Target Phase 4 |
| PM-04 | §5.13.1 | Create one item only the user sees | 0/2 | Built | reminder_create L1 (backend/app/tools/). Tasks, notes, expenses, memory [MVP] Phase 2; 24-hour Undo not built |
| PM-05 | §5.13.1 | Edit, complete or snooze one own item | 2 | Not started | [MVP]. Target Phase 2 |
| PM-06 | §5.13.1 | Save document fields the user confirmed | 0 | Built | POST /compliance/documents, device-signed (test_document_extract_and_save) |
| PM-07 | §5.13.1 | Write that affects another member | 2 | Not started | [MVP] L2 ConfirmCard. Target Phase 2 |
| PM-08 | §5.13.1 | Bulk reversible write (more than 5 items) | 2 | Not started | [MVP]. Target Phase 2 |
| PM-09 | §5.13.1 | Write to a connected account | 2 | Not started | [MVP]. Target Phase 2 |
| PM-10 | §5.13.1 | Connect an integration, read-only scope | 2 | Not started | [MVP]. Target Phase 2 |
| PM-11 | §5.13.1 | Act on official-document data | 0/4 | Built | prepare_renewal_pack L3, TTL 600 s, hash-bound, run once (test_end_to_end_plan_propose_approve_execute, test_tampered_payload_is_rejected, test_expired_approval_is_refused, test_other_user_cannot_approve). Travel pack [Advanced] Phase 4 |
| PM-12 | §5.13.1 | Irreversible single deletion | 0/2 | Built | reminder_delete L3 TTL 60 s (test_full_reminder_delete_confirmation_flow). Document and memory deletion [MVP] Phase 2 |
| PM-13 | §5.13.1 | Grant another account access to household data | 2 | Not started | [MVP] L4 step-up, invitations. Target Phase 2 |
| PM-14 | §5.13.1 | Connect an integration with write scope | 2/5 | Not started | [MVP] calendar write Phase 2; others [Future] Phase 5 |
| PM-15 | §5.13.1 | Remove a member and their documents | 2 | Not started | [MVP]. Target Phase 2 |
| PM-16 | §5.13.1 | Export household data | 2 | Not started | [MVP]. Target Phase 2 |
| PM-17 | §5.13.1 | Create a standing rule | 4 | Deferred | [Advanced] standing rules. Target Phase 4 |
| PM-18 | §5.13.1 | Create a Personal-Business Link | 4 | Deferred | [Advanced] Personal-Business Link. Target Phase 4 |
| PM-19 | §5.13.1 | Delete the account | 1 | Not started | [MVP]. Deletion endpoint is a Phase 1 item (§24.4); UI in Phase 2 |
| PM-20 | §5.13.1 | Never automated (N1 to N7, N9, N10) | 0/1 | Built | N1, N2, N7 by Guardian rules (backend/app/compliance/guard.py; test_guard_blocks_payments_submissions_and_mass_deletes, test_guardian_refuses_payment_without_calling_the_model). N3 to N6 rules [MVP]. Arabic deletion rule missing (§19.24) |
| WF-1 | §16.3 | Organize my whole day | 2 | Built | Built slice: document briefing and household plan only. Calendar, tasks, day plan [MVP] Phase 2. Prototype: `Flow 1` in design/FIGMA_SPEC.md §7 (Figma waived by the user on 10 Dec 2026) |
| WF-2 | §16.4 | Find a local service in Dubai | 4 | Deferred | [Advanced] P7. Target Phase 4. Built: Guardian refusals for pay and submit. Prototype: `Flow 2` in design/FIGMA_SPEC.md §7 (Figma waived by the user on 10 Dec 2026) |
| WF-3 | §16.5 | Plan our family trip | 4 | Deferred | [Advanced] P8. Target Phase 4. Built: planner and approval gate. Prototype: `Flow 3` in design/FIGMA_SPEC.md §7 (Figma waived by the user on 10 Dec 2026) |
| WF-4 | §16.6 | Upload a document and track its expiry | 0/2 | Built | Photo, Reader, retake, confirm, signed save, re-plan, briefing (test_document_extract_and_save, test_reader_asks_for_retake_on_glare_and_bad_dates). Delete L3/L4, PDF and manual form [MVP] Phase 2. Prototype: `Flow 4` in design/FIGMA_SPEC.md §7 (Figma waived by the user on 10 Dec 2026) |
| WF-5 | §16.7 | Give me my monthly expense summary | 2 | Not started | [MVP] P5. Target Phase 2. Prototype: `Flow 5` in design/FIGMA_SPEC.md §7 (Figma waived by the user on 10 Dec 2026) |
| WF-6 | §16.8 | Voice multi-step task | 2/4 | Built | Built slice: web voice input and read-aloud, NOT verified on a device. Android STT, Arabic [MVP] Phase 2; realtime [Advanced] Phase 4. Prototype: `Flow 6` in design/FIGMA_SPEC.md §7 (Figma waived by the user on 10 Dec 2026) |
| WF-7 | §16.9 | Proactive upcoming reminder | 2/4 | Built | Built slice: briefing on open, pack reminders, .ics alarms. Scheduled scan and push [MVP] Phase 2; P11 [Advanced] Phase 4. Prototype: `Flow 7` in design/FIGMA_SPEC.md §7 (Figma waived by the user on 10 Dec 2026) |
| WF-8 | §16.10 | Arrange an appointment | 2/4 | Not started | Reminders part [MVP] Phase 2; P9 health part [Advanced] Phase 4. Built: planner for government gates. Prototype: `Flow 8` in design/FIGMA_SPEC.md §7 (Figma waived by the user on 10 Dec 2026) |
| AG-P0 | §20.3 | Family Renewals Agent | 0 | Built | backend/app/compliance/, backend/app/tools/, backend/app/agent/service.py; test_personal.py, test_personal_planner.py, test_compliance.py. No live family eval yet (PP-1) |
| AG-P1 | §20.4 | Command Center Agent | 2 | Not started | [MVP]. Target Phase 2 |
| AG-P2 | §20.5 | Memory Agent | 2 | Not started | [MVP]. Target Phase 2 |
| AG-P3 | §20.6 | Daily Life Agent | 2 | Not started | [MVP]. Target Phase 2 |
| AG-P4 | §20.7 | Document Intelligence Agent | 0/2 | Built | Reader [Built] for passport, residence visa, Emirates ID (backend/app/compliance/reader.py). Other 5 types and vault [MVP] Phase 2 |
| AG-P5 | §20.8 | Personal Finance Agent | 2 | Not started | [MVP]. Target Phase 2 |
| AG-P6 | §20.9 | Family Agent | 2 | Not started | [MVP]. Target Phase 2 |
| AG-P7 | §20.10 | Dubai Lifestyle Agent | 4 | Deferred | [Advanced]. Target Phase 4 |
| AG-P8 | §20.11 | Travel and Mobility Agent | 4 | Deferred | [Advanced]. Target Phase 4 |
| AG-P9 | §20.12 | Health and Wellness Agent | 4 | Deferred | [Advanced]. Target Phase 4 |
| AG-P10 | §20.13 | Shopping Agent | 5 | Deferred | [Future]: needs partners. Target Phase 5 |
| AG-P11 | §20.14 | Proactive Agent | 4 | Deferred | [Advanced]. Target Phase 4 |
| TBL-core.users | §12.3 | core.users | 0/1 | Built | Built users (backend/app/db/models/user.py); tenant_id and RLS in Phase 1 |
| TBL-core.user_profiles | §12.3 | core.user_profiles | 1 | Not started | [MVP]. Phase 1 foundation (tenancy, consents, outbox, approvals). Phase assigned by this plan (Assumption) |
| TBL-core.authentication_sessions | §12.3 | core.authentication_sessions | 0/1 | Built | Built as refresh_tokens (db/models/refresh_token.py); tenant_id and RLS in Phase 1 |
| TBL-core.oauth_accounts | §12.3 | core.oauth_accounts | 0/1 | Built | Built oauth_accounts (db/models/oauth_account.py); tenant_id and RLS in Phase 1 |
| TBL-core.passkeys | §12.3 | core.passkeys | 0/1 | Built | Built passkeys table only; ceremonies return 501 (db/models/passkey.py); tenant_id and RLS in Phase 1 |
| TBL-core.devices | §12.3 | core.devices | 0/1 | Built | Built devices (db/models/device.py); tenant_id and RLS in Phase 1 |
| TBL-core.memberships | §12.3 | core.memberships | 1 | Not started | [MVP]. Phase 1 foundation (tenancy, consents, outbox, approvals). Phase assigned by this plan (Assumption) |
| TBL-core.roles | §12.3 | core.roles | 1 | Not started | [MVP]. Phase 1 foundation (tenancy, consents, outbox, approvals). Phase assigned by this plan (Assumption) |
| TBL-core.permissions | §12.3 | core.permissions | 1 | Not started | [MVP]. Phase 1 foundation (tenancy, consents, outbox, approvals). Phase assigned by this plan (Assumption) |
| TBL-core.role_permissions | §12.3 | core.role_permissions | 1 | Not started | [MVP]. Phase 1 foundation (tenancy, consents, outbox, approvals). Phase assigned by this plan (Assumption) |
| TBL-core.consents | §12.3 | core.consents | 1 | Not started | [MVP]. Phase 1 foundation (tenancy, consents, outbox, approvals). Phase assigned by this plan (Assumption) |
| TBL-core.subscriptions | §12.3 | core.subscriptions | 3 | Not started | [MVP] billing. Phase assigned by this plan (Assumption) |
| TBL-core.payments | §12.3 | core.payments | 3 | Not started | [MVP] billing. Phase assigned by this plan (Assumption) |
| TBL-core.usage_records | §12.3 | core.usage_records | 3 | Not started | [MVP] billing. Phase assigned by this plan (Assumption) |
| TBL-core.notifications | §12.3 | core.notifications | 2 | Not started | [MVP]. Phase assigned by this plan (Assumption) |
| TBL-core.notification_preferences | §12.3 | core.notification_preferences | 1 | Not started | [MVP]. Phase 1 foundation (tenancy, consents, outbox, approvals). Phase assigned by this plan (Assumption) |
| TBL-core.audit_logs | §12.3 | core.audit_logs | 1 | Not started | [MVP]. Phase 1 foundation (tenancy, consents, outbox, approvals). Phase assigned by this plan (Assumption) |
| TBL-core.integrations | §12.3 | core.integrations | 2 | Not started | [MVP]. Phase assigned by this plan (Assumption) |
| TBL-core.api_connections | §12.3 | core.api_connections | 2 | Not started | [MVP]. Phase assigned by this plan (Assumption) |
| TBL-core.reminders | §12.3 | core.reminders | 0/1 | Built | Built reminders, user-scoped (db/models/reminder.py); tenant_id and RLS in Phase 1 |
| TBL-core.jobs | §12.3 | core.jobs | 1 | Not started | [MVP]. Phase 1 foundation (tenancy, consents, outbox, approvals). Phase assigned by this plan (Assumption) |
| TBL-core.schedules | §12.3 | core.schedules | 1 | Not started | [MVP]. Phase 1 foundation (tenancy, consents, outbox, approvals). Phase assigned by this plan (Assumption) |
| TBL-core.domain_events | §12.3 | core.domain_events | 1 | Not started | [MVP]. Phase 1 foundation (tenancy, consents, outbox, approvals). Phase assigned by this plan (Assumption) |
| TBL-core.idempotency_keys | §12.3 | core.idempotency_keys | 1 | Not started | [MVP]. Phase 1 foundation (tenancy, consents, outbox, approvals). Phase assigned by this plan (Assumption) |
| TBL-ai.ai_models | §12.4 | ai.ai_models | 1 | Not started | [MVP]. Phase 1 foundation (tenancy, consents, outbox, approvals). Phase assigned by this plan (Assumption) |
| TBL-ai.ai_model_configs | §12.4 | ai.ai_model_configs | 1 | Not started | [MVP]. Phase 1 foundation (tenancy, consents, outbox, approvals). Phase assigned by this plan (Assumption) |
| TBL-ai.ai_agents | §12.4 | ai.ai_agents | 2 | Not started | [MVP]. Phase assigned by this plan (Assumption) |
| TBL-ai.agent_tools | §12.4 | ai.agent_tools | 2 | Not started | [MVP]. Phase assigned by this plan (Assumption) |
| TBL-ai.agent_permissions | §12.4 | ai.agent_permissions | 2 | Not started | [MVP]. Phase assigned by this plan (Assumption) |
| TBL-ai.conversations | §12.4 | ai.conversations | 2 | Not started | [MVP]. Phase assigned by this plan (Assumption) |
| TBL-ai.messages | §12.4 | ai.messages | 0/1 | Built | Built as conversation_messages (db/models/compliance.py); tenant_id and RLS in Phase 1 |
| TBL-ai.agent_executions | §12.4 | ai.agent_executions | 1 | Not started | [MVP]. Phase 1 foundation (tenancy, consents, outbox, approvals). Phase assigned by this plan (Assumption) |
| TBL-ai.agent_execution_steps | §12.4 | ai.agent_execution_steps | 0/1 | Built | Built as agent_events (db/models/compliance.py); tenant_id and RLS in Phase 1 |
| TBL-ai.pending_actions | §12.4 | ai.pending_actions | 0/1 | Built | Built pending_actions, user-scoped (db/models/pending_action.py); tenant_id and RLS in Phase 1 |
| TBL-ai.approvals | §12.4 | ai.approvals | 1 | Not started | [MVP]. Phase 1 foundation (tenancy, consents, outbox, approvals). Phase assigned by this plan (Assumption) |
| TBL-ai.memory_records | §12.4 | ai.memory_records | 2 | Not started | [MVP]. Phase assigned by this plan (Assumption) |
| TBL-ai.memory_embeddings | §12.4 | ai.memory_embeddings | 2 | Not started | [MVP]. Phase assigned by this plan (Assumption) |
| TBL-ai.knowledge_sources | §12.4 | ai.knowledge_sources | 2 | Not started | [MVP]. Phase assigned by this plan (Assumption) |
| TBL-ai.document_chunks | §12.4 | ai.document_chunks | 2 | Not started | [MVP]. Phase assigned by this plan (Assumption) |
| TBL-ai.prompt_templates | §12.4 | ai.prompt_templates | 2 | Not started | [MVP]. Phase assigned by this plan (Assumption) |
| TBL-ai.evaluation_results | §12.4 | ai.evaluation_results | 2 | Not started | [MVP]. Phase assigned by this plan (Assumption) |
| TBL-personal.family_groups | §12.5 | personal.family_groups | 0/1 | Built | Built as companies (db/models/compliance.py) — see DIS-01; tenant_id and RLS in Phase 1 |
| TBL-personal.family_members | §12.5 | personal.family_members | 0/1 | Built | Built as employees (db/models/compliance.py) — see DIS-01; tenant_id and RLS in Phase 1 |
| TBL-personal.documents | §12.5 | personal.documents | 0/1 | Built | Built as employee_documents, plaintext number (db/models/compliance.py) — see DIS-01; tenant_id and RLS in Phase 1 |
| TBL-personal.personal_preferences | §12.5 | personal.personal_preferences | 2 | Not started | [MVP]. Phase assigned by this plan (Assumption) |
| TBL-personal.tasks | §12.5 | personal.tasks | 2 | Not started | [MVP]. Phase assigned by this plan (Assumption) |
| TBL-personal.calendar_events | §12.5 | personal.calendar_events | 2 | Not started | [MVP]. Phase assigned by this plan (Assumption) |
| TBL-personal.expenses | §12.5 | personal.expenses | 2 | Not started | [MVP]. Phase assigned by this plan (Assumption) |
| TBL-personal.budgets | §12.5 | personal.budgets | 2 | Not started | [MVP]. Phase assigned by this plan (Assumption) |
| TBL-personal.health_activities | §12.5 | personal.health_activities | 4 | Deferred | [Advanced]. Target Phase 4 |
| TBL-personal.travel_plans | §12.5 | personal.travel_plans | 4 | Deferred | [Advanced]. Target Phase 4 |
| TBL-personal.shopping_lists | §12.5 | personal.shopping_lists | 2 | Not started | [MVP]. Phase assigned by this plan (Assumption) |
| TBL-personal.shopping_list_items | §12.5 | personal.shopping_list_items | 2 | Not started | [MVP]. Phase assigned by this plan (Assumption) |
| API-B:GET /health | §14.10 | GET /health | 0 | Built | backend/app/main.py; verified by route grep 10 Dec 2026 |
| API-B:POST /auth/signup | §14.10 | POST /auth/signup | 0 | Built | backend/app/auth/router.py; verified by route grep 10 Dec 2026 |
| API-B:POST /auth/login | §14.10 | POST /auth/login | 0 | Built | backend/app/auth/router.py; verified by route grep 10 Dec 2026 |
| API-B:POST /auth/oauth/google | §14.10 | POST /auth/oauth/google | 0 | Built | backend/app/auth/router.py; verified by route grep 10 Dec 2026 |
| API-B:POST /auth/refresh | §14.10 | POST /auth/refresh | 0 | Built | backend/app/auth/router.py; verified by route grep 10 Dec 2026 |
| API-B:POST /auth/logout-all | §14.10 | POST /auth/logout-all | 0 | Built | backend/app/auth/router.py; verified by route grep 10 Dec 2026 |
| API-B:POST /auth/passkey/register/options | §14.10 | POST /auth/passkey/register/options | 0/1 | Built | backend/app/auth/passkey_router.py (returns 501); verified by route grep 10 Dec 2026. Returns 501; ceremonies are a Phase 1 item |
| API-B:POST /auth/passkey/register/verify | §14.10 | POST /auth/passkey/register/verify | 0/1 | Built | backend/app/auth/passkey_router.py (returns 501); verified by route grep 10 Dec 2026. Returns 501; ceremonies are a Phase 1 item |
| API-B:POST /auth/passkey/login/options | §14.10 | POST /auth/passkey/login/options | 0/1 | Built | backend/app/auth/passkey_router.py (returns 501); verified by route grep 10 Dec 2026. Returns 501; ceremonies are a Phase 1 item |
| API-B:POST /auth/passkey/login/verify | §14.10 | POST /auth/passkey/login/verify | 0/1 | Built | backend/app/auth/passkey_router.py (returns 501); verified by route grep 10 Dec 2026. Returns 501; ceremonies are a Phase 1 item |
| API-B:POST /devices | §14.10 | POST /devices | 0 | Built | backend/app/devices/router.py; verified by route grep 10 Dec 2026 |
| API-B:GET /devices | §14.10 | GET /devices | 0 | Built | backend/app/devices/router.py; verified by route grep 10 Dec 2026 |
| API-B:DELETE /devices/{device_id} | §14.10 | DELETE /devices/{device_id} | 0 | Built | backend/app/devices/router.py; verified by route grep 10 Dec 2026 |
| API-B:POST /devices/{device_id}/integrity | §14.10 | POST /devices/{device_id}/integrity | 0 | Built | backend/app/devices/router.py; verified by route grep 10 Dec 2026 |
| API-B:POST /agent/message | §14.10 | POST /agent/message | 0 | Built | backend/app/agent/router.py; verified by route grep 10 Dec 2026 |
| API-B:POST /actions/{action_id}/authorize | §14.10 | POST /actions/{action_id}/authorize | 0 | Built | backend/app/actions/router.py; verified by route grep 10 Dec 2026 |
| API-B:POST /actions/{action_id}/cancel | §14.10 | POST /actions/{action_id}/cancel | 0 | Built | backend/app/actions/router.py; verified by route grep 10 Dec 2026 |
| API-B:POST /compliance/demo/seed | §14.10 | POST /compliance/demo/seed | 0 | Built | backend/app/compliance/router.py; verified by route grep 10 Dec 2026 |
| API-B:GET /compliance/overview | §14.10 | GET /compliance/overview | 0 | Built | backend/app/compliance/router.py; verified by route grep 10 Dec 2026 |
| API-B:GET /compliance/briefing | §14.10 | GET /compliance/briefing | 0 | Built | backend/app/compliance/router.py; verified by route grep 10 Dec 2026 |
| API-B:GET /compliance/activity?limit&run_id | §14.10 | GET /compliance/activity?limit&run_id | 0 | Built | backend/app/compliance/router.py; verified by route grep 10 Dec 2026 |
| API-B:GET /compliance/actions?status | §14.10 | GET /compliance/actions?status | 0 | Built | backend/app/compliance/router.py; verified by route grep 10 Dec 2026 |
| API-B:GET /compliance/actions/{action_id}/calendar.ics | §14.10 | GET /compliance/actions/{action_id}/calendar.ics | 0 | Built | backend/app/actions/router.py; verified by route grep 10 Dec 2026 |
| API-B:POST /compliance/documents/extract | §14.10 | POST /compliance/documents/extract | 0 | Built | backend/app/compliance/router.py; verified by route grep 10 Dec 2026 |
| API-B:POST /compliance/documents | §14.10 | POST /compliance/documents | 0 | Built | backend/app/compliance/router.py; verified by route grep 10 Dec 2026 |
| API-B:POST /compliance/mcp-token | §14.10 | POST /compliance/mcp-token | 0 | Built | backend/app/compliance/router.py; verified by route grep 10 Dec 2026 |
| API-B:POST /mcp | §14.10 | POST /mcp | 0 | Built | backend/app/mcp/server.py; verified by route grep 10 Dec 2026 |
| API-B:GET /mcp | §14.10 | GET /mcp | 0 | Built | backend/app/mcp/server.py; verified by route grep 10 Dec 2026 |
| API-T:GET /healthz | §14.10 | GET /healthz | 1 | Not started | Phase 1 missing-endpoint list (§24.4) |
| API-T:GET /readyz | §14.10 | GET /readyz | 1 | Not started | Phase 1 missing-endpoint list (§24.4) |
| API-T:GET /me | §14.10 | GET /me | 2 | Not started | [MVP]. Household path naming to be fixed in Phase 0 (DIS-05) |
| API-T:PATCH /me/profile | §14.10 | PATCH /me/profile | 2 | Not started | [MVP]. Household path naming to be fixed in Phase 0 (DIS-05) |
| API-T:GET/PATCH /me/preferences | §14.10 | GET/PATCH /me/preferences | 2 | Not started | [MVP]. Household path naming to be fixed in Phase 0 (DIS-05) |
| API-T:GET/PATCH /me/notification-preferences | §14.10 | GET/PATCH /me/notification-preferences | 1 | Not started | Phase 1 missing-endpoint list (§24.4) |
| API-T:POST /me/export | §14.10 | POST /me/export | 2 | Not started | [MVP]. Household path naming to be fixed in Phase 0 (DIS-05) |
| API-T:POST /me/delete | §14.10 | POST /me/delete | 1 | Not started | Phase 1 missing-endpoint list (§24.4) |
| API-T:GET /me/consents | §14.10 | GET /me/consents | 1 | Not started | Phase 1 missing-endpoint list (§24.4) |
| API-T:POST /me/consents | §14.10 | POST /me/consents | 1 | Not started | Phase 1 missing-endpoint list (§24.4) |
| API-T:POST /me/consents/{id}/withdraw | §14.10 | POST /me/consents/{id}/withdraw | 1 | Not started | Phase 1 missing-endpoint list (§24.4) |
| API-T:POST /households | §14.10 | POST /households | 2 | Not started | [MVP]. Household path naming to be fixed in Phase 0 (DIS-05) |
| API-T:GET /households | §14.10 | GET /households | 2 | Not started | [MVP]. Household path naming to be fixed in Phase 0 (DIS-05) |
| API-T:GET/PATCH /households/{household_id} | §14.10 | GET/PATCH /households/{household_id} | 2 | Not started | [MVP]. Household path naming to be fixed in Phase 0 (DIS-05) |
| API-T:GET/POST /households/{hid}/members | §14.10 | GET/POST /households/{hid}/members | 2 | Not started | [MVP]. Household path naming to be fixed in Phase 0 (DIS-05) |
| API-T:PATCH /households/{hid}/members/{mid} | §14.10 | PATCH /households/{hid}/members/{mid} | 2 | Not started | [MVP]. Household path naming to be fixed in Phase 0 (DIS-05) |
| API-T:DELETE /households/{hid}/members/{mid} | §14.10 | DELETE /households/{hid}/members/{mid} | 2 | Not started | [MVP]. Household path naming to be fixed in Phase 0 (DIS-05) |
| API-T:POST /households/{hid}/invitations | §14.10 | POST /households/{hid}/invitations | 2 | Not started | [MVP]. Household path naming to be fixed in Phase 0 (DIS-05) |
| API-T:POST /invitations/{token}/accept | §14.10 | POST /invitations/{token}/accept | 2 | Not started | [MVP]. Household path naming to be fixed in Phase 0 (DIS-05) |
| API-T:GET /households/{hid}/documents?member_id&doc_type&expiring_before&cursor | §14.10 | GET /households/{hid}/documents?member_id&doc_type&expiring_before&cursor | 2 | Not started | [MVP]. Household path naming to be fixed in Phase 0 (DIS-05) |
| API-T:GET/PATCH /households/{hid}/documents/{id} | §14.10 | GET/PATCH /households/{hid}/documents/{id} | 2 | Not started | [MVP]. Household path naming to be fixed in Phase 0 (DIS-05) |
| API-T:DELETE /households/{hid}/documents/{id} | §14.10 | DELETE /households/{hid}/documents/{id} | 2 | Not started | [MVP]. Household path naming to be fixed in Phase 0 (DIS-05) |
| API-T:POST /households/{hid}/documents/extract | §14.10 | POST /households/{hid}/documents/extract | 2 | Not started | [MVP]. Household path naming to be fixed in Phase 0 (DIS-05) |
| API-T:POST /households/{hid}/documents/{id}/scan-upload-url | §14.10 | POST /households/{hid}/documents/{id}/scan-upload-url | 2 | Not started | [MVP]. Household path naming to be fixed in Phase 0 (DIS-05) |
| API-T:GET /households/{hid}/dashboard | §14.10 | GET /households/{hid}/dashboard | 2 | Not started | [MVP]. Household path naming to be fixed in Phase 0 (DIS-05) |
| API-T:GET /households/{hid}/overview | §14.10 | GET /households/{hid}/overview | 2 | Not started | [MVP]. Household path naming to be fixed in Phase 0 (DIS-05) |
| API-T:GET /households/{hid}/members/{mid}/plan | §14.10 | GET /households/{hid}/members/{mid}/plan | 2 | Not started | [MVP]. Household path naming to be fixed in Phase 0 (DIS-05) |
| API-T:POST /households/{hid}/briefings | §14.10 | POST /households/{hid}/briefings | 2 | Not started | [MVP]. Household path naming to be fixed in Phase 0 (DIS-05) |
| API-T:GET/POST /households/{hid}/reminders | §14.10 | GET/POST /households/{hid}/reminders | 1 | Not started | Phase 1 missing-endpoint list (§24.4) |
| API-T:PATCH /households/{hid}/reminders/{id} | §14.10 | PATCH /households/{hid}/reminders/{id} | 1 | Not started | Phase 1 missing-endpoint list (§24.4) |
| API-T:GET/POST /households/{hid}/tasks | §14.10 | GET/POST /households/{hid}/tasks | 2 | Not started | [MVP]. Household path naming to be fixed in Phase 0 (DIS-05) |
| API-T:PATCH/DELETE /households/{hid}/tasks/{id} | §14.10 | PATCH/DELETE /households/{hid}/tasks/{id} | 2 | Not started | [MVP]. Household path naming to be fixed in Phase 0 (DIS-05) |
| API-T:GET/POST /households/{hid}/calendar-events | §14.10 | GET/POST /households/{hid}/calendar-events | 2 | Not started | [MVP]. Household path naming to be fixed in Phase 0 (DIS-05) |
| API-T:PATCH/DELETE /households/{hid}/calendar-events/{id} | §14.10 | PATCH/DELETE /households/{hid}/calendar-events/{id} | 2 | Not started | [MVP]. Household path naming to be fixed in Phase 0 (DIS-05) |
| API-T:POST /households/{hid}/calendar-events/{id}/push | §14.10 | POST /households/{hid}/calendar-events/{id}/push | 2 | Not started | [MVP]. Household path naming to be fixed in Phase 0 (DIS-05) |
| API-T:POST /households/{hid}/receipts/extract | §14.10 | POST /households/{hid}/receipts/extract | 2 | Not started | [MVP]. Household path naming to be fixed in Phase 0 (DIS-05) |
| API-T:GET/POST /households/{hid}/expenses | §14.10 | GET/POST /households/{hid}/expenses | 2 | Not started | [MVP]. Household path naming to be fixed in Phase 0 (DIS-05) |
| API-T:GET /households/{hid}/expenses/summary?month | §14.10 | GET /households/{hid}/expenses/summary?month | 2 | Not started | [MVP]. Household path naming to be fixed in Phase 0 (DIS-05) |
| API-T:GET/PUT /households/{hid}/budgets/{month} | §14.10 | GET/PUT /households/{hid}/budgets/{month} | 2 | Not started | [MVP]. Household path naming to be fixed in Phase 0 (DIS-05) |
| API-T:GET/POST /households/{hid}/shopping-lists | §14.10 | GET/POST /households/{hid}/shopping-lists | 2 | Not started | [MVP]. Household path naming to be fixed in Phase 0 (DIS-05) |
| API-T:POST /households/{hid}/shopping-lists/{id}/items | §14.10 | POST /households/{hid}/shopping-lists/{id}/items | 2 | Not started | [MVP]. Household path naming to be fixed in Phase 0 (DIS-05) |
| API-T:GET /households/{hid}/memories | §14.10 | GET /households/{hid}/memories | 2 | Not started | [MVP]. Household path naming to be fixed in Phase 0 (DIS-05) |
| API-T:POST /households/{hid}/memories | §14.10 | POST /households/{hid}/memories | 2 | Not started | [MVP]. Household path naming to be fixed in Phase 0 (DIS-05) |
| API-T:PATCH/DELETE /households/{hid}/memories/{id} | §14.10 | PATCH/DELETE /households/{hid}/memories/{id} | 2 | Not started | [MVP]. Household path naming to be fixed in Phase 0 (DIS-05) |
| API-T:POST /households/{hid}/memories/forget-all | §14.10 | POST /households/{hid}/memories/forget-all | 2 | Not started | [MVP]. Household path naming to be fixed in Phase 0 (DIS-05) |
| API-T:GET /households/{hid}/conversations | §14.10 | GET /households/{hid}/conversations | 2 | Not started | [MVP]. Household path naming to be fixed in Phase 0 (DIS-05) |
| API-T:GET /households/{hid}/conversations/{id}/messages | §14.10 | GET /households/{hid}/conversations/{id}/messages | 2 | Not started | [MVP]. Household path naming to be fixed in Phase 0 (DIS-05) |
| API-T:DELETE /households/{hid}/conversations/{id} | §14.10 | DELETE /households/{hid}/conversations/{id} | 2 | Not started | [MVP]. Household path naming to be fixed in Phase 0 (DIS-05) |
| API-T:GET /households/{hid}/agents | §14.10 | GET /households/{hid}/agents | 2 | Not started | [MVP]. Household path naming to be fixed in Phase 0 (DIS-05) |
| API-T:PATCH /households/{hid}/agents/{agent_code} | §14.10 | PATCH /households/{hid}/agents/{agent_code} | 2 | Not started | [MVP]. Household path naming to be fixed in Phase 0 (DIS-05) |
| API-T:POST /households/{hid}/agent/messages | §14.10 | POST /households/{hid}/agent/messages | 2 | Not started | [MVP]. Household path naming to be fixed in Phase 0 (DIS-05) |
| API-T:POST /households/{hid}/agent/voice | §14.10 | POST /households/{hid}/agent/voice | 2 | Not started | [MVP]. Household path naming to be fixed in Phase 0 (DIS-05) |
| API-T:GET /agent/runs/{run_id}/events | §14.10 | GET /agent/runs/{run_id}/events | 2 | Not started | [MVP]. Household path naming to be fixed in Phase 0 (DIS-05) |
| API-T:GET /households/{hid}/actions?status&cursor | §14.10 | GET /households/{hid}/actions?status&cursor | 2 | Not started | [MVP]. Household path naming to be fixed in Phase 0 (DIS-05) |
| API-T:GET /households/{hid}/notifications?cursor | §14.10 | GET /households/{hid}/notifications?cursor | 2 | Not started | [MVP]. Household path naming to be fixed in Phase 0 (DIS-05) |
| API-T:POST /notifications/{id}/read | §14.10 | POST /notifications/{id}/read | 2 | Not started | [MVP]. Household path naming to be fixed in Phase 0 (DIS-05) |
| API-T:GET /notifications/stream | §14.10 | GET /notifications/stream | 2 | Not started | [MVP]. Household path naming to be fixed in Phase 0 (DIS-05) |
| API-T:GET /integrations | §14.10 | GET /integrations | 2 | Not started | [MVP]. Household path naming to be fixed in Phase 0 (DIS-05) |
| API-T:POST /households/{hid}/integrations/{code}/connect | §14.10 | POST /households/{hid}/integrations/{code}/connect | 2 | Not started | [MVP]. Household path naming to be fixed in Phase 0 (DIS-05) |
| API-T:DELETE /households/{hid}/integrations/{id} | §14.10 | DELETE /households/{hid}/integrations/{id} | 2 | Not started | [MVP]. Household path naming to be fixed in Phase 0 (DIS-05) |
| API-T:GET /households/{hid}/subscription | §14.10 | GET /households/{hid}/subscription | 3 | Not started | [MVP] billing |
| API-T:POST /households/{hid}/subscription/checkout | §14.10 | POST /households/{hid}/subscription/checkout | 3 | Not started | [MVP] billing |
| API-T:POST /households/{hid}/subscription/cancel | §14.10 | POST /households/{hid}/subscription/cancel | 3 | Not started | [MVP] billing |
| API-T:GET /households/{hid}/usage | §14.10 | GET /households/{hid}/usage | 3 | Not started | [MVP] billing |
| API-T:GET /households/{hid}/payments | §14.10 | GET /households/{hid}/payments | 3 | Not started | [MVP] billing |
| API-T:POST /webhooks/{provider} | §14.10 | POST /webhooks/{provider} | 3 | Not started | [MVP] billing |
| API-T:GET/POST /households/{hid}/health-activities | §14.10 | GET/POST /households/{hid}/health-activities | 4 | Deferred | [Advanced]. Target Phase 4 |
| API-T:GET/POST /households/{hid}/travel-plans | §14.10 | GET/POST /households/{hid}/travel-plans | 4 | Deferred | [Advanced]. Target Phase 4 |
| API-T:GET /households/{hid}/travel-plans/{id} | §14.10 | GET /households/{hid}/travel-plans/{id} | 4 | Deferred | [Advanced]. Target Phase 4 |
| API-T:GET /households/{hid}/travel-plans/{id}/document-check | §14.10 | GET /households/{hid}/travel-plans/{id}/document-check | 4 | Deferred | [Advanced]. Target Phase 4 |
| API-T:POST /households/{hid}/travel-plans/{id}/bookings | §14.10 | POST /households/{hid}/travel-plans/{id}/bookings | 4 | Deferred | [Advanced]. Target Phase 4 |
| API-T:GET/POST/DELETE /households/{hid}/rules | §14.10 | GET/POST/DELETE /households/{hid}/rules | 4 | Deferred | [Advanced]. Target Phase 4 |
| API-T:POST /links/business | §14.10 | POST /links/business | 4 | Deferred | [Advanced]. Target Phase 4 |
| API-T:DELETE /links/business/{id} | §14.10 | DELETE /links/business/{id} | 4 | Deferred | [Advanced]. Target Phase 4 |
| INT-Google Gemini API | §15.2 | Google Gemini API (T1) | 0/1 | Built | backend/app/providers/; fallback is a Preview model, to replace in Phase 1 |
| INT-Anthropic Claude API | §15.2 | Anthropic Claude API (T1) | 1/2 | Not started | [MVP] second-provider fallback via the Model Gateway |
| INT-Azure OpenAI, UAE North (Standard, Regional) | §15.2 | Azure OpenAI, UAE North (Standard, Regional) (T1) | 2 | Not started | [MVP]. Availability in UAE North Unverified (Appendix A): confirm on Microsoft products-by-region first |
| INT-Azure AI Speech | §15.2 | Azure AI Speech (T1) | 2 | Not started | [MVP]. Unverified: availability in UAE North; Gulf-dialect accuracy |
| INT-Google Sign-In | §15.2 | Google Sign-In (T1) | 0/2 | Built | API built (backend/app/auth/oauth_google.py; test_google_login_*). No button yet [MVP] |
| INT-Calendar file (.ics) | §15.2 | Calendar file (.ics) (T4) | 0 | Built | backend/app/compliance/ics.py; test_calendar_is_valid_icalendar |
| INT-Google Calendar API | §15.2 | Google Calendar API (T1) | 2 | Not started | [MVP]. Sensitive-scope verification can take up to 10 days |
| INT-Microsoft Graph (Outlook calendar) | §15.2 | Microsoft Graph (Outlook calendar) (T1) | 2 | Not started | [MVP]. Unverified: personal-account support |
| INT-Google Maps Platform | §15.2 | Google Maps Platform (T1) | 4 | Deferred | [Advanced] P7. Target Phase 4 |
| INT-Dubai Pulse open data | §15.2 | Dubai Pulse open data (T1 (open datasets); T3 (permission-gated, reviewed within 14 days)) | 4 | Deferred | [Advanced]. Target Phase 4 |
| INT-RTA journey planning | §15.2 | RTA journey planning (T2 (via Google Maps Routes, which carries RTA real-time bus data)) | 4 | Deferred | [Advanced]. Target Phase 4 |
| INT-UAE PASS | §15.2 | UAE PASS (T3 (trade licence, questionnaire, assessment); T1 after go-live) | 5 | Deferred | [Future], T3: needs trade licence and approval. Target Phase 5. Not claimed |
| INT-DubaiNow | §15.2 | DubaiNow (T4) | 2 | Not started | [MVP] T4 hand-off only (HandOffButton) |
| INT-ICP (Emirates ID, residency) | §15.2 | ICP (Emirates ID, residency) (T4 (renewals); T3 (Validation Gateway needs an ICP cooperation contract; not planned)) | 0/2 | Built | verify_at links (backend/app/compliance/rules.py). Guided hand-off [MVP] Phase 2. No integration claimed |
| INT-GDRFA Dubai | §15.2 | GDRFA Dubai (T4 (transactions); T1 (reference datasets via Dubai Pulse)) | 0/2 | Built | verify_at links (backend/app/compliance/rules.py). Hand-off [MVP] Phase 2. No integration claimed |
| INT-Mira (UAE Government AI agent) | §15.2 | Mira (UAE Government AI agent) (T4 (hand-off only)) | 2 | Not started | [MVP] T4 hand-off, from its March 2027 initial phase |
| INT-Salik | §15.2 | Salik (T4) | 4 | Deferred | [Advanced]. Target Phase 4 |
| INT-RTA parking (mParking) | §15.2 | RTA parking (mParking) (T4) | 4 | Deferred | [Advanced]. Target Phase 4 |
| INT-Nol | §15.2 | Nol (T4) | 4 | Deferred | [Advanced]. Target Phase 4 |
| INT-DEWA | §15.2 | DEWA (T4) | 2 | Not started | [MVP] P3 bill reminders from an uploaded bill; T4 pay hand-off |
| INT-Ejari (tenancy) | §15.2 | Ejari (tenancy) (T4 (tenant uploads the certificate); the DLD Ejari API is for property-management companies at AED 30,000 + VAT per year and is not applicable) | 0 | Built | tenancy_contract document type (backend/app/compliance/rules.py) |
| INT-Dubai Health Authority | §15.2 | Dubai Health Authority (T4; T5 for any clinical-record access (NABIDH is for licensed facilities)) | 4 | Deferred | [Advanced] P9 reminders only; T5 clinical access never. Target Phase 4 |
| INT-Insurers (health, motor, home) | §15.2 | Insurers (health, motor, home) (T4 (upload); T3 (referral to a licensed broker); T5 (quoting or comparing premiums, which needs CBUAE aggregator registration and a broker contract)) | 0/5 | Built | health_insurance and vehicle_insurance types (test_health_insurance_is_renewed_before_the_visa, test_car_insurance_gates_registration). Broker referral [Future] Phase 5 |
| INT-Bank account data (CBUAE Open Finance) | §15.2 | Bank account data (CBUAE Open Finance) (T2 via a CBUAE-licensed Open Finance Provider; T5 if SPIDY held its own licence) | 5 | Deferred | [Future] via a licensed provider (T2). Target Phase 5 |
| INT-Aani instant payments | §15.2 | Aani instant payments (T5 (initiation); T4 (reminder only)) | - | N/A | Never automated (N1): SPIDY does not initiate payments |
| INT-WhatsApp | §15.2 | WhatsApp (T4: SPIDY opens a `wa.me` share link with the text and the user sends it) | 0 | Built | wa.me share link, the user sends (app/src/app/index.tsx) |
| INT-WhatsApp Business Platform | §15.2 | WhatsApp Business Platform ((T1/T2 for Business only)) | - | N/A | Not planned for Personal (§15.2) |
| INT-Talabat, Careem, Noon | §15.2 | Talabat, Careem, Noon (T4 (the user forwards the confirmation email or a screenshot); their APIs are merchant or seller APIs (T3), not consumer APIs) | 5 | Deferred | [Future] P10. Target Phase 5 |
| INT-Platinumlist | §15.2 | Platinumlist (T2 (affiliate programme; no API or data feed mentioned)) | 4 | Deferred | [Advanced]. Target Phase 4 |
| INT-Weather (NCM) | §15.2 | Weather (NCM) (T4 (link to NCM); a commercial weather API is to be selected and verified separately) | 4 | Deferred | [Advanced]. Target Phase 4. No weather source chosen |
| INT-Push notification service | §15.2 | Push notification service (T1) | 2 | Not started | [MVP]. Provider not chosen (Unverified) |
| INT-Payment processor | §15.2 | Payment processor (T2) | 3 | Not started | [MVP] Phase 3. Processor not chosen: ask the user |
| INT-Google Play Integrity | §15.2 | Google Play Integrity (T1) | 1 | Not started | Stub only: dev verifier accepts any token (backend/app/security/integrity.py) |
| INT-Android Keystore | §15.2 | Android Keystore (Platform) | 1 | Not started | [MVP] Phase 1. Today: @noble/curves key in expo-secure-store, labelled not hardware-backed (app/src/lib/platform.ts) |
| GATE-1 | §25.5 | Every merge | 1 | Not started | Applies from Phase 1 |
| GATE-2 | §25.5 | Every release candidate | 1 | Not started | Applies from Phase 1 |
| GATE-3 | §25.5 | Before any real user data | 1 | Not started | Applies from Phase 1 |
| GATE-4 | §25.5 | Before a new model or provider serves users | 1 | Not started | Applies from Phase 1 |
| GATE-5 | §25.5 | Before the closed beta | 2 | Not started | Applies from Phase 2 |
| GATE-6 | §25.5 | Before charging money | 3 | Not started | Applies from Phase 3 |
| GATE-7 | §25.5 | Before a new agent ships | 4 | Deferred | Applies from Phase 4. Target Phase 4 |
| GATE-8 | §25.5 | Before public launch | 5 | Deferred | Applies from Phase 5. Target Phase 5 |
| PP-1 | §29.2 | Write the family scenarios (§25.4 A) and run the live family eval; commit the results file | 0 | Done | Family scenarios (§25.4 A, 12 × 3) in backend/scripts/live_agent_eval.py; live runs on 10 Dec 2026 committed in backend/eval_results/ (run 1: 29/36; run 2: 35/36 = 97.2%, bar met, Guardian refusals 6/6, injection 3/3). Human review of failures in backend/eval_results/README.md |
| PP-2 | §29.2 | Install the Android build on the founder's phone over USB and run the demo path, including "Approve with this device" | 0 | Not started | Phase 0 task |
| PP-3 | §29.2 | Check "Read my brief" on the phone (spoken brief) | 0 | Not started | Phase 0 task |
| PP-4 | §29.2 | Remove "employee" and "company" wording visible in the demo path (Guardian refusal text, MCP server name) | 0 | Done | Business wording removed from Guardian refusals, Reader prompt, MCP server name and instructions, .ics PRODID, 409 message, rule note and agent prompt; API keys renamed to household/members (ADR 0006). Guard test backend/tests/test_personal_wording.py fails on Business words in family-facing strings and responses |
| PP-5 | §29.2 | Record the 2-minute demo and the 6-minute pitch; keep the recording as the fallback for the live demo | 0 | Not started | Phase 0 task |
| PP-6 | §29.2 | Check every number on every slide against a results file | 0 | Not started | Phase 0 task |
| FRM-AR/02 Onboarding/Language | FIGMA_SPEC §6 | AR/02 Onboarding/Language | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-AR/05 Home/Default | FIGMA_SPEC §6 | AR/05 Home/Default | D | In progress | Sample screen image design/screens/07-home-arabic.png (stands in for the Figma frame; Figma waived by the user on 10 Dec 2026). Approved by the user on 10 Dec 2026. Still open: review of the Arabic copy by a native speaker |
| FRM-AR/05 Home/Empty | FIGMA_SPEC §6 | AR/05 Home/Empty | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-AR/05 Home/Error | FIGMA_SPEC §6 | AR/05 Home/Error | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-AR/05 Home/Loading | FIGMA_SPEC §6 | AR/05 Home/Loading | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-AR/05 Home/Offline | FIGMA_SPEC §6 | AR/05 Home/Offline | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-AR/06 Chat/Empty | FIGMA_SPEC §6 | AR/06 Chat/Empty | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-AR/06 Chat/Error-Model | FIGMA_SPEC §6 | AR/06 Chat/Error-Model | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-AR/06 Chat/Offline | FIGMA_SPEC §6 | AR/06 Chat/Offline | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-AR/06 Chat/Thread | FIGMA_SPEC §6 | AR/06 Chat/Thread | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-AR/06 Chat/Thread-Refusal | FIGMA_SPEC §6 | AR/06 Chat/Thread-Refusal | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-AR/12 Finance/Default | FIGMA_SPEC §6 | AR/12 Finance/Default | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-AR/15 Documents/Default | FIGMA_SPEC §6 | AR/15 Documents/Default | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-AR/15 Documents/DocumentDetail | FIGMA_SPEC §6 | AR/15 Documents/DocumentDetail | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-AR/15 Documents/Empty | FIGMA_SPEC §6 | AR/15 Documents/Empty | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-AR/15 Documents/Error | FIGMA_SPEC §6 | AR/15 Documents/Error | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-AR/15 Documents/Loading | FIGMA_SPEC §6 | AR/15 Documents/Loading | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-AR/15 Documents/Offline | FIGMA_SPEC §6 | AR/15 Documents/Offline | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-AR/15 Documents/Scan-Retake | FIGMA_SPEC §6 | AR/15 Documents/Scan-Retake | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-AR/15 Documents/Scan-Review | FIGMA_SPEC §6 | AR/15 Documents/Scan-Review | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-AR/16 Approval/Expired | FIGMA_SPEC §6 | AR/16 Approval/Expired | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-AR/16 Approval/Failed | FIGMA_SPEC §6 | AR/16 Approval/Failed | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-AR/16 Approval/L3-Review | FIGMA_SPEC §6 | AR/16 Approval/L3-Review | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-AR/16 Approval/L4-StepUp | FIGMA_SPEC §6 | AR/16 Approval/L4-StepUp | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-AR/16 Notifications/Default | FIGMA_SPEC §6 | AR/16 Notifications/Default | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-AR/17 Settings/Default | FIGMA_SPEC §6 | AR/17 Settings/Default | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-AR/17 Settings/Devices | FIGMA_SPEC §6 | AR/17 Settings/Devices | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-AR/17 Settings/Error | FIGMA_SPEC §6 | AR/17 Settings/Error | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-AR/17 Settings/Language-Restart | FIGMA_SPEC §6 | AR/17 Settings/Language-Restart | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-AR/17 Settings/Loading | FIGMA_SPEC §6 | AR/17 Settings/Loading | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-AR/17 Settings/Offline | FIGMA_SPEC §6 | AR/17 Settings/Offline | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-ARW/05 Home/Default | FIGMA_SPEC §6 | ARW/05 Home/Default | D | In progress | Sample screen image design/screens/14-home-web-arabic.png (added 10 Dec 2026 at the user's request for an Arabic web version; Figma waived). Awaiting user approval and a native speaker's review of the Arabic |
| FRM-M/01 Splash/Default | FIGMA_SPEC §6 | M/01 Splash/Default | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/01 Splash/Error | FIGMA_SPEC §6 | M/01 Splash/Error | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/01 Splash/Loading | FIGMA_SPEC §6 | M/01 Splash/Loading | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/01 Splash/Offline | FIGMA_SPEC §6 | M/01 Splash/Offline | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/02 Onboarding/Choice | FIGMA_SPEC §6 | M/02 Onboarding/Choice | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/02 Onboarding/Language | FIGMA_SPEC §6 | M/02 Onboarding/Language | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/02 Onboarding/Offline | FIGMA_SPEC §6 | M/02 Onboarding/Offline | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/02 Onboarding/Promise-1 | FIGMA_SPEC §6 | M/02 Onboarding/Promise-1 | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/02 Onboarding/Promise-2 | FIGMA_SPEC §6 | M/02 Onboarding/Promise-2 | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/02 Onboarding/Promise-3 | FIGMA_SPEC §6 | M/02 Onboarding/Promise-3 | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/03 Auth/Busy | FIGMA_SPEC §6 | M/03 Auth/Busy | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/03 Auth/CreateAccount | FIGMA_SPEC §6 | M/03 Auth/CreateAccount | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/03 Auth/DeviceFailed | FIGMA_SPEC §6 | M/03 Auth/DeviceFailed | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/03 Auth/Error | FIGMA_SPEC §6 | M/03 Auth/Error | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/03 Auth/Offline | FIGMA_SPEC §6 | M/03 Auth/Offline | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/03 Auth/RateLimited | FIGMA_SPEC §6 | M/03 Auth/RateLimited | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/03 Auth/SignIn | FIGMA_SPEC §6 | M/03 Auth/SignIn | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/04 Setup/Consents | FIGMA_SPEC §6 | M/04 Setup/Consents | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/04 Setup/Denied | FIGMA_SPEC §6 | M/04 Setup/Denied | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/04 Setup/Empty | FIGMA_SPEC §6 | M/04 Setup/Empty | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/04 Setup/Error | FIGMA_SPEC §6 | M/04 Setup/Error | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/04 Setup/Offline | FIGMA_SPEC §6 | M/04 Setup/Offline | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/04 Setup/Saving | FIGMA_SPEC §6 | M/04 Setup/Saving | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/04 Setup/Step1-You | FIGMA_SPEC §6 | M/04 Setup/Step1-You | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/04 Setup/Step2-AddMember | FIGMA_SPEC §6 | M/04 Setup/Step2-AddMember | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/04 Setup/Step2-Household | FIGMA_SPEC §6 | M/04 Setup/Step2-Household | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/04 Setup/Step3-Voice | FIGMA_SPEC §6 | M/04 Setup/Step3-Voice | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/04 Setup/Step4-Watch | FIGMA_SPEC §6 | M/04 Setup/Step4-Watch | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/04 Setup/Validation | FIGMA_SPEC §6 | M/04 Setup/Validation | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/05 Home/Default | FIGMA_SPEC §6 | M/05 Home/Default | D | Done | Sample screen image design/screens/01-home.png (stands in for the Figma frame; Figma waived by the user on 10 Dec 2026). Approved by the user on 10 Dec 2026 (design/README.md approval record) |
| FRM-M/05 Home/Default-Approval | FIGMA_SPEC §6 | M/05 Home/Default-Approval | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/05 Home/Default-Running | FIGMA_SPEC §6 | M/05 Home/Default-Running | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/05 Home/Denied | FIGMA_SPEC §6 | M/05 Home/Denied | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/05 Home/Empty | FIGMA_SPEC §6 | M/05 Home/Empty | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/05 Home/Error | FIGMA_SPEC §6 | M/05 Home/Error | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/05 Home/Loading | FIGMA_SPEC §6 | M/05 Home/Loading | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/05 Home/Offline | FIGMA_SPEC §6 | M/05 Home/Offline | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/05 Home/Reflow320 | FIGMA_SPEC §6 | M/05 Home/Reflow320 | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/05 Home/Text200 | FIGMA_SPEC §6 | M/05 Home/Text200 | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/06 Chat/Denied | FIGMA_SPEC §6 | M/06 Chat/Denied | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/06 Chat/Empty | FIGMA_SPEC §6 | M/06 Chat/Empty | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/06 Chat/Error-Cap | FIGMA_SPEC §6 | M/06 Chat/Error-Cap | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/06 Chat/Error-Model | FIGMA_SPEC §6 | M/06 Chat/Error-Model | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/06 Chat/List | FIGMA_SPEC §6 | M/06 Chat/List | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/06 Chat/Loading | FIGMA_SPEC §6 | M/06 Chat/Loading | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/06 Chat/Offline | FIGMA_SPEC §6 | M/06 Chat/Offline | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/06 Chat/Thread | FIGMA_SPEC §6 | M/06 Chat/Thread | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/06 Chat/Thread-Approval | FIGMA_SPEC §6 | M/06 Chat/Thread-Approval | D | Done | Sample screen image design/screens/02-chat.png (stands in for the Figma frame; Figma waived by the user on 10 Dec 2026). Approved by the user on 10 Dec 2026 (design/README.md approval record) |
| FRM-M/06 Chat/Thread-Confirm | FIGMA_SPEC §6 | M/06 Chat/Thread-Confirm | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/06 Chat/Thread-Refusal | FIGMA_SPEC §6 | M/06 Chat/Thread-Refusal | D | Done | Sample screen image design/screens/02-chat.png (stands in for the Figma frame; Figma waived by the user on 10 Dec 2026). Approved by the user on 10 Dec 2026 (design/README.md approval record) |
| FRM-M/06 Chat/Thread-Running | FIGMA_SPEC §6 | M/06 Chat/Thread-Running | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/07 Voice/Denied | FIGMA_SPEC §6 | M/07 Voice/Denied | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/07 Voice/Empty | FIGMA_SPEC §6 | M/07 Voice/Empty | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/07 Voice/Error-MicDenied | FIGMA_SPEC §6 | M/07 Voice/Error-MicDenied | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/07 Voice/Error-Unsupported | FIGMA_SPEC §6 | M/07 Voice/Error-Unsupported | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/07 Voice/FirstUseNotice | FIGMA_SPEC §6 | M/07 Voice/FirstUseNotice | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/07 Voice/Idle | FIGMA_SPEC §6 | M/07 Voice/Idle | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/07 Voice/Listening | FIGMA_SPEC §6 | M/07 Voice/Listening | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/07 Voice/Loading | FIGMA_SPEC §6 | M/07 Voice/Loading | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/07 Voice/Offline | FIGMA_SPEC §6 | M/07 Voice/Offline | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/07 Voice/Reply | FIGMA_SPEC §6 | M/07 Voice/Reply | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/07 Voice/Transcript | FIGMA_SPEC §6 | M/07 Voice/Transcript | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/08 Agents/Confirm | FIGMA_SPEC §6 | M/08 Agents/Confirm | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/08 Agents/Default | FIGMA_SPEC §6 | M/08 Agents/Default | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/08 Agents/Denied | FIGMA_SPEC §6 | M/08 Agents/Denied | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/08 Agents/Detail | FIGMA_SPEC §6 | M/08 Agents/Detail | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/08 Agents/Empty | FIGMA_SPEC §6 | M/08 Agents/Empty | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/08 Agents/Error | FIGMA_SPEC §6 | M/08 Agents/Error | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/08 Agents/Loading | FIGMA_SPEC §6 | M/08 Agents/Loading | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/08 Agents/Offline | FIGMA_SPEC §6 | M/08 Agents/Offline | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/09 Memory/Default | FIGMA_SPEC §6 | M/09 Memory/Default | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/09 Memory/Denied | FIGMA_SPEC §6 | M/09 Memory/Denied | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/09 Memory/Edit | FIGMA_SPEC §6 | M/09 Memory/Edit | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/09 Memory/Empty | FIGMA_SPEC §6 | M/09 Memory/Empty | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/09 Memory/Error | FIGMA_SPEC §6 | M/09 Memory/Error | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/09 Memory/Export-StepUp | FIGMA_SPEC §6 | M/09 Memory/Export-StepUp | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/09 Memory/ForgetAll-Pending | FIGMA_SPEC §6 | M/09 Memory/ForgetAll-Pending | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/09 Memory/Loading | FIGMA_SPEC §6 | M/09 Memory/Loading | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/09 Memory/Off | FIGMA_SPEC §6 | M/09 Memory/Off | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/09 Memory/Offline | FIGMA_SPEC §6 | M/09 Memory/Offline | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/10 Calendar/AddEvent | FIGMA_SPEC §6 | M/10 Calendar/AddEvent | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/10 Calendar/Agenda | FIGMA_SPEC §6 | M/10 Calendar/Agenda | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/10 Calendar/Confirm | FIGMA_SPEC §6 | M/10 Calendar/Confirm | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/10 Calendar/Denied | FIGMA_SPEC §6 | M/10 Calendar/Denied | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/10 Calendar/Empty | FIGMA_SPEC §6 | M/10 Calendar/Empty | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/10 Calendar/Error | FIGMA_SPEC §6 | M/10 Calendar/Error | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/10 Calendar/Loading | FIGMA_SPEC §6 | M/10 Calendar/Loading | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/10 Calendar/Offline | FIGMA_SPEC §6 | M/10 Calendar/Offline | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/10 Calendar/Reconnect | FIGMA_SPEC §6 | M/10 Calendar/Reconnect | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/10 Calendar/Week | FIGMA_SPEC §6 | M/10 Calendar/Week | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/11 Tasks/Assign-Confirm | FIGMA_SPEC §6 | M/11 Tasks/Assign-Confirm | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/11 Tasks/Bulk-Confirm | FIGMA_SPEC §6 | M/11 Tasks/Bulk-Confirm | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/11 Tasks/Default | FIGMA_SPEC §6 | M/11 Tasks/Default | D | Done | Sample screen image design/screens/05-tasks.png (stands in for the Figma frame; Figma waived by the user on 10 Dec 2026). Approved by the user on 10 Dec 2026 (design/README.md approval record) |
| FRM-M/11 Tasks/Denied | FIGMA_SPEC §6 | M/11 Tasks/Denied | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/11 Tasks/Empty | FIGMA_SPEC §6 | M/11 Tasks/Empty | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/11 Tasks/Error | FIGMA_SPEC §6 | M/11 Tasks/Error | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/11 Tasks/Household | FIGMA_SPEC §6 | M/11 Tasks/Household | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/11 Tasks/Loading | FIGMA_SPEC §6 | M/11 Tasks/Loading | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/11 Tasks/Offline | FIGMA_SPEC §6 | M/11 Tasks/Offline | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/11 Tasks/Shopping | FIGMA_SPEC §6 | M/11 Tasks/Shopping | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/11 Tasks/Undo | FIGMA_SPEC §6 | M/11 Tasks/Undo | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/12 Finance/AddExpense | FIGMA_SPEC §6 | M/12 Finance/AddExpense | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/12 Finance/Default | FIGMA_SPEC §6 | M/12 Finance/Default | D | Done | Sample screen image design/screens/06-finance.png (stands in for the Figma frame; Figma waived by the user on 10 Dec 2026). Approved by the user on 10 Dec 2026 (design/README.md approval record) |
| FRM-M/12 Finance/Denied | FIGMA_SPEC §6 | M/12 Finance/Denied | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/12 Finance/Empty | FIGMA_SPEC §6 | M/12 Finance/Empty | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/12 Finance/Error | FIGMA_SPEC §6 | M/12 Finance/Error | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/12 Finance/Loading | FIGMA_SPEC §6 | M/12 Finance/Loading | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/12 Finance/Offline | FIGMA_SPEC §6 | M/12 Finance/Offline | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/12 Finance/OverBudget | FIGMA_SPEC §6 | M/12 Finance/OverBudget | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/12 Finance/ReceiptRetake | FIGMA_SPEC §6 | M/12 Finance/ReceiptRetake | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/12 Finance/SharedBudget-Confirm | FIGMA_SPEC §6 | M/12 Finance/SharedBudget-Confirm | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/13 Health/AddReminder | FIGMA_SPEC §6 | M/13 Health/AddReminder | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/13 Health/Default | FIGMA_SPEC §6 | M/13 Health/Default | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/13 Health/Denied | FIGMA_SPEC §6 | M/13 Health/Denied | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/13 Health/Empty | FIGMA_SPEC §6 | M/13 Health/Empty | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/13 Health/Error | FIGMA_SPEC §6 | M/13 Health/Error | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/13 Health/Loading | FIGMA_SPEC §6 | M/13 Health/Loading | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/13 Health/Offline | FIGMA_SPEC §6 | M/13 Health/Offline | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/13 Health/Refusal | FIGMA_SPEC §6 | M/13 Health/Refusal | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/14 Travel/BookingRetake | FIGMA_SPEC §6 | M/14 Travel/BookingRetake | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/14 Travel/Denied | FIGMA_SPEC §6 | M/14 Travel/Denied | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/14 Travel/Detail | FIGMA_SPEC §6 | M/14 Travel/Detail | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/14 Travel/Empty | FIGMA_SPEC §6 | M/14 Travel/Empty | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/14 Travel/Error | FIGMA_SPEC §6 | M/14 Travel/Error | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/14 Travel/List | FIGMA_SPEC §6 | M/14 Travel/List | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/14 Travel/Loading | FIGMA_SPEC §6 | M/14 Travel/Loading | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/14 Travel/Offline | FIGMA_SPEC §6 | M/14 Travel/Offline | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/14 Travel/Readiness-Approval | FIGMA_SPEC §6 | M/14 Travel/Readiness-Approval | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/15 Documents/Default | FIGMA_SPEC §6 | M/15 Documents/Default | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/15 Documents/Delete-Approval | FIGMA_SPEC §6 | M/15 Documents/Delete-Approval | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/15 Documents/Denied | FIGMA_SPEC §6 | M/15 Documents/Denied | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/15 Documents/DocumentDetail | FIGMA_SPEC §6 | M/15 Documents/DocumentDetail | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/15 Documents/Empty | FIGMA_SPEC §6 | M/15 Documents/Empty | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/15 Documents/Error | FIGMA_SPEC §6 | M/15 Documents/Error | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/15 Documents/Loading | FIGMA_SPEC §6 | M/15 Documents/Loading | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/15 Documents/ManualEntry | FIGMA_SPEC §6 | M/15 Documents/ManualEntry | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/15 Documents/MemberDetail | FIGMA_SPEC §6 | M/15 Documents/MemberDetail | D | Done | Sample screen image design/screens/03-documents.png (stands in for the Figma frame; Figma waived by the user on 10 Dec 2026). Approved by the user on 10 Dec 2026 (design/README.md approval record) |
| FRM-M/15 Documents/Offline | FIGMA_SPEC §6 | M/15 Documents/Offline | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/15 Documents/RemoveMember-StepUp | FIGMA_SPEC §6 | M/15 Documents/RemoveMember-StepUp | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/15 Documents/Scan-Pick | FIGMA_SPEC §6 | M/15 Documents/Scan-Pick | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/15 Documents/Scan-Reading | FIGMA_SPEC §6 | M/15 Documents/Scan-Reading | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/15 Documents/Scan-Retake | FIGMA_SPEC §6 | M/15 Documents/Scan-Retake | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/15 Documents/Scan-Review | FIGMA_SPEC §6 | M/15 Documents/Scan-Review | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/15 Documents/Text200 | FIGMA_SPEC §6 | M/15 Documents/Text200 | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/16 Approval/Done | FIGMA_SPEC §6 | M/16 Approval/Done | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/16 Approval/Expired | FIGMA_SPEC §6 | M/16 Approval/Expired | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/16 Approval/Failed | FIGMA_SPEC §6 | M/16 Approval/Failed | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/16 Approval/L3-Busy | FIGMA_SPEC §6 | M/16 Approval/L3-Busy | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/16 Approval/L3-Review | FIGMA_SPEC §6 | M/16 Approval/L3-Review | D | Done | Sample screen image design/screens/04-approval.png (stands in for the Figma frame; Figma waived by the user on 10 Dec 2026). Approved by the user on 10 Dec 2026 (design/README.md approval record) |
| FRM-M/16 Approval/L4-StepUp | FIGMA_SPEC §6 | M/16 Approval/L4-StepUp | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/16 Approval/Reflow320 | FIGMA_SPEC §6 | M/16 Approval/Reflow320 | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/16 Approval/Text200 | FIGMA_SPEC §6 | M/16 Approval/Text200 | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/16 Confirm/L2 | FIGMA_SPEC §6 | M/16 Confirm/L2 | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/16 Notifications/Default | FIGMA_SPEC §6 | M/16 Notifications/Default | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/16 Notifications/Denied | FIGMA_SPEC §6 | M/16 Notifications/Denied | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/16 Notifications/Empty | FIGMA_SPEC §6 | M/16 Notifications/Empty | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/16 Notifications/Error | FIGMA_SPEC §6 | M/16 Notifications/Error | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/16 Notifications/Expired | FIGMA_SPEC §6 | M/16 Notifications/Expired | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/16 Notifications/Filtered | FIGMA_SPEC §6 | M/16 Notifications/Filtered | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/16 Notifications/Loading | FIGMA_SPEC §6 | M/16 Notifications/Loading | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/16 Notifications/Offline | FIGMA_SPEC §6 | M/16 Notifications/Offline | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/17 Settings/Default | FIGMA_SPEC §6 | M/17 Settings/Default | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/17 Settings/DeleteAccount-StepUp | FIGMA_SPEC §6 | M/17 Settings/DeleteAccount-StepUp | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/17 Settings/Denied | FIGMA_SPEC §6 | M/17 Settings/Denied | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/17 Settings/Devices | FIGMA_SPEC §6 | M/17 Settings/Devices | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/17 Settings/Empty | FIGMA_SPEC §6 | M/17 Settings/Empty | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/17 Settings/Error | FIGMA_SPEC §6 | M/17 Settings/Error | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/17 Settings/Integrations | FIGMA_SPEC §6 | M/17 Settings/Integrations | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/17 Settings/Invite-StepUp | FIGMA_SPEC §6 | M/17 Settings/Invite-StepUp | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/17 Settings/Language-Restart | FIGMA_SPEC §6 | M/17 Settings/Language-Restart | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/17 Settings/Loading | FIGMA_SPEC §6 | M/17 Settings/Loading | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/17 Settings/Offline | FIGMA_SPEC §6 | M/17 Settings/Offline | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/17 Settings/Privacy | FIGMA_SPEC §6 | M/17 Settings/Privacy | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/17 Settings/RowError | FIGMA_SPEC §6 | M/17 Settings/RowError | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/17 Settings/RowSaved | FIGMA_SPEC §6 | M/17 Settings/RowSaved | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/18 Subscription/ChangePlan-StepUp | FIGMA_SPEC §6 | M/18 Subscription/ChangePlan-StepUp | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/18 Subscription/CheckoutCancelled | FIGMA_SPEC §6 | M/18 Subscription/CheckoutCancelled | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/18 Subscription/Compare | FIGMA_SPEC §6 | M/18 Subscription/Compare | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/18 Subscription/Default | FIGMA_SPEC §6 | M/18 Subscription/Default | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/18 Subscription/Denied | FIGMA_SPEC §6 | M/18 Subscription/Denied | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/18 Subscription/Empty | FIGMA_SPEC §6 | M/18 Subscription/Empty | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/18 Subscription/Error | FIGMA_SPEC §6 | M/18 Subscription/Error | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/18 Subscription/Loading | FIGMA_SPEC §6 | M/18 Subscription/Loading | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/18 Subscription/Offline | FIGMA_SPEC §6 | M/18 Subscription/Offline | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/18 Subscription/PastDue | FIGMA_SPEC §6 | M/18 Subscription/PastDue | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-M/18 Subscription/QuotaReached | FIGMA_SPEC §6 | M/18 Subscription/QuotaReached | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-T/05 Home/Default | FIGMA_SPEC §6 | T/05 Home/Default | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-T/06 Chat/Default | FIGMA_SPEC §6 | T/06 Chat/Default | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-T/15 Documents/Default | FIGMA_SPEC §6 | T/15 Documents/Default | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-W/01 Splash/Default | FIGMA_SPEC §6 | W/01 Splash/Default | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-W/02 Onboarding/Default | FIGMA_SPEC §6 | W/02 Onboarding/Default | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-W/03 Auth/SignIn | FIGMA_SPEC §6 | W/03 Auth/SignIn | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-W/04 Setup/Default | FIGMA_SPEC §6 | W/04 Setup/Default | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-W/05 Home/Default | FIGMA_SPEC §6 | W/05 Home/Default | D | Done | Sample screen image design/screens/08-home-web.png (stands in for the Figma frame; Figma waived by the user on 10 Dec 2026). Approved by the user on 10 Dec 2026 (design/README.md approval record) |
| FRM-W/06 Chat/Default | FIGMA_SPEC §6 | W/06 Chat/Default | D | Done | Sample screen image design/screens/09-chat-web.png (stands in for the Figma frame; Figma waived by the user on 10 Dec 2026). Approved by the user on 10 Dec 2026 (design/README.md approval record) |
| FRM-W/07 Voice/Docked | FIGMA_SPEC §6 | W/07 Voice/Docked | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-W/08 Agents/Default | FIGMA_SPEC §6 | W/08 Agents/Default | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-W/09 Memory/Default | FIGMA_SPEC §6 | W/09 Memory/Default | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-W/10 Calendar/Month | FIGMA_SPEC §6 | W/10 Calendar/Month | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-W/11 Tasks/Default | FIGMA_SPEC §6 | W/11 Tasks/Default | D | Done | Sample screen image design/screens/12-tasks-web.png (stands in for the Figma frame; Figma waived by the user on 10 Dec 2026). Approved by the user on 10 Dec 2026 (design/README.md approval record) |
| FRM-W/12 Finance/Default | FIGMA_SPEC §6 | W/12 Finance/Default | D | Done | Sample screen image design/screens/13-finance-web.png (stands in for the Figma frame; Figma waived by the user on 10 Dec 2026). Approved by the user on 10 Dec 2026 (design/README.md approval record) |
| FRM-W/13 Health/Default | FIGMA_SPEC §6 | W/13 Health/Default | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-W/14 Travel/Default | FIGMA_SPEC §6 | W/14 Travel/Default | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-W/15 Documents/Default | FIGMA_SPEC §6 | W/15 Documents/Default | D | Done | Sample screen image design/screens/10-documents-web.png (stands in for the Figma frame; Figma waived by the user on 10 Dec 2026). Approved by the user on 10 Dec 2026 (design/README.md approval record) |
| FRM-W/16 Approval/L3-Review | FIGMA_SPEC §6 | W/16 Approval/L3-Review | D | Done | Sample screen image design/screens/11-approval-web.png (stands in for the Figma frame; Figma waived by the user on 10 Dec 2026). Approved by the user on 10 Dec 2026 (design/README.md approval record) |
| FRM-W/16 Notifications/Panel | FIGMA_SPEC §6 | W/16 Notifications/Panel | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-W/17 Settings/Default | FIGMA_SPEC §6 | W/17 Settings/Default | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |
| FRM-W/18 Subscription/Default | FIGMA_SPEC §6 | W/18 Subscription/Default | D | N/A | Figma waived by the user on 10 Dec 2026: no Figma frame is made. The state is built in code from design/FIGMA_SPEC.md §6 and tracked by its SCR row |

## Disagreements between the blueprint and the code

The code is the truth about what exists today. The blueprint is the truth about what to build. Each item below is resolved in the phase named.

| ID | Where | Blueprint says | Code does (verified 10 Dec 2026) | Resolution |
|---|---|---|---|---|
| DIS-01 | §12.5, §5.14 | Tables `personal.family_groups`, `personal.family_members`, `personal.documents` | `companies`, `employees`, `employee_documents` (`backend/app/db/models/compliance.py`) | Rename in the Phase 1 schema migration, together with tenant_id and RLS |
| DIS-02 | §19.8, §14.10 | Household and members in the overview | `GET /compliance/overview` returns keys `company` and `employees`, and each member as `employee` (`backend/app/compliance/router.py:53-60`; app reads `overview.employees`, `overview.company`) | Phase 0 task 2: rename keys, migrate the app and tests **Resolved 10 Dec 2026 (Phase 0):** overview returns `household` and `members`, each with `name`; briefing alerts `member`/`member_id`; seed `household_id`; app and tests migrated (ADR 0006). |
| DIS-03 | §29.2 #4, §19 | No Business wording in Personal | Guardian deletion refusal "employee records" and submission refusal "your PRO" (`compliance/guard.py:32-38`); Reader prompt "employee-records system" (`compliance/reader.py:15`); MCP `serverInfo.name` "spidy-compliance-desk" and instructions "tracks UAE employee documents" (`mcp/server.py:161-162`); `.ics` PRODID "Compliance Desk" (`compliance/ics.py:15`); 409 "Set up a company first" (`compliance/router.py:216`); passport rule note "the employee's own embassy" (`compliance/rules.py:64`); agent prompt `employee='me'` (`agent/service.py:42`); comments "Compliance Desk" (`actions/service.py:42`, `compliance/router.py:1`, `compliance/service.py:1`) | Phase 0 task 2, with a test that fails on these words in Personal-facing strings **Resolved 10 Dec 2026 (Phase 0):** all listed strings rewritten for a family; guarded by backend/tests/test_personal_wording.py. Table and class names stay until DIS-01 (Phase 1). |
| DIS-04 | §16.9, §5.14 | The brief's most urgent item is "Omar's health insurance in 12 days" | The built planner classes health insurance at 12 days as `due`, not `urgent`, so the briefing's most urgent item is "Adam Haddad's passport expired 3 days ago" (computed from the seed, 9 Dec 2026) | Design uses the code's sentence. Correct the blueprint wording in Phase 0, or change the threshold if the user prefers |
| DIS-05 | §14.1/§14.10 vs §19 | §14 writes `/api/v1/households/{household_id}/...`; §19 writes `/h/{hid}/...` and also uses `/me/...` routes | Neither exists yet (built routes are `/compliance/...`) | Phase 0 task 1: decision record `docs/decisions/` **Resolved 10 Dec 2026 (Phase 0):** docs/decisions/0006-endpoint-naming.md: `/api/v1/households/{household_id}/...` is the contract, `/h/` is shorthand only, `/me/...` for person-scoped resources; built routes keep their paths until Phase 1 aliases. |
| DIS-06 | §19.21 vs §21.3 | §19.21 example "312 of 500 AI actions" | Not built | §21.3 Premium quota is 600; design uses "312 of 600". Fix §19.21 wording |
| DIS-07 | §19.22 vs §14.10 | §19.22: Subscription highest level "n/a (payment at the processor)" | Not built | §14.10 says "L4 for plan change". Design uses L4. Confirm with the user in Phase 3 |
| DIS-08 | §19.18 vs §5.2 | §19.18: ScanPanel "type chips for all 8 types [Built]" | UI chips list 8 types (`app/src/app/index.tsx`), but the Reader recognises only passport, residence visa and Emirates ID (`compliance/reader.py:19`) | Reader for all 8 types is Phase 2 (P4) |
| DIS-09 | ARCHITECTURE.md §8 vs blueprint §25 | Live family eval required before the pitch | `backend/scripts/live_agent_eval.py` still has Business scenarios; no family eval run | Phase 0 task 4 (PP-1) **Resolved 10 Dec 2026 (Phase 0):** family scenarios written and run live; results in backend/eval_results/ (35/36 on run 2). |

