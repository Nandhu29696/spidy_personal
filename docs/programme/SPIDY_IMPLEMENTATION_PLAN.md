# SPIDY Personal: implementation plan

- **Date:** 10 Dec 2026.
- **Basis:** the audit in `SPIDY_PROJECT_AUDIT.md`.
- **Rules:** every slice follows the build prompt:
  - inspect before changing;
  - small commits on `phase-1-foundation`;
  - tests after every integration: `pytest -q`, the PostgreSQL suite where tables or RLS change, `npx tsc --noEmit`, and a web check for UI;
  - TRACEABILITY stays at Missing 0;
  - an ADR for each decision;
  - synthetic data only;
  - no push, deploy or paid resource without the user's word.

## Order of work

Priority 1 is the platform work that later features depend on. Priority 2 completes the household and app features. Voice starts after both, unless D-V3 says otherwise.

### Priority 1: platform

| Order | Item | Slice outline | Outside need |
|---|---|---|---|
| 1 | **W29** key rotation: **done, slice 17 (ADR 0026)** | A CLI `python -m app.ops.rotate_data_key` that re-wraps household DEKs and re-encrypts field values from an old key version to a new one, in batches; a dry-run mode; the backup procedure in the ops guide; tests that rotate and read back | None. Running it on Render is the user's step |
| 2 | **W30** notification preferences: **done, slice 18 (ADR 0027)** | `GET`/`PATCH /me/notification-preferences` (per kind on or off, quiet hours in UAE time); the feed and future push respect quiet hours; a More screen card | None |
| 3 | **W28** app hardening: **done, slice 19 (ADR 0028)** | The app sends `Idempotency-Key` on every write; moves remaining calls to the household paths; the server adds `RateLimit-*` headers from an in-process limiter | None |
| 4 | **W27** Redis: **done, slice 20 (ADR 0029), tested with fakeredis** | Redis-backed nonces, rate limits and SSE fan-out behind one config switch; tests use fakeredis; in-process stays the default. Idempotency stays in its table (DIS-11) | A Redis instance for production (Pending) |
| 5 | **W26** budget caps: **done, slice 21 (ADR 0030)** | Per-user and per-household monthly token and cost caps in the Model Gateway; a `model_usage` log; a 429 with Problem Details when the cap is reached | None. The fallback model is W45. **Done 11 Dec 2026 (slice 21, ADR 0030):** the log is `usage_records` (the §12.3 name); the allowance is per household, or per account with no household, not per member |
| 6 | **W24** schema move: **done, slice 22 (ADR 0031)** | Move tables into `core`, `ai` and `personal` schemas with `search_path`; one migration, tested up, down and up on SQLite and PostgreSQL | None. Last of Priority 1 because it touches every table. **Done 11 Dec 2026 (slice 22, ADR 0031):** migration 0018; the engine and product branches wait for `spidy_engine` |

W25 is marked Completed in the updated tracker (code done). Turning it on in Render is part of W44 and W58.

### Priority 2: household and app

| Order | Item | Outline |
|---|---|---|
| 7 | **W31**: **done, slice 23 (ADR 0032)** | Member removal at L4, and account deletion at L4: data export offered first, a 7-day grace period, then a purge job. **Done 11 Dec 2026 (slice 23, ADR 0032):** the grace period is 30 days, as in blueprint §10.9, §12.9 and §14.10; a removed member is deleted at once (DIS-13); the daily `account_purge` job erases a deleted account after 30 days |
| 8 | **W32** rest: **done, slice 24 (ADR 0033)** | Household switcher in the app; `roles.manage` (owner changes an adult to a viewer); the owner is told when an invitation is accepted (W70, W71). **Done 11 Dec 2026 (slice 24, ADR 0033):** `GET /households` carries the role's permissions and the screens follow them; role changes and ending access are L4 `household_access` proposals; the worker tells the owner through the outbox (migration 0020) |
| 9 | **W33**: **done, slice 25 (ADR 0034)** | `GET /me/conversations`, read and delete; the Chat screen history list. **Done 11 Dec 2026 (slice 25, ADR 0034):** a `conversations` table (migration 0021) with memory per chat; the §14.10 household routes and the same at `/me`; Your chats on Chat; deleting is immediate after an inline confirm (DIS-14) |
| 10 | **W35**: **done, slice 26 (ADR 0035)** | Skeletons, the offline banner, the full-screen ApprovalSheet. **Done 11 Dec 2026 (slice 26, ADR 0035):** skeletons after 300 ms on every tab; an offline banner with Chat and approvals waiting for a connection; L3/L4 approvals in Notifications open a full-screen sheet (a centred dialog when wide) with who it affects, a countdown and the L4 passkey step |
| 11 | **W34**: **partly done, slice 27 (ADR 0036)** | pgvector embeddings for consented memory. **Done 11 Dec 2026 (slice 27, ADR 0036):** recall by keywords (English and Arabic) and vectors merged by reciprocal rank; `memory_embeddings` (migration 0022); the provider off by default, an Azure client tested only against a stand-in, a MOCK for checks. **Not done:** pgvector (DIS-15), a real embeddings call. Original plan: Needs pgvector locally (an extension build on D:) and on Neon (to be checked); a fallback to keyword search when it is absent |
| 12 | **W36**: **partly done, slice 28 (ADR 0037)** | **Done 11 Dec 2026 (slice 28, ADR 0037):** the Guardian in Arabic with an offline eval (34/54 before, 57/57 after) gated in CI; a grounding check on replies; 10 draft Arabic agent scenarios; reader cases and specimens for all 8 types. **Not done:** the live runs (the user's word) and native review of the Arabic sets (DIS-16). Original plan: The reader eval for all 8 document types, an Arabic eval and a grounding check. Live runs need the Gemini key the user holds; they run only with the user's word |

### Priority 3: quality and process

| Order | Item | Outline |
|---|---|---|
| 13 | **W63** | Close open SSE streams on sign-out and device revocation |
| 14 | **W62** | Move the headless-Chrome web checks into `app/e2e/` and run them in CI |
| 15 | **W65** | README audit |
| 16 | **W64** | Agent replies in Arabic when the UI is Arabic |
| 17 | **W61** | Android live feed: native SSE. Needs the phone (W42) to verify |
| 18 | **W37, W38** | Pitch numbers checked against results files; DIS-04. These touch the competition branch: only after the 15 Dec submission or with the user's word |

### Voice (after the decisions)

As in `docs/voice/VOICE_AI_IMPLEMENTATION_ROADMAP.md`:
- **V1 and V2:** these need no decision and use synthetic audio.
- **V3 onwards:** these wait on D-V1 (provider) and a provider account.
- **Real voices:** any real voice waits on D-V2 and the data gate.

## What is not planned

The following stay as they are:
- **Pending items:** W42 to W60 stay Pending until their outside need is met. Each has its own entry in `SPIDY_BLOCKERS_AND_PENDING_ITEMS.md`.
- **Future items:** P10 and the T3 and T5 integrations stay [Future], as the build prompt says.
- **Roadmap phases:** W39 to W41 (Phases 3 to 5) are roadmap targets for 2027–28. They are not part of this run.
