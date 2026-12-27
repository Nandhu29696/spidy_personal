# SPIDY Personal: technical decisions

- **Date:** 11 Dec 2026
- **What this is:** an index of the architecture decision records (ADRs) in `docs/decisions/`, and of the places where the code knowingly differs from the blueprint (the DIS rows of [TRACEABILITY.md](TRACEABILITY.md)). Each ADR holds the context, the options weighed, the decision and its consequences; this page only points to them.
- **Status counts:** 50 ADRs: 47 Accepted, 2 Proposed (0001 and 0005, waiting for the user), 1 Withdrawn (0013, CI on GitHub Actions).

## Architecture decision records

| ADR | Decision | Status | Tracker / slice |
|---|---|---|---|
| [0001](docs/decisions/0001-design-tokens-are-the-source-of-truth.md) | Design tokens are the source of truth for colour, type and spacing | Proposed (waits for Figma approval) | Phase D |
| [0002](docs/decisions/0002-traceability-is-checked-against-the-blueprint.md) | Traceability is checked mechanically against the blueprint (`docs/scripts/trace_check.py`) | Accepted | Phase D |
| [0003](docs/decisions/0003-sample-screens-replace-the-figma-file.md) | Sample screen images replace the Figma file | Accepted (user, 10 Dec 2026) | Phase D |
| [0004](docs/decisions/0004-spidy-night-brand-theme.md) | SPIDY Night brand theme | Accepted (user direction, 10 Dec 2026) | Phase D |
| [0005](docs/decisions/0005-development-stack-for-the-competition.md) | Development stack for the competition build (proposed: keep Expo and FastAPI) | Proposed (W55) | Phase 0 |
| [0006](docs/decisions/0006-endpoint-naming.md) | Endpoint naming: `/api/v1/households/{household_id}/...`, `/h/` as shorthand, `/me` | Accepted | Phase 0 |
| [0007](docs/decisions/0007-phase-2-before-phase-1.md) | Phase 2 before Phase 1, on synthetic data only | Accepted (user, 10 Dec 2026) | Phase 2 |
| [0008](docs/decisions/0008-reminders-are-tasks-with-an-alarm.md) | Reminders are tasks with an alarm | Accepted (user, 10 Dec 2026) | Phase 2 |
| [0009](docs/decisions/0009-phase-1-tenant-isolation-first.md) | Phase 1 starts with tenant isolation: row-level security on PostgreSQL, fail closed | Accepted | Slice 1 |
| [0010](docs/decisions/0010-dc2-envelope-encryption-on-render.md) | DC2 envelope encryption of document numbers and phones, key on Render | Accepted (user: stay on Render and Neon) | Slice 2 |
| [0011](docs/decisions/0011-problem-details-idempotency-and-household-aliases.md) | Problem Details errors, `Idempotency-Key`, household-scoped aliases | Accepted | Slice 3 |
| [0012](docs/decisions/0012-jobs-outbox-and-worker.md) | Jobs, schedules, a transactional outbox and the worker; daily expiry scan | Accepted | Slice 4 |
| [0013](docs/decisions/0013-ci-on-github-actions.md) | CI on GitHub Actions with dependency and secret scans | Withdrawn (user, 12 Dec 2026: Actions billing) | Slice 5 |
| [0014](docs/decisions/0014-rls-on-identity-tables.md) | Row-level security on the identity tables, with an auth flag | Accepted | Slice 6 |
| [0015](docs/decisions/0015-notification-feed-in-the-app.md) | The notification feed in the app (Screen 16), worded on the device | Accepted | Slice 7 |
| [0016](docs/decisions/0016-passkeys-and-l4-step-up.md) | Passkeys (WebAuthn) for sign-in and the L4 step-up, server side | Accepted | Slice 8 |
| [0017](docs/decisions/0017-passkeys-in-the-app-and-export-at-l4.md) | Passkeys in the web app; data export at L4 | Accepted | Slice 9 |
| [0018](docs/decisions/0018-live-notification-feed-over-sse.md) | The live notification feed over Server-Sent Events | Accepted | Slice 10 |
| [0019](docs/decisions/0019-family-tables-and-tenant-id.md) | Family tables and `tenant_id` (resolves DIS-01) | Accepted | Slice 11 |
| [0020](docs/decisions/0020-separate-sign-in-role.md) | A separate sign-in role, `spidy_personal_auth` | Accepted | Slice 12 |
| [0021](docs/decisions/0021-separate-worker-role.md) | A separate worker role, `spidy_personal_worker` | Accepted | Slice 13 |
| [0022](docs/decisions/0022-household-memberships.md) | Household roles and memberships | Accepted | Slice 14 |
| [0023](docs/decisions/0023-role-permissions.md) | Role permissions on the household routes | Accepted | Slice 15 |
| [0024](docs/decisions/0024-household-invitations.md) | Household invitations at L4 | Accepted | Slice 16 |
| [0025](docs/decisions/0025-personal-voice-cloning.md) | Personal voice cloning: provider, data and scope (D-V1 to D-V3) | Accepted (user, 10 Dec 2026); not built | W72 |
| [0026](docs/decisions/0026-data-key-backup-and-rotation.md) | `SPIDY_DATA_KEY` backup and rotation | Accepted | W29, slice 17 |
| [0027](docs/decisions/0027-notification-preferences-and-quiet-hours.md) | Notification preferences and quiet hours | Accepted | W30, slice 18 |
| [0028](docs/decisions/0028-app-idempotency-household-paths-and-rate-limit-headers.md) | The app sends `Idempotency-Key` and uses the household paths; RateLimit headers; per-device write limit | Accepted | W28, slice 19 |
| [0029](docs/decisions/0029-shared-state-in-redis.md) | Shared state in Redis: nonces, rate limits, the live-feed signal; `/readyz` | Accepted | W27, slice 20 |
| [0030](docs/decisions/0030-model-gateway-metering-and-monthly-allowance.md) | Model Gateway: metering every model call and a monthly AI allowance | Accepted | W26, slice 21 |
| [0031](docs/decisions/0031-core-ai-personal-schemas.md) | Tables in the `core`, `ai` and `personal` schemas, found through `search_path` | Accepted | W24, slice 22 |
| [0032](docs/decisions/0032-member-removal-and-account-deletion.md) | Removing a member and deleting an account, both at L4; 30-day purge | Accepted | W31, slice 23 |
| [0033](docs/decisions/0033-household-switcher-roles-and-acceptance-notice.md) | Opening a joined household, role changes at L4, telling the owner when an invitation is accepted | Accepted | W32, slice 24 |
| [0034](docs/decisions/0034-stored-conversations.md) | Stored conversations: chat threads, memory per thread, list, open and delete | Accepted | W33, slice 25 |
| [0035](docs/decisions/0035-skeletons-offline-banner-approval-sheet.md) | Skeletons, the offline banner and the full-screen ApprovalSheet | Accepted | W35, slice 26 |
| [0036](docs/decisions/0036-memory-recall-and-embeddings.md) | Memory recall by keyword and vector ranking; stored embeddings | Accepted, **partly done** (no pgvector, no real embeddings call) | W34, slice 27 |
| [0037](docs/decisions/0037-evals-guardian-arabic-grounding.md) | The Guardian in Arabic and its eval; a grounding check on replies; the reader eval on all 8 types | Accepted, **partly done** (no live runs, no native review) | W36, slice 28 |
| [0038](docs/decisions/0038-sign-out-ends-sessions-and-streams.md) | Signing out ends sessions and open notification streams: sign-out cut-offs, `POST /auth/logout`, Sign out everywhere in the app | Accepted | W63, slice 29 |
| [0039](docs/decisions/0039-spidy-sentences-in-arabic.md) | SPIDY's own sentences (fixed replies, chat approval summaries, trace steps) in the request's language | Accepted (draft Arabic) | W64, slice 30 |
| [0040](docs/decisions/0040-web-checks-in-the-repository.md) | The web checks live in `webcheck/` and run in CI | Accepted | W62, slice 31 |
| [0041](docs/decisions/0041-personal-voice-v1.md) | Personal voice V1: off by default, consent, draft voices, a MOCK provider, encrypted objects with per-user keys | Accepted | W72, slice 32 |
| [0042](docs/decisions/0042-personal-voice-v2.md) | Personal voice V2: takes of the script lines checked at once, the progress meter, deleting a voice with takes at L3 | Accepted | W72, slice 33 |
| [0043](docs/decisions/0043-terraform-for-render-neon-supabase.md) | Terraform for Render, Neon and Supabase: no generated secrets, destroy guards, tested offline with mocked providers, never applied | Accepted | W75, slice 34 |
| [0044](docs/decisions/0044-object-store-with-supabase-storage.md) | An object store with local and Supabase Storage backends; objects encrypted before upload; fails closed | Accepted | W76, slice 35 |
| [0045](docs/decisions/0045-supabase-postgres-no-sqlite.md) | Supabase PostgreSQL as the database, after backing up and clearing another app's tables; the app connects as `spidy_app` (no RLS bypass); Supabase's API roles hold no privilege; the app refuses SQLite | Accepted | The user's request of 11 Dec 2026 |
| [0046](docs/decisions/0046-retrieval-over-household-records-with-pgvector.md) | Retrieval over the reader's visible tasks, events and documents into the prompt; pgvector ranking where the database has it (Supabase), in code elsewhere; Gemini embeddings as an option | Accepted | W34, W77 |
| [0047](docs/decisions/0047-event-bus-kafka-and-split-services.md) | An event bus with a Kafka driver (off by default; the outbox stays the source of truth); a notifications service that acts on each event once; the API, worker and notifications as separate processes; local Kafka on D: | Accepted | W78, W79 |
| [0048](docs/decisions/0048-judge-demo-without-sign-in.md) | A judge demo that opens with no sign-in: `SPIDY_DEMO_MODE` (off by default), `POST /demo/start` makes a 24-hour account with no password; the app registers its own key and seeds the synthetic family; ended demos refused at once and erased by the daily purge (migration 0028); per-address and running caps; low AI caps on the demo service | Accepted | W81 |
| [0049](docs/decisions/0049-spidy-learns.md) | SPIDY learns: three fixed rules in code (repeating bills, late payments, renewal lead times) find patterns in a person's own records, only with the new `learning` consent (off by default); suggestions in `ai.insights` (migration 0029, private to the person under RLS); Accept saves the task through the approval levels (L1 with undo, L2 for the household), Not now is remembered and raises the bar; no model call | Accepted | W82 |
| [0050](docs/decisions/0050-caught-this-and-the-judge-tour.md) | "SPIDY caught this": the family's renewals that wait for each other, in numbered steps on Home, from the planner alone (each step now lists every blocker in `after`); "Prepare" goes through the L3 approval; a one-minute tour in the judge-demo build, once per device | Accepted | Mentor follow-up |
| [0069](docs/decisions/0069-demo-ai-limits-and-daily-cap.md) | Judge demo: higher AI limits per demo, reading aloud is not an action, and a daily cost cap for the whole server |

## Where the code differs from the blueprint

These are the DIS rows of TRACEABILITY.md (24 on 11 Dec 2026). "Open" means the difference stands and has a stated reason or a decision waiting.

| Id | Blueprint says | The code | State |
|---|---|---|---|
| DIS-01 | Tables `personal.family_groups`, `family_members`, `documents` | Renamed (ADR 0019) and moved into `personal` (ADR 0031) | Resolved; the engine and product migration branches wait for `spidy_engine` (W46) |
| DIS-02 | Household and members in the overview | Overview returns `household` and `members` | Resolved (Phase 0) |
| DIS-03 | No business wording in Personal | Strings rewritten; `test_personal_wording.py` guards them | Resolved (Phase 0) |
| DIS-04 | The briefing's most urgent item is health insurance in 12 days | The planner classes 12 days as `due`, so an expired passport comes first | Open: blueprint wording or threshold, the user's choice |
| DIS-05 | Two route styles in the blueprint | ADR 0006 picks `/api/v1/households/{household_id}/...` | Resolved (Phase 0) |
| DIS-06 | "312 of 500 AI actions" | The allowance is 600 by default (ADR 0030) | Open: blueprint §19.21 wording |
| DIS-07 | Subscription level "n/a" vs "L4 for plan change" | Not built | Open: confirm in Phase 3 |
| DIS-08 | Reader chips for all 8 types | The Reader takes all 8 types since Phase 2 (commit 9e3b034); specimens and eval cases for all 8 since ADR 0037 | Open until the live reader eval runs |
| DIS-09 | Live family eval before the pitch | Family scenarios run live; 35/36 on run 2 | Resolved (Phase 0) |
| DIS-10 | No route saves confirmed document fields | `POST /households/{hid}/documents` (ADR 0028) | Open: add the route to blueprint §14.10 |
| DIS-11 | `Idempotency-Key` in Redis and in the table | In the table only | Kept by design (ADR 0029) |
| DIS-12 | The gateway refuses calls without a tenant | An account with no household is metered to itself; cost goes to `core.usage_records` | Kept by design (ADR 0030) |
| DIS-13 | Soft delete, purge after 30 days, key destroyed | A removed member is deleted at once; a deleted account is purged after 30 days; no crypto-shredding | Kept by design (ADR 0032) |
| DIS-14 | Deleting a chat is L1 with a 24-hour undo | Deleted at once after a confirm | Kept by design (ADR 0034) |
| DIS-15 | pgvector with an HNSW index, and PostgreSQL full-text search | Since ADR 0046: pgvector ranks memories and household records where the database has it (Supabase), without an ANN index; JSON vectors ranked in code elsewhere; keywords ranked in code | Narrowed: no ANN index, no full-text search |
| DIS-16 | Arabic eval set by native speakers | A draft written by Claude, labelled as such | Open until native review (W53); cannot gate an Arabic release |
| DIS-17 | Automated grounding check on replies | It measures and records; it does not block | Open until a live run gives a false-positive rate |
| DIS-18 | Sign-out clears tokens on the device | `POST /auth/logout` also tells the server, which refuses that device's tokens (ADR 0038) | Open: add the route to blueprint §14.10 |
| DIS-19 | Voice API spec: audio as multipart; deleting a profile is L3 | Audio is base64 WAV in JSON, as document scans are; a voice that keeps no audio is deleted at once (ADR 0041, ADR 0042) | Kept by design: a voice with kept takes is the L3 proposal since V2 |
| DIS-20 | Voice API spec: a take is answered 202 and analysed by a `voice.analyse` job | Analysed while the request waits; 201 with the verdict (ADR 0042) | Open until a heavier analyser (speaker check, V4) needs a job |
| DIS-21 | Terraform `azurerm` on Azure UAE North, remote locked state | Terraform for Render, Neon and Supabase, local state, never applied (ADR 0043) | Open: by the user's Render and Neon decision; remote state before team use |
| DIS-22 | Azure Blob in UAE North behind Key Vault | Supabase Storage (no UAE region), objects encrypted before upload with keys wrapped by a Render secret (ADR 0044) | Open: acceptable only with synthetic data (W59) |
| DIS-23 | PostgreSQL in UAE North (§9) | The local development database on Supabase in Seoul (`ap-northeast-2`); Render still on Neon (ADR 0045) | Open: acceptable only with synthetic data (W59) |
| DIS-24 | The transactional outbox dispatched by the worker; Kafka or any message broker postponed until after the MVP (§8.1, §24.10) | An optional Kafka bus between the outbox and a notifications service, off by default; three local processes (ADR 0047) | Kept by design: the user's request of 11 Dec 2026; Render and CI stay on the outbox |

## Assumptions in the code

Values chosen without a source, marked as Assumptions where they are set:
- model prices in the Model Gateway are list prices, with the 1 Jan 2027 change (ADR 0030);
- the monthly AI allowance: 600 actions and US$ 5.00 per household (`render.yaml`);
- the recall threshold `MIN_COSINE = 0.3` and the recall budget of 20 memories and 4,000 characters (ADR 0036);
- the gate margins (180 days for a passport, 30 for other documents) are SPIDY's planning policy, not official rules (`compliance/rules.py`).
