# SPIDY Personal: release notes

## Engineering build of 11 Dec 2026

- **Branch:** `phase-1-foundation`, through slice 31.
- **Status: not released.** This build is not pushed, not deployed and not published to any app store. It runs on synthetic data only: the "before any real user data" gate is open, because hosting stays on Render and Neon by the user's decision of 10 Dec 2026.
- **Compared with:** the Phase 0 competition build on `phase-0-competition`, which is frozen until 3 Jan 2027.
- **Evidence:** [SPIDY_TEST_REPORT.md](SPIDY_TEST_REPORT.md). Design: [SPIDY_ARCHITECTURE.md](SPIDY_ARCHITECTURE.md). Decisions: [TECHNICAL_DECISIONS.md](TECHNICAL_DECISIONS.md).

## New for people using SPIDY

**Running the household**
- Tasks, shopping lists, a calendar, expenses and budgets, alongside the document vault. A reminder is now a task with an alarm, so it shows in Plan (ADR 0008).
- Actions for yourself are saved at once with a 24-hour undo. Anything for another family member needs one tap to confirm.
- Card numbers typed into chat are masked before they are logged, stored or sent to the model.

**Family and access**
- Invite an adult to the household, approved with your passkey (ADR 0024).
- Roles and permissions: owner, adult and viewer, each with its own limits (ADR 0022, 0023). The owner can change roles, with a passkey (ADR 0033).
- Open a household you have joined, and switch between households (ADR 0033). The owner is told when an invitation is accepted.
- Remove a member, or delete your account, both with a passkey. A deleted account is erased after 30 days (ADR 0032).
- Export your data, with a passkey (ADR 0017).

**Signing in and approving**
- Passkeys on the web for sign-in and for the most sensitive approvals (L4) (ADR 0016, 0017).
- A full-screen approval sheet that shows what will happen before you approve (ADR 0035).
- **Sign out** now tells the server, so that device's session ends at once; **Sign out everywhere** on More ends every session and live feed (ADR 0038).

**Chat and memory**
- Chats are kept: start a new one, see the list, open an old one or delete it (ADR 0034).
- With your consent, SPIDY remembers facts you tell it and recalls the ones that matter to the current message. Each memory shows when it was last used (ADR 0036).
- Each answer shows its steps, including which memories were used and whether the dates and amounts in the answer were found in SPIDY's records (ADR 0037).

**Arabic**
- The app is in English and Arabic, with right-to-left layout.
- Requests to pay, submit an application or delete everything are refused in Arabic as well as English, and the refusal comes in the language of the request (ADR 0037).
- SPIDY replies in the language you write in. Its own sentences follow too: the approval summary of what it proposes in chat, its fallback replies, and the steps shown under each answer (ADR 0039).
- The Arabic wording has not yet been reviewed by native speakers.

**Notifications**
- A notification feed that updates live (ADR 0015, 0018).
- Choose which notifications you want, and set quiet hours (ADR 0027). Phone push notifications are not built yet.

**Other**
- Loading skeletons and an offline banner (ADR 0035).
- An AI-use card on More shows this month's AI actions and cost against the household's allowance (ADR 0030).
- The document reader takes all 8 document types.

## New for operators

- **Tenant isolation:** row-level security on PostgreSQL, forced and fail-closed, on every table, including the identity tables (ADR 0009, 0014). Optional separate roles for sign-in and the worker (ADR 0020, 0021).
- **Encryption:** document numbers and member phones are envelope-encrypted, with tools to back up, check and rotate the master key (ADR 0010, 0026; runbook `docs/ops/DATA_KEY_RUNBOOK.md`).
- **API contract:** Problem Details errors, `Idempotency-Key` on writes, household-scoped paths and `RateLimit` headers (ADR 0011, 0028).
- **Background work:** jobs, schedules, a transactional outbox and a worker, with a daily expiry scan (ADR 0012).
- **Shared state:** nonces, rate limits and the live-feed signal can live in Redis; `/readyz` reports readiness (ADR 0029).
- **Model Gateway:** every model and embeddings call is metered, with cost logged and a monthly allowance per household (ADR 0030).
- **Database layout:** tables in the `core`, `ai` and `personal` schemas (ADR 0031). Migrations go up to `0025`.
- **Sessions:** sign-out cut-offs per account and per device; every request and every open notification stream checks them (ADR 0038, migration 0023).
- **Personal voice, V1 (off by default):** consent with a typed name and a recorded line, draft voices, a MOCK voice provider, a WAV quality check, and recordings kept encrypted with a per-user key (ADR 0041, migration 0024). It is turned on only for tests with synthetic audio until the data gate (ADR 0025).
- **Personal voice, V2 (off by default):** record takes of 20 script lines, each checked at once with the reasons when it is not kept; a progress meter towards training; deleting a voice that keeps takes is approved on your device (L3) (ADR 0042, migration 0025).
- **CI:** none on GitHub. The GitHub Actions workflow (ADR 0013) was removed on 12 Dec 2026 at the user's request, because of Actions billing; lint, tests, the PostgreSQL suite and the browser checks (`webcheck/`, ADR 0040) run locally before each commit.
- **Restore drill:** `python -m scripts.restore_drill` dumps and restores a synthetic database on a local PostgreSQL and checks the copy (`docs/ops/RESTORE_DRILL.md`).

## Upgrade notes

- At start, the container applies every migration the database does not have yet, up to `0025`. Which revision the live Neon database is at has not been checked. Read [SPIDY_DEPLOYMENT_GUIDE.md](SPIDY_DEPLOYMENT_GUIDE.md) section 4 first, and take a Neon branch before deploying.
- New settings to add in Render before deploying: `SPIDY_DATA_KEY` (and back it up), `SPIDY_WORKER_MODE=inline`, `SPIDY_WEBAUTHN_RP_ID`, `SPIDY_WEBAUTHN_ORIGINS`.
- Local development databases: run `alembic upgrade head` from `backend/`.

## Known limits

| Limit | Item |
|---|---|
| Memory recall uses keywords only unless Azure OpenAI embeddings are set up; vectors are stored as JSON and ranked in code, not in pgvector | W34, DIS-15 |
| The grounding check measures and records; it does not block an answer | DIS-17 |
| The Arabic eval set and Guardian cases are a draft by Claude, not native-reviewed | W53, DIS-16 |
| No live eval run since 10 Dec 2026 (reader on all 8 types, Arabic scenarios) | W36 |
| The Android app has not been checked on a phone; its device key is not hardware-backed; no native passkeys | W42, W48 |
| No push notifications, calendar sync, speech-to-text or voice cloning | W49 to W51, W72 |
| One instance only until Redis is provisioned | W74 |
| Expiry dates are stored unencrypted | W57 |
| Deleting a chat has no undo; a removed member is deleted at once | DIS-14, DIS-13 |
| No government, bank or insurer integration. SPIDY never pays, submits or sends anything on its own | |
