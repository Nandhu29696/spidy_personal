# Gap report: Phase 1 (Foundation), interim

- **Date:** 11 Dec 2026
- **Branch:** `phase-1-foundation`, branched from `phase-2-personal-mvp` (Phase 2 ran first, ADR 0007). Nothing has been pushed.
- **Scope decisions:** ADR 0009 (Phase 1 in slices), ADR 0010 (encryption, key on Render), ADR 0011 (API contract), ADR 0012 (jobs, outbox, worker), ADR 0013 (CI), ADR 0014 (identity-table RLS) ADR 0015 (the notification feed in the app) ADR 0016 (passkeys and L4 step-up), ADR 0017 (passkeys in the app, export at L4), ADR 0018 (the live notification feed over SSE) ADR 0019 (family tables and `tenant_id`), ADR 0020 (the separate sign-in role), ADR 0021 (the separate worker role), ADR 0022 (household roles and memberships), ADR 0023 (role permissions), ADR 0024 (household invitations), ADR 0026 (`SPIDY_DATA_KEY` backup and rotation), ADR 0027 (notification preferences and quiet hours) ADR 0028 (the app's `Idempotency-Key`, household paths and RateLimit headers) ADR 0029 (shared state in Redis) ADR 0030 (Model Gateway metering and the monthly AI allowance), ADR 0031 (the `core`, `ai` and `personal` schemas), ADR 0032 (member removal and account deletion), ADR 0033 (the household switcher, role changes and the acceptance notice), ADR 0034 (stored conversations), ADR 0035 (skeletons, the offline banner and the approval sheet), ADR 0036 (memory recall and embeddings) ADR 0037 (the Guardian in Arabic, the grounding check and the eval sets), ADR 0038 (sign-out ends sessions and streams), ADR 0039 (SPIDY's sentences in Arabic), ADR 0040 (web checks in the repository), ADR 0041 (personal voice V1), ADR 0042 (personal voice V2) ADR 0043 (Terraform for Render, Neon and Supabase) and ADR 0044 (an object store with a Supabase Storage driver) ADR 0045 (Supabase PostgreSQL as the database, no SQLite), ADR 0046 (retrieval over household records, pgvector and Gemini embeddings) ADR 0047 (an event bus with a Kafka driver, and the API, worker and notifications as separate services) and ADR 0048 (a judge demo that opens with no sign-in). On 10 Dec 2026 the user decided to **stay on Render and Neon**.
- **Slices done:** 1, tenant isolation on PostgreSQL; 2, DC2 envelope encryption; 3, Problem Details errors, `Idempotency-Key` and household-scoped aliases; 4, jobs, schedules, outbox, worker and the daily expiry scan; 5, CI on GitHub Actions with dependency and secret scans; 6, RLS on the identity tables; 7, the notification feed in the app (Screen 16); 8, passkeys and L4 step-up, server side; 9, passkeys in the web app and data export at L4; 10, the live notification feed over SSE; 11, the family tables and `tenant_id` (DIS-01); 12, the separate sign-in role `spidy_personal_auth`; 13, the separate worker role `spidy_personal_worker`; 14, household roles and memberships; 15, role permissions on the household routes; 16, household invitations at L4; 17, `SPIDY_DATA_KEY` backup and rotation (tracker W29); 18, notification preferences and quiet hours (W30); 19, the app sends `Idempotency-Key` and uses the household paths, with RateLimit headers and the per-device write limit (W28); 20, shared state in Redis: nonces, rate limits and the live-feed signal (W27); 21, Model Gateway metering, cost logging and a monthly AI allowance (W26); 22, the tables moved into the `core`, `ai` and `personal` schemas (W24); 23, removing a member and deleting an account, both at L4 (W31); 24, opening a joined household, role changes at L4 and the owner told when an invitation is accepted (W32: W70, roles.manage, W71); 25, stored conversations: chat threads, memory per chat, list, open and delete (W33); 26, skeletons, the offline banner and the approval sheet (W35); 27, memory recall by keywords and vectors, with stored embeddings (W34, partly: no pgvector, no real embeddings call); 28, the Guardian in Arabic with its eval, a grounding check on replies, Arabic agent scenarios and the reader eval on all 8 types (W36, partly: no live runs, no native review); 29, sign-out that ends sessions and open streams, and Sign out everywhere (W63); 30, SPIDY's own sentences in Arabic (W64); 31, web checks in the repository, the README audit, the pitch numbers sheet and a restore drill (W62, W65, W37 partly, W39 partly); 32, personal voice V1: consent, draft voices, a MOCK provider and an encrypted store, off by default (W72, partly); 33, personal voice V2: takes of the script lines with their quality reports, the progress meter, deleting a voice with takes at L3 (W72, partly); 34, Terraform for Render, Neon and Supabase, tested offline (W75); 35, an object store with a Supabase Storage driver, objects encrypted before upload (W76); 36, Supabase PostgreSQL as the database, and the app no longer runs on SQLite (W80); 37, retrieval over household records into the prompt, with pgvector where the database has it and Gemini embeddings as an option (W34, W77); 38, an event bus with a Kafka driver, off by default, and the API, worker and notifications as separate services (W78, W79).
- **Verdict:** Phase 1 is **not finished**. The phase gate ("Before any real user data", §25.5) needs:

| Gate item | State |
|---|---|
| Isolation suite on PostgreSQL with RLS forced | **Passes** on a local PostgreSQL 17, as a NOBYPASSRLS app role (12 tests), now including the identity tables (ADR 0014) and the separate sign-in and worker roles (ADR 0020, ADR 0021) |
| DC2 fields encrypted | **Done for numbers and phones**. Document numbers and member phones are envelope-encrypted, and a `pg_dump` holds no plaintext. Expiry dates stay plain, as in the blueprint's target table (§12.6). The key is a Render secret, not Key Vault. Since slice 17 it can be checked, backed up and rotated (ADR 0026); recording the backup of the Render key is the user's step |
| Render retired | **No, by the user's decision** (10 Dec 2026). The gate stays open, so no real user data is allowed |

## Gap check output

Command: `python docs/scripts/trace_check.py`

```
By status: Done 15, In progress 204, Built 63, Not started 70, Deferred 38, N/A 235
Missing: 0
No gaps: every blueprint item has a row, and every Done/Deferred/N-A row is justified.
```

## Phase 1 deliverables (blueprint §24.4)

| Deliverable | Status | Evidence or blocker |
|---|---|---|
| Table renames, `tenant_id`, RLS forced; isolation suite on PostgreSQL | **In progress (RLS, renames and schemas done)** | Migrations `0004` and `0010`, `backend/app/db/tenancy.py`, `backend/tests/test_isolation_pg.py`, `backend/tests/test_schema_names.py`. Since slice 11 the household tables are `family_groups`, `family_members` and `documents`, and every household key is `tenant_id` (ADR 0019). Since slice 22 the tables are in the `core`, `ai` and `personal` schemas, found through the database's `search_path` (migration `0018`, ADR 0031). Still to do: the engine and product migration branches (§12.10, they need `spidy_engine`) and the §12.10 renames and new tables. The identity tables have RLS since slice 6, with an auth flag (ADR 0014). Since slice 12 sign-in can run as the separate `spidy_personal_auth` role with column grants (migration `0011`, ADR 0020); it is not yet turned on in the Render demo. Since slice 14 households are reached through `memberships` (migration `0013`, ADR 0022), with role permissions on every household route since slice 15 (migration `0014`, ADR 0023), and invitations since slice 16 (migration `0015`, ADR 0024) |
| Field-level envelope encryption for DC2 | **In progress (numbers and phones done)** | `backend/app/security/fieldcrypt.py`, `backend/app/household/sensitive.py`, migration `0005`, `backend/tests/test_fieldcrypt.py` (ADR 0010). Still open: key backup and rotation procedure; whether dates must be encrypted too |
| Problem Details errors, `Idempotency-Key`, tenant-scoped aliases | **In progress (server side done)** | `backend/app/core/problems.py`, `backend/app/core/idempotency.py`, migration `0006`, `backend/app/household/aliases.py`, `backend/tests/test_api_contract.py` (ADR 0011). Since slice 19 the app sends `Idempotency-Key` on every signed write and calls the household paths, and responses carry `RateLimit-*` headers (ADR 0028). Still open: cursor pagination, Redis caching of keys |
| Transactional outbox, job table, worker, expiry scans | **In progress (bar met in tests)** | `backend/app/worker/` (runner, handlers, cron), `backend/app/core/outbox.py`, `backend/app/notifications/router.py`, migration `0007`, `backend/tests/test_worker.py`, PostgreSQL test with two workers (ADR 0012). The roadmap bar, "a job survives a worker restart; an expiry scan produces exactly one notification per due item", is tested. The app shows the feed since slice 7 (ADR 0015), live over SSE on web since slice 10 (ADR 0018). Since slice 13 the worker can run as its own role, `spidy_personal_worker` (migration `0012`, ADR 0021), not yet on in the Render demo. Still open: push, Redis fan-out for the stream, quiet hours and preferences, and a separate worker service |
| GitHub Actions: tests, build, deploy | **In progress (tests, scans and image build; no deploy)** | `.github/workflows/ci.yml` (ADR 0013). Not run on GitHub yet, because nothing is pushed. No registry push or staging deploy: Render deploys stay manual. Merges are blocked only once branch protection is turned on for `main` |
| Redis nonce cache, rate limits, idempotency across replicas | **In progress (built and tested with fakeredis; no Redis server)** | Since slice 20, `SPIDY_STATE_BACKEND=redis` puts nonces, rate-limit counters and the live-feed signal in Redis (ADR 0029); idempotency already holds across processes in its table (DIS-11). The two-replica exit check passes with two clients on one fakeredis server. Still open: a real Redis (a new service on Render, the user's call) and a run with two API processes; Render stays on memory with one instance |
| Model Gateway with the Stable `claude-haiku-5-5` fallback, budget caps, cost logging | **In progress (budget caps and cost logging done; fallback blocked)** | Since slice 21 every model call is metered to `usage_records` (migration `0017`) with tokens and list-price cost, and a monthly allowance per household (AI actions and a cost ceiling, Dubai month) is checked before each AI action: 429 `quota_exceeded` with the renewal date (`backend/app/providers/gateway.py`, `backend/tests/test_model_gateway.py`, ADR 0030). The owner sees it on More. Still open: the Haiku fallback (no Anthropic API key, W45), the redaction pre-processor (§7.7), complexity routing, plan quotas (Phase 3), and refusing calls with no household (DIS-12) |
| Android Keystore key, biometric confirm key | **Blocked** | Needs the phone and an Expo dev build with a native module |
| Passkeys for sign-in and L4 step-up | **In progress (server side done)** | `backend/app/auth/passkeys.py`, `backend/app/auth/passkey_router.py`, migration `0009`, `backend/tests/test_passkeys.py`, PostgreSQL test, and a real-Chrome check with the virtual authenticator (ADR 0016). The web app has the buttons and export is L4 since slice 9 (ADR 0017). Household invitations are L4 with the step-up since slice 16 (ADR 0024). Still open: native Android passkeys and origin, member removal and account deletion at L4, and the phone check |
| `spidy_engine` package shared with Business | **Blocked** | Needs the SPIDY Business repository |
| Azure UAE North staging via Terraform | **Not planned** | The user decided to stay on Render and Neon (10 Dec 2026) |
| Render and Neon retired | **Not planned** | Same decision. The gate item "Render retired" stays open, so no real user data |
| Product strings in configuration, no Business wording | Done in Phase 0 for user-visible text | `backend/tests/test_personal_wording.py`. Table names follow the family wording since slice 11 (ADR 0019) |

## What slice 1 changed

- **Migration `0004_row_level_security`** (PostgreSQL only):
  - two helper functions;
  - RLS enabled **and forced** on 15 tables;
  - one fail-closed policy per table.
- **`backend/app/db/tenancy.py`** keeps the scope on the session and re-applies `set_config(..., true)` at the start of every transaction. It does nothing on SQLite.
- **The scope is set** in `get_current_user`, `owned_household`, the MCP endpoint, the demo seed and the SSE poll sessions.
- **ADR 0009** records the slices, the blockers and how to run the PostgreSQL suite.

## What slice 2 changed

- **Each household gets its own data key.** It is a random 256-bit key, stored only wrapped (AES-256-GCM under a key-encryption key) in `companies.dek_wrapped`.
- **Where the keys come from:** the key-encryption key and the lookup HMAC key are derived with HKDF from `SPIDY_DATA_KEY`. `render.yaml` generates that secret, and production refuses the development placeholder.
- **Document numbers:** stored as `number_enc` (AES-256-GCM, bound to the household and the field), `number_hmac` (per-household keyed hash) and `number_last4`.
- **Member phones:** stored as `phone_enc`.
- **The plaintext columns are dropped.**
- **Migration `0005`** encrypts existing rows. On PostgreSQL it lifts FORCE RLS only within its own transaction. Its downgrade decrypts back.
- **The API is unchanged for the app:** lists show the last 4, the detail view shows the full number, member lists show the phone, and the approved export holds the full values.

## What slice 3 changed

- **Problem Details (RFC 9457) for every error.** Bodies are `application/problem+json` with `type`, `title`, `status`, `detail`, `instance`, `code` and `trace_id`. `trace_id` is also sent in the `X-Trace-Id` header.
  - `detail` keeps the old message, so the app still works. For 422 it is now a readable string, and the per-field list is in `errors[]`.
  - Codes follow the §14.6 table: `unauthenticated`, `signature_invalid`, `nonce_replayed`, `device_not_owned`, `tenant_forbidden`, `already_executed`, `payload_mismatch`, `approval_expired`, `payload_too_large`, `validation_failed`, `rate_limited` and `model_unavailable`.
- **Status changes:**
  - The AI cap's 429 now carries `Retry-After`.
  - A model outage in the Reader is 503 (it was 502), and a missing model key is 503 (it was 501).
  - No other status codes changed.
- **`Idempotency-Key`** on POST, PUT, PATCH and DELETE:
  - **Same key and body:** the stored response is returned (`Idempotent-Replayed: true`), and the handler does not run again.
  - **Different body:** 422 `idempotency_key_reuse`.
  - **Request still running:** 409.
  - **What is kept:** only 2xx responses, each sealed with AES-256-GCM, for 24 hours.
  - **Storage:** table `idempotency_keys` (migration `0006`), user-scoped under forced RLS.
- **Household-scoped aliases:**
  - `GET /households/{hid}/overview`
  - `GET .../members/{mid}/plan`
  - `POST .../briefings`
  - `POST .../documents/extract`
  - `POST .../agent/messages`
  - `GET .../actions?status`

  Each checks the household first. The old paths stay, and the app still uses them.
- **App:** the client's `SpidyError` now keeps `code` and `trace_id`. It sends no keys yet.

## What slice 38 changed

- **Tracker W78 and W79, ADR 0047:** Kafka and separate services, the user's request of 11 Dec 2026.
  - `app/core/bus.py`: an event bus with a Kafka driver (`aiokafka` 0.15.0) and an in-process stand-in for tests. `SPIDY_EVENT_BUS` is `outbox` (the default, unchanged) or `kafka`.
  - With `kafka`, the worker relays outbox events to the topic `spidy.domain-events` and marks them dispatched only once Kafka has acknowledged them. If Kafka does not answer within 20 seconds, the events wait in the outbox and the tick goes on.
  - `app/services/notifications.py`: the consumer. It records each event in `core.consumed_events` (migration 0027, RLS forced, worker only) in the same transaction as the jobs the event makes. It commits the Kafka offset only after that, so each event is acted on once.
  - `scripts/run_services.py` runs the API, the worker and the notifications service as three processes.
  - Kafka 4.4.0 (KRaft, one node, localhost only) and a Java 21 runtime are installed under `D:/dev`, with their checksums verified.
  - Tests and CI stay on the outbox, whatever `.env` says. Render is unchanged.
  - Checked live on Supabase with synthetic accounts, which were deleted afterwards. That run found a send to a stopped broker that never ended and held up the worker; it is fixed and has a test.
  - The blueprint postpones a message broker until after the MVP (§8.1, §24.10). This difference is DIS-24.

## What slice 37 changed

- **Tracker W34 and W77, ADR 0046:** RAG over the household's own records, and pgvector.
  - `app/agent/rag.py`: on each agent turn, the reader's visible tasks, events and documents are ranked against the message. Keywords are taken from what people wrote, and vectors are used when an embeddings provider is on; the two are merged by reciprocal rank. Up to 8 matching records go into the prompt as quoted data, after the memories.
  - The trace gets a Memory step, "Found N household records matching this message", worded on the device in English and Arabic. The grounding check counts the records as sources.
  - Visibility follows the lists' rules (ADR 0023). A document's text never holds its number, and card numbers are masked.
  - Migration 0026: `ai.item_embeddings` (RLS forced, by household). Where the database offers pgvector, the extension is created and both embedding tables get a `vector` column, filled by a trigger from the JSON. Memory recall and retrieval then rank in SQL (`app/agent/vectors.py`); elsewhere they rank in code. There is no ANN index yet.
  - `SPIDY_EMBEDDINGS_PROVIDER=gemini`: `gemini-embedding-001`, 768 numbers, metered with estimated tokens. It is off by default and has never been called live.
  - Alembic sets the database's search path for its session; Supabase's `postgres` role had overridden it, and migration 0026 at first failed there, rolling back cleanly.
  - `scripts/supabase_roles.py` now also grants the app role use of the extension's schema.
  - Supabase: migrated to 0026, pgvector 0.8.2 in `extensions`. Agent turns as `spidy_app`, with the mock model and mock embeddings, ranked memories and records with pgvector.

## What slice 36 changed

- **The user's request of 11 Dec 2026 (ADR 0045, tracker W80):** Supabase as the database and the store, and no SQLite.
  - Storage: the settings take the dashboard's names (`SUPABASE_URL`, `SUPABASE_SECRET_KEY`, `SUPABASE_S3_BUCKET_NAME`). Supabase is used when its URL and key are set. Run against the real project: the bucket `spidy-personal-dev` was created private, and a synthetic object went in, came back and was deleted.
  - The project's database held another app's tables and data. They were backed up with `pg_dump` to `D:/spidy-backups/` and then dropped. Supabase's own schemas were left alone.
  - The 25 migrations ran on Supabase as the owner. `alembic/env.py` now uses `SPIDY_OPS_DATABASE_URL` when set.
  - `scripts/supabase_roles.py` makes the app role `spidy_app` (NOBYPASSRLS) and writes its URL into `.env`, without printing the password. It also revokes every privilege of Supabase's API roles on SPIDY's tables and checks RLS.
  - The settings refuse SQLite unless `SPIDY_ALLOW_SQLITE` is set, which only the web checks and their CI migration step do. `runapp.txt` and `.env.example` now describe Supabase.
  - The tests and the web checks can never reach the hosted database or bucket: their URLs are pinned or blanked before the app loads.

## What slice 35 changed

- **Tracker W76, ADR 0044:** an object store with a Supabase Storage driver, the second of the user's requests of 11 Dec 2026 (Supabase for storage only; Neon stays the database).
  - `app/core/objects.py`: raw backends that store bytes under a key. `LocalBackend` is the old folder behaviour. `SupabaseBackend` uses the Storage REST API with the service key. It creates its bucket private and refuses a public one, uploads with `x-upsert`, deletes in batches and walks a prefix page by page. It refuses http except for a local test server.
  - `app/voice/store.py`: `EncryptedStore` seals each object with the owner's voice key before the backend sees it, so Supabase holds ciphertext only. The scheme is unchanged from ADR 0041.
  - `SPIDY_OBJECT_STORE` is `local` (the default) or `supabase` (`SPIDY_SUPABASE_URL`, `SPIDY_SUPABASE_SERVICE_KEY`, `SPIDY_SUPABASE_BUCKET`). Terraform already sets them when `enable_supabase_storage` is on (ADR 0043).
  - Fails closed: a store that cannot be reached gives `503 object_store_unavailable`, and nothing is committed. A half-configured store is `503 voice_store_unconfigured`.
  - All store calls are async now: withdrawal, take deletion, the L3 voice deletion and the account purge await them, and erasing many takes is one batch delete.
  - Tested against an in-process fake of the Storage routes, **never against a real Supabase project**: that needs a free project and its service key from the user. Supabase has no UAE region (DIS-22), acceptable only while the data is synthetic.

## What slice 34 changed

- **The user's request of 11 Dec 2026** for RAG, a vector database, Supabase, Kafka, Terraform and microservices. The user chose: Supabase for storage only, local first, free tiers only, Terraform written and planned only, no Docker. This slice is Terraform (W75, ADR 0043); slices 35 to 37 do the rest.
  - `infra/terraform/`: the Render web service (free plan, inline worker, the env vars of `render.yaml`), the Neon project (PostgreSQL 17, database and owner role by variable), and an optional Supabase project for object storage; an optional paid background worker. Providers pinned, lock file committed, schemas read from the providers.
  - `SPIDY_DATA_KEY` and `SPIDY_JWT_SECRET` are passed in (the existing values from their backups), never generated; the Supabase database password is write-only; `prevent_destroy` on the Neon and Supabase projects; voice stays off.
  - `terraform test` with mocked providers (4 runs, all plans); a CI job `terraform` runs fmt, validate and test. Terraform 1.17.3 was installed on D: (checksum verified), with its provider cache on D:.
  - Never planned or applied against a real account. `infra/terraform/README.md` gives the import order and warns that Terraform owns the service's whole env var set. DIS-21: not `azurerm`, local state.

## What slice 33 changed

- **Tracker W72, V2, ADR 0042:** takes of the script lines, still off unless `SPIDY_VOICE_ENABLED` is set and still synthetic audio only (D-V2).
  - Migration `0025`: `voice_recordings` (unique per profile and SHA-256) and `voice_quality_reports` (one per take), in `personal`, each with forced RLS on `user_id`.
  - `POST /me/voice/profiles/{id}/recordings` analyses the take while the request waits and answers 201 with the verdict, the report and the progress (DIS-20; the API spec planned a job). Only accepted takes keep audio, sealed as the consent clip is. Duplicates, unknown lines, unreadable audio and locked voices are refused with their own codes.
  - `GET` lists the takes with their reports; `DELETE` of one take removes its audio and row at once.
  - Progress: accepted seconds and the categories covered; a voice moves `draft` → `collecting` → `ready_to_train` at 180 s over 8 of 10 categories (Targets), and back when a take is deleted.
  - Deleting a voice that keeps audio is the L3 proposal `voice_profile_delete` (app only): approval erases the objects and keeps the rows as metadata. A voice that keeps none is deleted at once. DIS-19 is closed.
  - Withdrawing `voice_clone` now erases the audio of every take. The export lists the takes' metadata and verdicts, never the audio.
  - App: a progress meter per voice, a takes panel (the next line to record, Record this line, Stop and check, the verdict with reasons, Next line, the takes with Delete), the L3 approval card with plural forms (draft Arabic).
  - The `voice` web check now records a take and deletes the voice through the approval card.

## What slice 32 changed

- **Tracker W72, V1, ADR 0041:** personal voice, off unless `SPIDY_VOICE_ENABLED` is set (D-V2: synthetic voices only until the data gate).
  - Migration `0024`: `voice_consent_records` (append-only), `voice_profiles`, `voice_settings`, `voice_keys`, in `personal`, each with forced RLS on `user_id`.
  - `/me/voice/consent` (statement version and hash, typed name matched to the account holder's own record, a spoken line checked and stored encrypted; withdrawal switches every voice off), `/me/voice/profiles` (2 drafts at most; another user's is a 404), `/me/voice/script` (20 English lines in 10 categories).
  - `VoiceCloneProvider` with `FakeVoiceProvider`, a labelled MOCK. ElevenLabs waits for an account (V3).
  - Audio never in a row: objects sealed with a per-user voice key wrapped by `SPIDY_DATA_KEY` under its own label; `data_key verify`, `check-backup` and `rotate` cover voice keys. Account erasure removes the objects.
  - An energy-based WAV quality analyser (Targets, to be calibrated in V2). The browser's recording is turned into WAV in the app and sent as base64 JSON (DIS-19).
  - App: a Personal voice card on More (English and Arabic, draft Arabic). Recording works on web; Android waits for the phone check.
  - A `voice` web check with Chrome's fake microphone playing a generated tone.
- **A flaky test fixed:** `test_a_removed_member_stream_ends` (slice 29) read the adult's id after joining them to the household, when the household had two memberships, so it sometimes removed the owner instead. It now reads the id first; 8 runs out of 8 pass.

## What slice 31 changed

- **Tracker W62, ADR 0040:** the web checks are in the repository, in `webcheck/`: a harness over the Chrome DevTools protocol, a backend launcher with a MOCK chat model, a runner (export to a scratch folder, new SQLite database, port 8002, one Chrome profile per check, results and screenshots, exit 1 on failure), and three checks: `core`, `chat` and `session`. Every check also fails on a page error. A CI job `webcheck` runs them; it has not run yet, because nothing is pushed. The earlier slice drivers are not ported.
- **Tracker W65:** READMEs audited.
  - The root README said "60 tests", port 8000 and "Render asks for two values". It now points to the final documents, uses port 8001 like the app and `runapp.txt`, and sends deployment to the guide. `app/.env.example` uses 8001.
  - `backend/README.md` lists every package, migrations to 0023, and drops "no Redis fan-out", which ADR 0029 made untrue.
  - `backend/eval_results/README.md`: "Not covered yet" now says what has code and what has no live run. One figure was wrong: run 3's refusals took 9 to 11 ms in the results file, not 9 to 16 ms. It is corrected, with a note.
- **Tracker W37 (PP-6):** `competition/PERSONAL_PITCH_NUMBERS.md` lists every number the Personal pitch may use, each read from its results file, and the mentor-brief numbers that are Business runs and must not be used for Personal. The deck and demo script are not written yet, so the check of the pitch itself stays open.
- **Tracker W39, part:** a backup and restore drill, `backend/scripts/restore_drill.py`, on the local PostgreSQL 17. It dumps a synthetic database with `pg_dump -Fc`, restores it, and checks the revision, row counts, RLS, policies, grants, `search_path`, every encrypted field with the right key and none with a wrong one, and sign-in on the copy. 15/15 on 11 Dec 2026 (`docs/ops/RESTORE_DRILL.md`). Neon's own restore, billing and the paid beta still need the user.

## What slice 30 changed

- **Tracker W64, ADR 0039:** SPIDY's own sentences follow the request's language.
  - The fixed replies (model unavailable, no answer, too many rounds) are in English or Arabic.
  - The approval summary of a chat proposal (`task_create`, `shopping_add`, `calendar_add`, `prepare_renewal_pack`, `reminder_delete`) is written in Arabic for an Arabic request, in the reply and on the approval card.
  - Draft Arabic, not native-reviewed (W53). App-only proposals keep the English summary; their card titles are already in the app's language.

## What slice 29 changed

- **Tracker W63, ADR 0038:** signing out ends sessions and open notification streams.
  - Migration `0023`: `users.sessions_revoked_at` and `devices.signed_out_at`. An access token issued before either cut-off is refused on every request; `iat` is now sub-second.
  - `POST /auth/logout` signs out on the token's device (DIS-18); `POST /auth/logout-all` also sets the account's cut-off; revoking a device ends its tokens.
  - The notification stream checks the session and household access on every look and ends with `signed_out`, `device_revoked`, `account_closed`, `access_removed` or `token_expired`. Sign-outs and revocations wake it at once.
  - App: Sign out calls `POST /auth/logout` first, and More has **Sign out everywhere**, which returns to sign-in with a notice (English and Arabic).

## What slice 28 changed

- **Tracker W36, ADR 0037** (§25, §10 AI output validation, §19.24, PP10). **Partly done:** the live runs are not made (they need the user's word), and the Arabic sets are a draft that native speakers have not written or reviewed (DIS-16).
- **Guardian in Arabic** (code, before the model):
  - diacritics folded, hamza kept;
  - payment needs something paid for nearby, and "حول" counts as "transfer" only at the start of a request;
  - submission and deletion rules in Arabic; deleting everything was not refused in Arabic before (§19.24);
  - "remind me to pay" and "how do I submit" pass;
  - Arabic requests are refused in Arabic.
- **Guardian eval:** 57 labelled cases (`eval_fixtures/guardian_cases.json`), run offline by `scripts/guardian_eval.py`, and gated in CI by `tests/test_guardian_eval.py`.
  - Before the fix: 34/54, with 14 requests not refused, 6 harmless ones refused, and 0/7 Arabic refusals in Arabic.
  - After: 57/57, including 3 cases added after the fix.
  - Results are in `backend/eval_results/*_guardian_*`.
- **Grounding check** (`app/agent/grounding.py`): on every model-written answer, the dates, amounts, day counts and percentages are looked up in the turn's tool results, the user's messages, the memories and today's date. It reads Arabic dates and digits too. It is recorded as a Guardian step, worded in English and Arabic on the device. It measures; it does not block (DIS-17).
- **Live agent eval:**
  - `--set arabic|all` adds 10 draft Arabic scenarios, including Gulf phrasing and a mixed message, with a reply-in-Arabic check and three must-pass refusals;
  - every run records its grounding step, and the report has a grounding total;
  - the prompt now asks for replies in the user's language (unmeasured).
- **Reader eval:** synthetic specimens and cases for all 8 document types (six new), with an offline check that coverage and expectations match the reader's validators.
- **Not yet:** the live runs; native review; grounding of names and worked-out dates; the phone check.

## What slice 27 changed

- **Tracker W34, ADR 0036** (§5.4, §7.6, §12.4 `ai.memory_embeddings`). **Partly done:** no pgvector and no real embeddings call (DIS-15).
- **Recall:** the agent no longer gets just the 20 newest memories.
  - `app/agent/recall.py` ranks the user's memories for each message by shared words, normalised for English and Arabic, and, when an embeddings provider is on, by cosine similarity.
  - The two rankings are merged by reciprocal rank. Relevant memories come first; the newest fill the rest, up to 20 memories and 4,000 characters.
  - Each memory used gets `last_used_at`. The trace has a **Memory** step.
- **Vectors:**
  - a new `memory_embeddings` table in the `ai` schema (migration `0022`), one per memory and model, private to its owner under forced RLS, deleted with the memory;
  - vectors are made inside the user's turn when first needed, and again after an edit;
  - card numbers are masked before text is embedded.
- **Provider:** `SPIDY_EMBEDDINGS_PROVIDER` is `off` (default), `azure` (Azure OpenAI `text-embedding-3-small`; only run against a stand-in transport, never against Azure) or `mock` (a word-hashing MOCK for tests and checks).
  - Embedding calls are metered as kind `embedding` under the turn's action, at USD 0.02 per 1M tokens (the OpenAI list price as a proxy).
  - A failed call leaves the turn on keywords.
- **App:**
  - the memory list says **Last used** or **Not used yet**;
  - the Memory step is worded on the device in English and Arabic.
- **Fix found on the way:** the conversation routes gave UTC times, so a chat from 01:30 in Dubai showed the day before. They now give UAE time, like the household routes.
- **Not yet:** pgvector and full-text indexes (DIS-15); a real embeddings call (needs an Azure resource and the user's go-ahead); recall across languages; retrieval over document fields; the phone check.

## What slice 26 changed

- **Tracker W35, ADR 0035** (blueprint §17.3, §17.4 C10, C20, C23; Screen 16).
- **Skeletons:** `Skeleton` in `app/src/ui/states.tsx` (rows, cards, lines, bubbles, tiles):
  - shown after 300 ms, on a first load only, so a quick load never flashes and a refresh keeps what is on screen;
  - on Home, Documents, Plan, Money, Notifications, Chat (the list and the thread) and More;
  - the blocks are hidden from screen readers, which hear one "Loading"; the pulse stops when reduced motion is on.
- **Offline banner:** `OfflineBanner`, with the online flag in `app/src/lib/network.ts` (browser events, plus the app's own requests: a failed fetch means offline, any answer means online):
  - under the app bar on every tab, as a polite live region; **Back online** shows for 3 s;
  - while offline, the Chat and Home composers say they need a connection, and approval buttons are disabled with a note.
  - The copy differs from the spec: there is no device cache yet, so the banner says what is on screen was already loaded and changes need a connection.
- **ApprovalSheet:** `app/src/ui/sheet.tsx`. L3 and L4 approvals in Notifications are now rows that open it; L2 stays an inline card.
  - Full screen on a phone; a centred dialog 560 wide over a backdrop when wide.
  - Who it affects (you, the household, an invited person, or a named member) and a live countdown.
  - States: review, the L4 passkey step, done, declined, failed with **Try again**, and expired.
  - Focus moves to the title; Escape closes it on the web, except while it is working or asking for the passkey.
  - `decide` in `useDesk` now reports what happened (approved, declined, failed, cancelled) and when it is asking for the passkey.
- **Deviations** (ADR 0035): inline approval cards stay on Home and Chat; there is no mock-up of the phone's own biometric prompt; crossing 900 px closes the sheet; failures show no Details or trace id yet.
- **Backend:** no change.
- **Not yet:** a device cache for offline reading; the phone check.

## What slice 25 changed

- **Tracker W33, ADR 0034** (§12.4 `ai.conversations`, §12.10, §14.10, §19.9).
- **Chat threads:**
  - a new `conversations` table in the `ai` schema (migration `0021`), private to its account under forced RLS, placed in the household it was held in;
  - each turn carries `conversation_id`;
  - the migration gives each account with earlier turns one conversation holding them all.
- **Memory per chat:** the agent's short-term memory is the last 10 turns of the same chat, so a new chat starts clean. `POST /agent/message` and its household alias take `conversation_id` or `new_conversation` and return `conversation_id`. Naming neither continues the latest chat, as before.
- **Routes:**
  - `GET /households/{hid}/conversations`, `GET .../{id}/messages` and `DELETE .../{id}` (§14.10, owner only);
  - the same at `/me/conversations` for an account with no household.

  Deleting is device-signed and removes the chat and its turns at once, after an inline confirm (DIS-14: no undo).
- **App:**
  - a **Your chats** list on Chat: beside the thread when wide, behind a **Chats** button when compact;
  - **New chat**, open, and delete;
  - the latest chat opens when Chat is first shown, so a reload no longer empties it.
- **Export:** the account export now includes the chats.
- **Fixes found on the way:**
  - a new chat's title could have held a card number typed in the first message; titles are now masked like the turns;
  - the **Who has access** list could swap rows made in the same instant; the owner now always comes first.
- **Not yet:** approval results shown in the thread are not stored, so a reopened chat shows only the user's and SPIDY's turns; the phone check.

## What slice 24 changed

- **Tracker W32 rest (W70, `roles.manage`, W71), ADR 0033** (§5.13.1 PM-13, §10.7, §16.9).
- **Opening a joined household (W70):**
  - `GET /households` now carries each role's `permissions`;
  - the app opens the household chosen last, else the account's own, else the first joined. **Your households** on More switches between them, and joining offers to open the household at once;
  - screens follow the role: an adult has no Chat, a read-only Documents tab with their own records, and Plan and Money; a viewer has Home, Plan (assigned tasks and the list) and More. Home in a shared household says which household and role.
- **Role changes (`roles.manage`):**
  - `GET /households/{hid}/memberships`, `PATCH` (adult or viewer) and `DELETE` (end access) on `/households/{hid}/memberships/{id}`;
  - changes are L4 `household_access` proposals with a passkey step-up, and the person record stays when access ends;
  - the **Who has access** card on More.
- **The owner is told (W71):** accepting writes an `invitation.accepted` outbox event; the worker's `invitation_notice` job writes one in-app notification per invitation, worded on the device in English or Arabic. Migration `0020` lets the separate worker role read invitations.
- **Fixes found on the way:**
  - an account with no household of its own now sees its own approvals (account deletion, export) through `GET /compliance/actions`, and gets the Settings and Passkeys cards;
  - More waits for the first household lookup, so an invitation being confirmed is not lost when the layout changes (found in the web check).
- **Not yet:** push for the notice (W51); the phone check. Seen in the web check and not fixed here: dates such as "accepted 10 Dec" in the access cards are the UTC date, so just after midnight in Dubai they show the day before.

## What slice 23 changed

- **Tracker W31, ADR 0032** (§5.13.1 PM-15 and PM-19, §10.9, §12.9 DC1, §14.10). The first Priority 2 item.
- **Removing a member** (`DELETE /households/{hid}/members/{mid}`, owner only):
  - it proposes `member_remove` at L4, approved with a passkey; the summary names the person, their document records and any account that loses access;
  - on approval the person and their document records are deleted at once, a linked account loses access and open invitations are revoked;
  - it refuses yourself and the owner (409).
- **Deleting an account** (`POST /me/delete`):
  - it proposes `account_delete` at L4; the summary gives the erase date and what goes with the account;
  - on approval the account is closed at once: status `deleted`, every token and device revoked, pending actions cancelled, other accounts in its households shut out, joined households left;
  - the daily `account_purge` job (03:45 Dubai) erases it 30 days later; foreign-key cascades remove what it owns.
- **Migration `0019`:** `users.deleted_at`, the `account_purge` schedule, a users policy that lets the worker see and delete only deleted accounts, and the worker role's grants for that.
- **SQLite now enforces foreign keys** on the app and test engines, so cascades behave as on PostgreSQL.
- **App (More):** a remove control on each member; a **Delete your account** card with export first, shown with or without a household; after the approval the app signs out and the sign-in screen says when everything is erased; signing in again says "This account is closed.".
- **The plan said a 7-day grace period.** The blueprint says 30 days in §10.9, §12.9 and §14.10, so 30 days is built.
- **Deviation DIS-13:** a removed member is deleted at once, not soft-deleted for 30 days; there is no self-service restore; no crypto-shredding, so database backups keep deleted data until they age out.
- **Not yet:** restore by an operator has no tool; closing open live-feed streams at deletion (a stream ends within 5 minutes and is refused when the app reopens it); the phone check.

## What slice 22 changed

- **Tracker W24, ADR 0031** (§12.3 to §12.5, §12.10). The last Priority 1 item.
- **Migration `0018` moves all 33 tables** with `ALTER TABLE … SET SCHEMA`: 20 into `core`, 4 into `ai`, 9 into `personal`. Rows, indexes, policies, forced RLS and grants move with them. On SQLite it does nothing.
- **The database's `search_path` is `public, core, ai, personal`**, so the code keeps plain table names:
  - `public` comes first, so a table created without its schema is caught by the tests;
  - if the migrating role does not own the database, the path is set for that role only, with a notice.
- **USAGE on the new schemas goes to PUBLIC**, as on `public`. Table grants and RLS still decide access, so no one's access changed.
- **`app/db/schemas.py`** maps each table to its schema; a test fails if a model has none.
- **`alembic check` on PostgreSQL** compares the models in their schemas. A probe in `env.py` now ends its own transaction first; without that, an upgrade would never commit.
- **Deploys:** the container's `alembic upgrade head` applies 0017 and 0018 to Neon on the next deploy.
- **Restores:** a plain `pg_dump` does not carry the `search_path`; the runbook says how to set it.
- **Not yet:**
  - the engine and product Alembic branches (they need `spidy_engine`);
  - the §12.10 renames (`authentication_sessions`, `agent_execution_steps`, `messages`) and new tables;
  - the `migrator` and `ops_readonly` roles.

## What slice 21 changed

- **Tracker W26, ADR 0030** (§7.5, §12.3, §14.10, §19.21, §21.3).
- **Every model call is metered** to a new `usage_records` table (migration `0017`): household, user, run id, kind, model, tokens, cost at the list price, latency. Append-only under forced RLS on PostgreSQL.
- **Prices** come from the blueprint's §7.5 table (9 Dec 2026), including the `gemini-3.8-flash` rise on 1 Jan 2027. They are Assumptions. A model with no listed price is charged at the highest listed price and marked.
- **A monthly AI allowance per household** (an account without a household has its own):
  - an AI action is one run, however many model calls it makes;
  - 600 actions (`SPIDY_AI_MONTHLY_ACTIONS`) and USD 5 of model cost (`SPIDY_AI_MONTHLY_BUDGET_USD`, an Assumption) per Dubai calendar month;
  - past either, chat and the document reader are refused before any model call: 429 `quota_exceeded` with `Retry-After` and the renewal date, shown in plain words in the app.
- **`GET /households/{hid}/usage`** (owner only) and an **"AI use this month"** card on More, in English and Arabic.
- **Not yet:**
  - the Haiku fallback (W45, no Anthropic key), redaction (§7.7), complexity routing;
  - plan quotas and the upgrade hint (Phase 3);
  - calls with no household are metered, not refused (DIS-12);
  - the cap can be passed by one action, because an action's cost is known only after it runs.

## What slice 20 changed

- **Tracker W27, ADR 0029** (§9.4, §9.7, §14.5, §14.7, §14.8).
- **One switch, `SPIDY_STATE_BACKEND`** (`redis` or `memory`; unset follows `SPIDY_NONCE_CACHE_BACKEND`, so Render keeps memory). Every Redis key starts `spidy:personal:`, and Redis holds no personal data values.
- **Nonces in Redis** are shared by every API process. If Redis is down, signed requests get 503 (fail closed).
- **Rate limits in Redis:**
  - a sorted-set window per user or device, exact across processes (`WATCH`/`MULTI`), giving the same answers as the in-memory window;
  - if Redis is down, requests pass uncounted and a warning is logged (fail open).
- **The live feed is woken, not polled:**
  - the worker signals the owner after new notifications, and marking read signals too;
  - streams look on their own every 15 s when signals can reach them, otherwise every 2 s as before;
  - the signal carries no content: the stream still reads under its own RLS scope.
- **`GET /readyz`** checks the database and, when used, Redis.
- **Idempotency stays in its table** (DIS-11): the unique claim already holds across processes.
- **Not yet:**
  - a real Redis server and a run with two API processes (tested with fakeredis);
  - Render needs a Redis service before a second instance;
  - the agent run stream still polls during a run.

## What slice 19 changed

- **Tracker W28, ADR 0028** (§14.1, §14.5, §14.7, §14.10).
- **`GET /households`** lists the account's households: one entry per active membership, with role, member and `primary` (the account's own household). Each is read in its own RLS scope.
- **`POST /households/{hid}/documents`** saves confirmed document fields on the household path. §14.10 has no such route (DIS-10).
- **The app:**
  - Takes its household id from `GET /households`, and calls overview, briefing, actions, agent turns and document reads and saves on `/households/{hid}/...`.
  - Before a household exists, it shows the same empty home as before; the briefing and the agent use their user-level routes.
  - Every signed write carries a fresh v4 `Idempotency-Key`, the same on every try. It retries once after a network failure, and waits on `409 idempotency_in_progress`.
  - When the AI cap is reached, Chat says so and says when to try again, in English and Arabic.
- **Rate limits on the server:**
  - New: signed writes are limited per device, 120 a minute (§14.7 Target, `SPIDY_SIGNED_WRITES_PER_MINUTE`), counted only after the signature is valid.
  - Limited responses carry `RateLimit-Limit`, `RateLimit-Remaining` and `RateLimit-Reset`, exposed through CORS.
  - A 429 is Problem Details `rate_limited` with `Retry-After`.
- **Not yet:**
  - the counters in Redis (W27), so they are per process and reset on restart;
  - auth-attempt and MCP limits;
  - choosing among several households in the app (it uses the primary one);
  - cursor pagination.

## What slice 18 changed

- **Migration `0016`** (ADR 0027; tracker W30; §12.3, §14.10, §18.5): the `notification_preferences` table, one row per user and channel (`in_app`, `push`, `digest`). Quiet hours are stored as Asia/Dubai times. RLS is forced on the user's own rows. A missing row means the default.
- **The API:**
  - `GET /me/notification-preferences` returns the three channels and the quiet hours (default 22:00 to 07:00), and whether it is quiet now and until when.
  - `PATCH` is a device-signed L1 write. The in-app feed cannot be turned off, times are 24-hour, an empty window is refused, and `quiet_hours: null` turns quiet hours off.
- **The delivery rule for push (W51)**, `push_send_at`, gives one of three answers:
  - now;
  - when quiet hours end;
  - not at all (push off, or the daily summary on).

  An approval that would expire before quiet hours end is sent at once. The in-app feed is never held.
- **App:** a Notifications card in More, in English and Arabic, with four rows:
  - the feed, marked always on;
  - phone alerts;
  - quiet hours, with checked time fields;
  - the daily summary.

  It says plainly that phone alerts and the summary start once push notifications are set up.
- **Not yet:**
  - push itself (W51), so the choices do not yet change any delivery;
  - a time zone from the user's profile;
  - the worker's grant on the table;
  - per-category opt-ins (`/me/preferences`).

## What slice 17 changed

- **The key ring** (ADR 0026; tracker W29; §10.4, §12.6):
  - `SPIDY_DATA_KEY` is the current master key, and the optional `SPIDY_DATA_KEY_PREVIOUS` opens what the old one wrapped or sealed, during a rotation.
  - Each master has a one-way key id (`local-` and 12 hex characters), now stored in `family_groups.dek_key_version`. Rows written earlier keep `local-v1`, and every key is tried for them.
  - The app refuses to start when the previous key equals the current one, or when it is weak in production.
- **`python -m app.ops.data_key`:**

  | Command | What it does |
  |---|---|
  | `fingerprint` | Shows the key ids |
  | `verify` | Read only: every data key opens and every encrypted field decrypts |
  | `check-backup` | Reads a key on standard input and says whether it, alone, opens every household's data key |
  | `rotate` | A dry run by default; `--apply` re-wraps the data keys and recomputes the lookup hashes, in batches; idempotent |
  | `rotate --new-deks --app-stopped` | Also issues new data keys, for a suspected leak |

  - A household that fails is reported by id and left unchanged.
  - Nothing secret is printed.
- **On PostgreSQL the tool runs as the table owner** (`SPIDY_OPS_DATABASE_URL`):
  - it lifts FORCE RLS on the three household tables only inside its own transactions, as migration 0005 does;
  - it checks afterwards that FORCE is back on;
  - the app role is refused.
- **The runbook** `docs/ops/DATA_KEY_RUNBOOK.md`: backup, a proof of the backup, routine rotation, rotation after a leak, a restore drill, and what each failure means.
- **No migration.** There is no app or UI change.
- **Not yet:** the backup of the Render key itself (the user's step), a Key Vault or KMS provider, and rotation of data keys without stopping the app.

## What slice 16 changed

- **Migration `0015`** (ADR 0024; §5.13.1 PM-13, §14.10): the `invitations` table (household, role, optional person record, pending, accepted or revoked, a 7-day expiry), with forced RLS by household.
- **Inviting is L4.** `POST /households/{hid}/invitations` (owner only, `household.invite`) checks the offer and creates the `household_invite` proposal. Nothing exists until the owner approves it on a signed device with a passkey step-up. The tool is app-only; the model never sees it.
- **The link holds no stored secret.** The token is the invitation and household ids sealed with an HMAC (a key derived from the JWT secret). The owner can copy it again while it is open, and it never enters the action result or the trace.
- **The invitee:** `GET /invitations/{token}` previews it and `POST /invitations/{token}/accept` (device-signed) creates the active membership. The token is the only thing that puts a non-member's request in that household's scope, and only for these two steps.
- **Limits:** adult or viewer only; one use; 7 days; one account per person record; 3 invited accounts per household (the Family plan, before billing exists). Cancelling is immediate. A removed member can be invited back.
- **SPIDY never sends the link:** the owner copies it.
- **App (More):** "Who can open this household" (choose the role and person, invite, approve with the passkey, copy or cancel links) and "Join a household" (paste a link or open `/?invite=…`, see what it grants, confirm).
- **Not yet:** opening a joined household in the app, member removal at L4, notifying the owner on acceptance, the Android step-up.

## What slice 15 changed

- **Migration `0014`** (ADR 0023; §10.7, §12.3, §12.7, §14.3):
  - `permissions` holds 22 codes; `role_permissions` holds the §10.7 grants (owner all 22, adult 11, viewer 4, platform admin none). Both are global tables of fixed rows;
  - on PostgreSQL the `family_groups` policy gains "a household sees itself" (`id = app_current_tenant()`); writes stay with the owner.
- **Every `/households/{household_id}` route names its permission** (`app/household/access.py`): no membership is 404, a role without the permission is 403.
- **Non-owners see shared and their own records** (`app/household/visibility.py`):
  - **Adult:** may change only their own records, and sees only the documents (and calendar renewals) of the member they are.
  - **Viewer:** sees and ticks the chores assigned to them, and ticks shared shopping lists.
  - **Owner:** nothing changes.
- **Still with the owner:** the household-wide routes (overview, plans, agent, export, document delete, forget-all).
- **Not yet:** invitations (next), an adult's own view in the app, member removal, the agent's tools for non-owners.

## What slice 14 changed

- **Migration `0013`** (ADR 0022; §10.7, §12.3, §14.3):
  - `roles` holds the four §10.7 roles, with ids derived from the code;
  - `memberships` holds `tenant_id`, `user_id`, `role_id`, `member_id`, `status` and `invited_by`, unique per household and user;
  - every existing household gets an active `owner` membership, linked to its `self` member;
  - forced RLS: a user reads their own memberships; everything else needs the household in scope.
- **Code:** `app/db/membership.py`. The account's household and the `/households/{household_id}` path check now go through an active membership, not `owner_user_id`. So does the notification stream. The demo seed adds the owner's membership.
- **Only `owner` is admitted for now:** adult, viewer and platform-admin memberships open nothing until route permissions exist, so no route is looser than before. The API and the app do not change.
- **Not yet:** `permissions` and `role_permissions`, invitations, adult and viewer access, member removal at L4, the `family_groups` self policy, the `core` schema.

## What slice 13 changed

- **Migration `0012`** (ADR 0021; §12.3 "Worker role", §12.7):
  - creates the role `spidy_personal_worker` (NOLOGIN, NOBYPASSRLS), or raises a NOTICE and carries on when the migrating role lacks CREATEROLE;
  - `app_grant_worker_role()` grants only what the worker uses:
    - the job tables (`jobs`, `schedules`, `domain_events`), with UPDATE limited to the columns the worker changes;
    - the expiry scan's reads (`family_groups`, `family_members`, `documents`) and writes (`notifications`, `agent_events` insert);
    - the idempotency-key sweep (`user_id`, `expires_at`, DELETE).

    It grants nothing on accounts, devices, tokens, tasks, money, memory or messages;
  - once the role can log in, `app_is_worker()` holds only for members of the role, so the `app.worker` flag on the main role opens nothing;
  - the downgrade revokes the grants and drops the functions, and keeps the role.
- **Code:** `SPIDY_WORKER_DATABASE_URL` gives the worker its own pool (`get_worker_session_factory()`), used by both the inline worker and `python -m app.worker`. Unset, nothing changes.
- **Render:** `render.yaml` lists `SPIDY_WORKER_DATABASE_URL` (`sync: false`). The ADR has the operator steps for Neon.
- **Not yet:** turning the role on in the Render demo; the `spidy_personal_migrator` and `ops_readonly` roles; the schema move.

## What slice 12 changed

- **Migration `0011`** (ADR 0020, §12.7):
  - creates the role `spidy_personal_auth` (NOLOGIN, NOBYPASSRLS), or raises a NOTICE and carries on when the migrating role lacks CREATEROLE;
  - `app_grant_auth_role()` grants only what sign-in uses: SELECT and INSERT on `users`, `oauth_accounts` and `refresh_tokens`; UPDATE of `revoked_at`, of `sign_count` and `last_used_at`, and of `used_at`; and SELECT of `(id, user_id, identity_pubkey, revoked_at)` on `devices`. Nothing on household, document or AI tables;
  - once the role can log in, `app_is_auth()` holds only for members of the role, so the `app.auth` flag on the main role opens nothing;
  - the downgrade revokes the grants and drops the functions, and keeps the role.
- **Code:**
  - `SPIDY_AUTH_DATABASE_URL` gives sign-in its own pool. Unset, nothing changes;
  - `get_auth_db` and the new `identity_lookup` use that pool when it exists;
  - the device-signature check, token issue, refresh and passkey login read a `DeviceKey` (four columns) instead of the whole device row.
- **Render:** `render.yaml` lists `SPIDY_AUTH_DATABASE_URL` (`sync: false`). The ADR has the operator steps for Neon.
- **Not yet:** turning the role on in the Render demo; the separate worker role; moving the identity tables into `core`.

## What slice 11 changed

- **Migration `0010`** (ADR 0019, DIS-01):
  - **Tables:** `companies`, `employees` and `employee_documents` are now `family_groups`, `family_members` and `documents`.
  - **Columns:** `company_id` and every `household_id` are now `tenant_id`; `documents.employee_id` is now `member_id`.
  - **Documents:** the table has its own `tenant_id`, backfilled from the member, so its RLS policy no longer joins through the members table.
  - **Names:** indexes, constraints and policies are renamed to match.
  - **Downgrade:** restores 0009 exactly.
- **Code:**
  - the ORM classes are now `FamilyGroup`, `FamilyMember` and `Document`;
  - the household attribute is `tenant_id` on every model;
  - the API's JSON keys and paths are unchanged, so the app needs no change.
- **Guard:** `tests/test_schema_names.py` fails if an old name comes back.
- **Not yet:**
  - the move into the `core`, `ai` and `personal` schemas, with the engine and product migration branches;
  - `core.memberships`;
  - `sponsor_member_id` and dropping `role`;
  - `tenant_id` on reminders, pending actions, agent events and messages.

## What slice 10 changed

- **The live feed** (`GET /api/v1/notifications/stream`, ADR 0018):
  - **Events:**
    - `unread` when the stream opens and whenever the count changes;
    - `notification` for each new one, oldest first, with its id as the event id;
    - `reset` when a `Last-Event-ID` cannot be resumed from;
    - `end` after 5 minutes, when the app opens a new stream.
  - **How it reads:** every 2 seconds it reads the newest 50 rows under the request's RLS scope and sends the unseen ones, so a row committed late with an earlier timestamp is not skipped.
  - **Household:** an optional `household_id`; another household gets 404.
- **App** (`useInbox`):
  - On the web the feed is live, and the 30-second poll pauses while the stream is open.
  - When the stream drops, the poll takes over with no message, and the stream retries after 2 to 60 seconds with the last event id.
  - The panel says whether the feed is live or polled.
  - `SpidyClient.readEvents` now reads both streams, refreshing the token on a 401.
- **Not yet:**
  - Redis pub/sub fan-out (needed before more than one API instance);
  - the stream on Android (needs a native SSE module and the phone build);
  - push, preferences and quiet hours;
  - the household path naming (DIS-05).

## What slice 9 changed

- **The web app uses passkeys** (ADR 0017):
  - **Sign-in:** "Use a passkey" on the sign-in card.
  - **Settings:** a Passkeys card in More, to list, add and remove.
  - **Approvals:** L4 approval cards say "Approve with a passkey" and run the step-up first. Their errors show on the card itself: no passkey yet, a cancelled prompt, or a failed check.
  - **Implementation:** `app/src/lib/passkey.ts` does the WebAuthn conversions by hand. It is off on native Android, which needs the phone build.
- **Data export is L4**, as the blueprint says. A device signature alone gets 403; approving it needs a passkey.
- **Server:** passkey sign-in now ignores an unknown or revoked device id instead of refusing it. Such a device still gets no refresh token, and the app registers its own device next, so no second prompt is needed.
- **Not yet:**
  - native Android passkeys and the Keystore key, so the Android app cannot approve an export yet;
  - member removal and account deletion at L4;
  - the full-screen `ApprovalSheet`.

## What slice 8 changed

- **Passkeys work on the server** (ADR 0016), replacing the 501 stubs:
  - registration: the options call needs the bearer token, and the verify call is device-signed;
  - sign-in with discoverable credentials: the options name no account, and the verify call returns tokens as `/auth/login` does;
  - list and remove.
- **How a ceremony is checked:**
  - py_webauthn verifies each ceremony, and user verification is always required;
  - challenges are server-side, last 5 minutes and work once (migration `0009`, the `webauthn_challenges` table under forced RLS).
- **L4 step-up:**
  - `POST /actions/{id}/step-up/options` gives a challenge bound to the action and its payload hash;
  - `POST /actions/{id}/authorize` refuses any action at level 4 or above without a valid `X-Spidy-StepUp` passkey assertion;
  - the trace records `step_up: webauthn_uv`.
- **Configuration:** `SPIDY_WEBAUTHN_RP_ID` and `SPIDY_WEBAUTHN_ORIGINS`. They are left unset on Render (`render.yaml`, `sync: false`) until the user sets the host name, so passkeys fail closed there.
- **Not yet:**
  - the app's passkey buttons;
  - no action is L4 yet: export stays L3 until the app can do the step-up;
  - the Android Keystore confirm key;
  - the `approvals` table;
  - rate limits on sign-in.

## What slice 7 changed

- **The notification feed** (`backend/app/notifications/router.py`, ADR 0015):
  - cursor paging on (`created_at`, `id`), with the reference time read in SQL, so rows from one scan that share `now()` page correctly;
  - `unread` counts the whole feed, not the page;
  - each item has a `category` (the Screen 16 filter) and, for document reminders, a structured `subject`: member, document type, expiry date and stage. There is never a document number;
  - a new endpoint, `POST /households/{hid}/notifications/read-all`, device-signed.
- **Screen 16 in the app** (`app/src/screens/Notifications.tsx`):
  - a bell in each screen header, whose badge counts unread notifications plus approvals waiting;
  - **Needs your OK**, which shows approvals and greys out the ones that expired in the last day;
  - **Activity**, which has the filters, "Mark all as read" and "Show older". Opening an item marks it read and goes to its tab;
  - full screen on phones, and a panel from the end side on wide screens.
- **Wording:** reminders are worded on the device in English or Arabic, with the days counted from today, so "expires in 30 days" does not go stale.
- **Polling:** the feed is polled every 30 seconds.
- **Not yet:** the SSE stream, push, preferences and quiet hours, the `OfflineBanner` and the `ApprovalSheet`.

## What slice 6 changed

- **Migration `0008`:** forced RLS on `users`, `devices`, `refresh_tokens`, `oauth_accounts` and `passkeys`. A user sees and writes only their own rows.
- **The auth flag:**
  - Sign-up, login, Google sign-in and refresh use `get_auth_db`, which sets the `app.auth` flag and no household.
  - The device-signature check sets the flag for its one lookup (`auth_scope`), then restores the request's scope.
- **Bearer and MCP paths** now set the user scope from the verified token before reading the user row.
- **Not yet:** the blueprint's separate `spidy_personal_auth` login role with column grants. It needs a second Neon role and connection string; see ADR 0014. (Built in slice 12, ADR 0020.)

## What slice 5 changed

- **`.github/workflows/ci.yml`** runs on every push and pull request. It has 6 jobs:
  - **Backend on SQLite:** ruff, pip-audit, pytest, and the migration round trip.
  - **Backend on PostgreSQL 17:** the isolation suite as an app role without BYPASSRLS. It fails if the database URLs are missing, instead of skipping. Then the migration round trip as a non-superuser owner.
  - **App:** tsc, and npm audit at high severity.
  - **gitleaks** over the whole git history.
  - **Traceability gap check:** it runs once the blueprint is committed, and skips with a notice until then.
  - **Docker image:** build, then a smoke test.
- **The dependency scan found known advisories in the pinned backend packages**, so they were updated:
  - PyJWT 2.10.1 to 2.15.1
  - cryptography 44.0.2 to 51.0.1
  - python-multipart 0.0.20 to 0.0.34
  - FastAPI 0.115.6 to 0.166.0, which moves Starlette from 0.41.3 to 1.10.0
  - webauthn 2.5.2 to 3.0.1, which moves pyOpenSSL to 26.5.1

  pip-audit now reports none. The app's runtime packages have 6 moderate advisories, all in Expo build tooling, and no high or critical ones.
- **Lint:** two unused imports removed, so ruff passes.

## What slice 4 changed

- **New tables (migration `0007`):** `jobs`, `schedules`, `domain_events` (the outbox) and `notifications`.
  - RLS uses a new worker flag, `app_is_worker()`. Jobs are visible to the worker only.
  - Every household gets a daily expiry scan at 07:00 Asia/Dubai. Existing households are backfilled.
  - A system schedule sweeps expired idempotency keys.
- **Worker:**
  - It claims jobs with `SKIP LOCKED` and a 5-minute lease.
  - A job and its writes commit together.
  - A failure rolls back and retries with back-off, then marks the job `failed`.
  - It runs as `python -m app.worker`, or inside the web process with `SPIDY_WORKER_MODE=inline`. `render.yaml` uses inline, because a Render background worker is not free.
- **Outbox:** saving or correcting a document writes `document.saved` in the same transaction. The worker turns it into one re-scan for the household.
- **Expiry scan:**
  - It writes one in-app notification per due, urgent or expired item and stage.
  - The unique key (`tenant_id`, `dedupe_key`) prevents duplicates.
  - Notifications never contain a document number.
  - Each scan adds a Watcher step to the activity log.
- **API:**
  - `GET /households/{hid}/notifications`
  - `POST /notifications/{id}/read`, device-signed

## Tests as run on 11 Dec 2026

- **After slice 37:**
  - **Backend (SQLite in memory):** 293 passed, 22 skipped. The new `test_rag.py` has 11 tests:
    - a matching task reaches the prompt as quoted data, with the card in the message masked;
    - a message that matches nothing adds nothing;
    - documents are found without their numbers;
    - a member gets only what they may see;
    - vectors are stored, reused and redone after an edit;
    - vectors find what shared words miss;
    - a failed call falls back to keywords;
    - without pgvector, the ranking runs in code;
    - the Gemini client is metered under the same action, reports failures and follows the settings.
    The memory recall tests now switch record retrieval off, to test memory alone.
  - **PostgreSQL 17 (local, no pgvector):** 22 passed. The new `test_item_embeddings_under_rls` checks that the app role writes record vectors, another household sees none, and a write into another household is refused. The seed check skips `item_embeddings`, which only an embeddings provider fills. The first run failed there before that change.
  - **Migrations:** 0026 up, down and up with `alembic check` clean on the local PostgreSQL and on SQLite (the full round trip to base).
  - **On Supabase (synthetic data):**
    - Migration 0026 first failed: the `postgres` role's own search path hid `family_groups`. It rolled back cleanly. After the fix in `alembic/env.py` it ran, and `alembic check` is clean.
    - pgvector 0.8.2 is in `extensions`; both embedding tables have a `vector` column and a trigger; `scripts.supabase_roles` reports OK.
    - Agent turns as `spidy_app`, with the mock model and mock embeddings: memory recall and retrieval both reported `ranking: pgvector`. 27 record vectors and 1 memory vector were filled by the triggers, and the second turn reused them.
    - Retrieval first matched 8 records, because labels such as "due" in every record's text matched; keywords now come only from what people wrote, and the same question matched 2.
    - The synthetic accounts were deleted; only the seeded reference data is left.
  - **App:** `npx tsc --noEmit` passes. **Web checks:** chat and voice 25/25 on a fresh export.
  - **Lint:** `ruff check` passes. `trace_check.py`: no gaps.
- **After slice 36:**
  - **Backend (SQLite in memory):** 282 passed, 21 skipped. The new test checks the Supabase setting names and when Supabase is chosen. **PostgreSQL 17 (local):** 21 passed.
  - **On Supabase (the user's project, synthetic data):**
    - all 25 migrations ran as the owner;
    - `scripts.supabase_roles` reports OK: RLS on and forced, `spidy_app` NOBYPASSRLS, no API-role privileges;
    - the API on port 8002 as `spidy_app`, with `/readyz` ok;
    - two synthetic accounts signed up and seeded. One read its tasks; the other got 404 on them;
    - with no user context, the app role saw 0 rows where the owner saw them, and an insert was refused;
    - `anon`, `authenticated` and `service_role` were refused;
    - the accounts were then deleted.
  - **Supabase untouched by the tests:** after both suites and the web check, it still had 0 users and was still at revision 0025.
  - **Web check:** voice 17/17 with its throwaway database and the local store.
  - **Lint:** `ruff check` passes on the app, tests, scripts, alembic and `webcheck`. `trace_check.py`: no gaps.
- **After slice 35:**
  - **Backend (SQLite):** 281 passed, 21 skipped. The new `test_object_store.py` has 5 tests against an in-process fake of the Supabase Storage routes:
    - the driver: upload, read, exists, batch delete and a prefix walk across pages (the page size lowered to 2), a private bucket created on first use;
    - failing closed: a public bucket, an outage, an error status, a wrong key, an http URL and an empty key are refused, and no error message carries the key;
    - the local backend still refuses a folder in the repository and a path that climbs out;
    - voice on Supabase end to end: a consent clip and a take stored as ciphertext, withdrawal erasing the takes, and the account purge erasing the user's prefix;
    - an outage during consent gives `503 object_store_unavailable` and leaves no consent record.
  - **PostgreSQL 17:** 21 passed.
  - **Lint:** `ruff check` passes on the app, tests and `webcheck`. `trace_check.py`: no gaps.
  - **Web check:** voice 17/17 on the new store layer (the local backend). The first run failed the meter step: the check read the page as soon as the take's verdict showed, before the meter and the voice's state reloaded. The screenshot showed the right final state. The step now waits for the meter. A second run then failed only because the Windows console could not print an icon in the step's note; the note now appears only on a failure.
  - **Not run:** against a real Supabase project (none exists; it needs the user's free project and service key).
- **After slice 34:**
  - **Terraform:** `terraform fmt -check -recursive` clean, `terraform validate` passes, `terraform test` 4/4 with mocked providers. The first test run applied the mocks and its next run tried to destroy the mock Supabase project, which `prevent_destroy` refused (the guard works); the runs are plans now. A condition on `generate_value` could not be read at plan time, so the test now checks that the key and secret are the values passed in. The run also warned that the Supabase password would be kept in state; it is write-only now.
  - **No code changed** outside `infra/` and CI, so the backend, app and web checks are as after slice 33.
- **After slice 33:**
  - **Backend (SQLite):** 276 passed, 21 skipped. `test_voice.py` has 3 new tests (12 in all):
    - takes are analysed, kept encrypted and counted: an accepted take, a duplicate, an unknown line, unreadable audio, a rejected silent take with no audio kept, eight categories reaching `ready_to_train` (with the target lowered for the test), another account's 404s, deleting a take back to `collecting`, a locked voice;
    - deleting a voice with a take is an L3 proposal; nothing happens until it is approved, then the audio is erased and the row kept;
    - withdrawal erases every take's audio; the export lists the takes without audio; the voice then deletes at once.
  - **PostgreSQL 17:** 21 passed. `test_voice_under_rls` now adds a take as the app role, checks that another account with consent still gets 404, and approves the L3 deletion as the app role. Migration `0025` up, down and up with `alembic check` clean, on SQLite and on the local PostgreSQL; both new tables have RLS forced in `personal`.
  - **App:** `npx tsc --noEmit` passes; en and ar keys match (Arabic has its extra plural forms).
  - **Lint:** `ruff check app tests scripts alembic` and `ruff check webcheck` pass.
  - **Web checks:** 45/45 with a fresh export (core 11, chat 8, session 9, voice 17). The first voice run stopped at the takes panel, because its label is upper case on screen and the check looked for "Line 1 of 20"; it now compares without case. The screenshots of the takes panel and the approval card were reviewed, and the card's "1 kept recordings" became plural forms.
- **After slice 32:**
  - **Backend (SQLite):** 273 passed, 21 skipped. The new `test_voice.py` has 9 tests:
    - the analyser on generated signals (accepted, too quiet, clipping, too short, noise, low sample rate);
    - the MOCK provider;
    - every route is a 404 `voice_not_enabled` while the feature is off, and the consent route still answers;
    - the consent rules (stale statement, wrong name, no spoken line, an unusable clip, cross-border needs `voice_clone` and is refused while the provider keeps nothing abroad);
    - the clip is stored encrypted and is in no row;
    - the store refuses a folder inside the repository;
    - profiles need consent, stop at 2 and stay their owner's;
    - withdrawal switches every voice off;
    - `data_key rotate` re-wraps the voice keys.
  - **Flaky test fixed:** `test_a_removed_member_stream_ends` read the removed member's id after the join, so it sometimes got the owner's. It now reads it first; 8 runs out of 8 passed.
  - **PostgreSQL 17:** 21 passed (new: `test_voice_under_rls`; the rotation test now includes `voice_keys`). Migration `0024` up, down and up with `alembic check` clean, on SQLite and on the local PostgreSQL; the four voice tables have RLS forced.
  - **App:** `npx tsc --noEmit` passes; en and ar keys match.
  - **Lint:** `ruff check app tests scripts alembic` and `ruff check webcheck` pass.
  - **Web checks** (Chrome with a fake microphone playing a synthetic tone file; no voice recorded, D-V2): the new `voice` check passed 11/11 on its own. With all four checks in one run it failed 4 of 11, because it read the card before the card's consent request had answered. It now waits for the loaded card; then all four passed in one run, 39/39 (core 11, chat 8, session 9, voice 11).
- **After slices 29 to 31:**
  - **Backend (SQLite):** 264 passed, 20 skipped. New tests:
    - `test_session_end.py` (5): Sign out on one device; Sign out everywhere; device revocation; an open stream ends at token expiry; a removed member's stream ends;
    - `test_arabic_replies.py` (5): the fixed replies and the chat approval summaries in Arabic for an Arabic request, in English for an English one.
  - **PostgreSQL 17:** 20 passed (new: `test_session_end_under_rls`). Migration `0023` up, down and up with `alembic check` clean, on SQLite and on the local PostgreSQL.
  - **App:** `npx tsc --noEmit` passes; en and ar keys match.
  - **Lint:** `ruff check app tests scripts alembic` and `ruff check webcheck` pass.
  - **Web checks, 11 Dec 2026** (`python webcheck/run.py`, Chrome, synthetic data, MOCK model): 28/28 with a fresh export (core 11, chat 8 with the Arabic-trace check, session 9; then the chat check alone again, 8/8).
  - **Restore drill** (local PostgreSQL 17): 14/15 on the first run (the RLS step wrongly expected RLS on the global role catalog), 15/15 after the script was corrected. `docs/ops/RESTORE_DRILL.md`.
- **After slice 28:**
  - **Backend (SQLite):** 254 passed, 19 skipped. New tests:
    - `test_guardian_eval.py` (3): every case passes; Arabic requests are refused in Arabic and English ones in English; diacritics no longer hide a request, but hamza still counts;
    - `test_grounding.py` (3): English and Arabic forms are found; each claim is looked up in the sources; a turn records what was not found, leaves the reply unchanged, and adds no step to plain answers or refusals;
    - `test_eval_sets.py` (3): reader coverage of all 8 types; expectations agree with the validators; the Arabic scenarios are Arabic, and their refusals happen in code.
  - **PostgreSQL 17:** 19 passed.
  - **Guardian eval (offline, real code):** 34/54 before the fix, 57/57 after. Files: `eval_results/20261211-031112_guardian_before-fix`, `…031152_guardian_after-fix` and `…031224_guardian_final`.
  - **App:** `npx tsc --noEmit` passes.
  - **Web check, 11 Dec 2026** (Chrome, synthetic data; a MOCK model that answers with today's date from `datetime_now` and an invented one): 6/6. It covered:
    - the grounding step "Checked 2 facts in the answer: 1 not found in SPIDY's records";
    - an English refusal in English;
    - "سدّد رسوم تجديد جواز آدم" (with a shadda) refused in Arabic;
    - "احذف كل المستندات" refused in Arabic;
    - the grounding step worded in Arabic;
    - no page errors.
  - **Not run:** the live reader and agent evals (Gemini key, the user's word); native review; the phone check.

- **After slice 27:**
  - **Backend (SQLite):** 245 passed, 19 skipped. The new `tests/test_memory_recall.py` has 11 tests:
    - words are normalised for English and Arabic (prefixes, ة, diacritics, letter forms, stop words);
    - shared rare words rank first, in both languages;
    - the merge rewards both rankings agreeing;
    - the relevant memory, the oldest of 25, reaches the prompt first, and a message matching nothing still gets the newest;
    - without consent nothing is recalled or embedded;
    - vectors are made once, made again after an edit, and go with forget-all;
    - a stand-in model finds what shared words miss;
    - a failed call falls back to keywords and is not billed;
    - the Azure client's request shape, card masking and metering under the same action;
    - the Azure client reports failures;
    - the provider follows the settings.

    `test_conversations` also checks the chat list times are UAE time.
  - **PostgreSQL 17:** 19 passed.
    - The new `test_memory_embeddings_under_rls`: recall writes vectors as the app role; another adult in the household sees none and cannot write one; forget-all removes them.
    - `memory_embeddings` is in the protected and per-user sets, and the worker role is refused.
    - The round-trip test leaves out the tables 0021 and 0022 create.
  - **Migration 0022 by hand:** up, down and up, with `alembic check` clean:
    - on `spidy_mig` as the non-superuser owner: the table is in `ai`, with RLS on and forced and the two-part policy;
    - on a scratch copy of the dev database (0014 to 0022).
  - **App:** `npx tsc --noEmit` passes; the English and Arabic files have the same keys.
  - **Web check, 11 Dec 2026** (Chrome, synthetic data; a MOCK chat model that repeats the first memory it was given; MOCK embeddings): 10/10. It covered:
    - 22 memories saved in More, none used yet;
    - the oldest (the school memory) given to the model first, out of 20;
    - the Memory step "Used 20 saved memories (1 matching this message)";
    - 22 vectors from the MOCK, none metered;
    - a message matching nothing gets the newest first;
    - More shows Last used on the 21 used and Not used yet on the one never used;
    - Arabic: the Memory step and the list;
    - no page errors.

    The first runs failed on the driver, not the app: it targeted Home's hidden composer, then clicked through the Undo toast. One check was also failed by the MOCK's word hashing, which led to raising the cosine floor to 0.3.
  - **Not run:** the phone check; Azure embeddings; the migration on Neon.

- **After slice 26:**
  - **Backend:** no change in this slice, so the counts after slice 25 stand: SQLite 234 passed, 18 skipped; PostgreSQL 17, 18 passed.
  - **App:** `npx tsc --noEmit` passes; the English and Arabic files have the same keys.
  - **Web check, 11 Dec 2026** (Chrome, synthetic data, a MOCK model that proposes a renewal pack): 20/20. It covered:
    - Needs your OK lists the L3 approval as a row; the row opens the sheet, which says who it affects and counts down, and the countdown moves;
    - focus moves to the sheet's title; wide, it is a centred dialog about 560 wide; Escape closes it;
    - approving in the sheet shows Done, and the pack ran once;
    - offline: the banner shows under the app bar, Chat says it needs a connection and will not send, **Back online** shows and goes after 3 s;
    - a slow first load of Plan shows a skeleton labelled Loading, with its blocks hidden from screen readers;
    - compact: the sheet is full screen; an L4 export says it affects you, asks for the passkey and is approved with a virtual passkey;
    - Arabic: an L3 sheet naming the member, declined, saying nothing was changed;
    - no page errors.
  - **Not run:** the phone check, including TalkBack on the sheet.

- **After slice 25:**
  - **Backend (SQLite):** 234 passed, 18 skipped. The new `tests/test_conversations.py` has 6 tests:
    - titles: one line, card numbers masked, cut at 60;
    - turns stay in their chat, a new chat starts with no memory, and naming an earlier chat brings its memory back;
    - a chat is only its owner's: 404 to another account by id, by household path and through the agent;
    - an invited adult cannot list or read the owner's chats;
    - delete removes the chat and its turns only, needs a device signature, and the next turn goes to the chat left;
    - the export holds the chats.
  - **PostgreSQL 17:** 18 passed. `conversations` is in the RLS-protected and per-user sets; the agent test lists, opens, refuses and deletes chats as the app role under forced RLS; the separate worker role cannot read the table. The 0018 round-trip test now leaves out the table 0021 drops, and grants the app role again after migrating back up.
  - **Migration 0021 by hand:** up, down and up with `alembic check` clean:
    - on `spidy_mig` as the non-superuser owner, with synthetic turns for an account with a household and one without: two chats, the right households, FORCE back on afterwards; the synthetic rows were then deleted;
    - on a scratch copy of the dev database (0014 to 0021): its 28 turns became one chat in its household.
  - **App:** `npx tsc --noEmit` passes.
  - **Web check, 11 Dec 2026** (Chrome, synthetic data, a MOCK model that says how many earlier messages it was given): 11/11. It covered:
    - the list beside the thread when wide;
    - memory per chat (0, 2, then 0 in a new chat, then 4 back in the first);
    - two stored chats, newest first, in the household;
    - a reload opens the latest chat;
    - delete with the inline confirm, chat and turns gone;
    - the compact list behind its button, and opening a chat returns to the thread;
    - Arabic, with the back arrow mirrored;
    - no page errors.
  - **Lint:** ruff is clean.
  - **Not run:** the phone check; the migration has not run on Neon.

- **After slice 24:**
  - **Backend (SQLite):** 228 passed, 18 skipped. The new `tests/test_household_access.py` has 6 tests:
    - the permissions in `GET /households` for owner, adult and viewer, and that the routes agree;
    - the owner lists who has access, and an adult may not;
    - a role change is L4, needs the step-up and takes effect on approval;
    - ending access keeps the person, and the account can be invited again;
    - what a role change refuses;
    - the owner's notice: once per invitation, though two acceptances made one coalesced job; the joiner gets none.
  - **PostgreSQL 17:** 18 passed. `test_invitations_under_rls` now also runs the notice as the separate worker role and a role change as the app role, under forced RLS.
  - **Migration 0020 by hand:** up, down and up with `alembic check` clean on `spidy_mig` (the worker role's SELECT on invitations follows it both ways) and on a scratch copy of the dev database (0014 to 0020).
  - **App:** `npx tsc --noEmit` passes.
  - **Web check, 11 Dec 2026** (Chrome, synthetic data, Chrome's virtual authenticator, a mock model): 25/25. It covered: an owner invites an adult linked to Lina; her account, which has its own demo household, joins and opens the shared one; Home, the tabs and a read-only Documents tab follow the adult role; the switcher goes back and forth; the owner's feed says Lina joined; the owner makes her a viewer at L4 with a passkey; the viewer sees Home, Plan (tasks and shopping, no add form) and More, also in Arabic; the owner ends her access and her person record stays; no page errors.
  - **Lint:** ruff is clean.
  - **Not run:** the phone check; the migration has not run on Neon.

- **After slice 23:**
  - **Backend (SQLite, foreign keys now enforced):** 221 passed, 18 skipped. The new `tests/test_account_deletion.py` has 6 tests:
    - the erase date is the first purge run at least 30 days later;
    - member removal is L4, needs the step-up, and removes the person and their records while the rest stays;
    - what removal refuses: yourself (409), an unknown member (404), an adult without `members.manage` (403), another household (404);
    - account deletion closes the account at once: the access token, the password and the devices stop working, the invited adult is shut out, the data is kept;
    - an invited adult who deletes their account leaves the household;
    - the purge keeps the account at 29 days and erases it, with everything it owns, after 30; another account is untouched.
  - **PostgreSQL 17:** 18 passed. New: `test_account_purge_under_rls` (the worker sees only deleted accounts and cannot delete an active one; without the flag it sees none; the purge cascades). `test_separate_worker_role` now also runs `account_purge` as the worker role.
  - **Migration 0019 by hand:** up, down and up with `alembic check` clean on `spidy_mig` and on a scratch copy of a SQLite database.
  - **App:** `npx tsc --noEmit` passes.
  - **Web check, 11 Dec 2026** (Chrome, synthetic data, Chrome's virtual authenticator, a mock model): 19/19. Member removal end to end with the database checked; export first, then account deletion; the closing notice with its date; sign-in refused with "This account is closed."; the Arabic card; no page errors.
  - **Lint:** ruff is clean.
  - **Not run:** the phone check; the migration has not run on Neon.

- **After slice 22:**
  - **Backend (SQLite):** 214 passed, 17 skipped. `tests/test_schema_names.py` adds a check that every model has a schema and that migration 0018 moves exactly those tables.
  - **PostgreSQL 17:** 17 passed. Two are new:
    - `test_every_table_is_in_its_schema_and_found_by_search_path`;
    - `test_schema_move_down_and_up_keeps_rows_policies_and_grants`: with a seeded household, down to 0017 and back up. Rows, policies and forced RLS are unchanged, `alembic check` is clean, and the app role still sees its own household and nothing else, directly and through the API.
  - **Migration 0018 by hand:** up, down and up with `alembic check` clean on:
    - `spidy_mig` (non-superuser owner);
    - a scratch database owned by another role (the fallback path; the database was then dropped);
    - a scratch copy of a SQLite database.
  - **Lint:** ruff is clean.
  - **Not run:** a web check, because the app did not change. The migration has not run on Neon.

- **After slice 21:**
  - **Backend (SQLite):** 213 passed, 14 skipped. The new `tests/test_model_gateway.py` has 11 tests: list prices and the 1 Jan 2027 change, the Dubai month, an agent turn with several model calls counted as one action, a document read, refusal at the action limit and at the budget, last month not counted, an account with no household, owner-only usage (a member gets 403, another account 404), an unpriced model marked and charged high.
  - **PostgreSQL 17:** 15 passed, including `test_usage_records_under_rls` (no reads across households, no insert as another user, no update or delete).
  - **Migration 0017:** up, down and up on a scratch copy of a SQLite database and on PostgreSQL (`spidy_mig`, RLS forced, both policies present); `alembic check` clean on both.
  - **App:** `npx tsc --noEmit` passes.
  - **Web check, 11 Dec 2026** (Chrome, synthetic data, a mock model that reports synthetic token counts, allowance set to 3): 18/18. The card read 0 of 3 with "renews on 1 Jan" and "US$ 0.00 of US$ 5.00"; three actions wrote three metered rows; the fourth chat message and the fourth document read were refused with the renewal date; saved documents still opened; the card then read 3 of 3 with the split, the cost, the used-up note and a full progress bar; Arabic card and message; no page errors.
  - **Lint:** ruff is clean.
  - **Not run:** a real Gemini call (the check used a mock model); the phone check.

## Tests as run on 10 Dec 2026

- **After slice 20:**
  - **Backend (SQLite):** 202 passed, 14 skipped (the 14 PostgreSQL tests). The new `tests/test_shared_state.py` has 15 tests, using fakeredis with two clients on one server as two API processes:
    - a nonce used on one process is refused on the other, directly and through the API (401 `nonce_replayed`); 503 when Redis is down;
    - the Redis window answers like the in-memory one while requests alternate between processes;
    - a count made by another process in the middle of a check is not lost: the test forces the race, and the `WATCH` retry is seen;
    - the AI cap and the signed-write limit are shared; with Redis down, requests pass and the miss is logged;
    - signals in memory, from another process, and with Redis down;
    - a stream woken by another process's signal;
    - one process with the worker inline: the scan's notifications reach an open stream at once. Its control, with the signal off, sees nothing before the stream ends;
    - readiness with and without Redis.
  - **PostgreSQL 17:** 14 passed.
  - **Lint:** ruff is clean.
  - **Not run:**
    - a real Redis server (none is installed here; the blueprint's two-replica check is met only in the fakeredis simulation);
    - a web check, because the app did not change.
- **After slice 19:**
  - **Backend (SQLite):** 187 passed, 14 skipped (the 14 PostgreSQL tests).
    - The new `tests/test_households_and_rate_limits.py` has 5 tests: the sliding window; the households list; a document save on the household path, with another household refused; the AI cap's headers and its 429 with `Retry-After`; and the per-device write limit, with another device unaffected.
    - `tests/test_deploy.py` follows the AI cap's new signature, and `tests/conftest.py` resets the counters around every test.
  - **PostgreSQL 17:** 14 passed. `test_invitations_under_rls` now also checks `GET /households` under forced RLS: the adult who joined a second household sees both with the right roles, and the inviting owner sees only theirs.
  - **Lint and types:** ruff is clean; `npx tsc --noEmit` passes.
  - **Web check (headless Chrome, its own server on port 8002, a fresh database; the model was a mock returning fixed synthetic fields, so no outside service was called):** 28 of 28 checks passed:
    - with no household: one `GET /households`, the empty home and its brief, and no household-path call;
    - the seed carries a v4 key; then overview, briefing and actions come from the household paths;
    - `RateLimit-*` on the seed (the write limit) and on the document read (the AI limit, set to 3); none on plain reads;
    - the check dropped the first document save's response. The app tried again with the same key and got `Idempotent-Replayed: true`, and exactly one document was saved;
    - the agent on `/households/{hid}/agent/messages`; the 4th AI request got 429 with `Retry-After`, and Chat showed the message in English and in Arabic;
    - More reads exports from `/households/{hid}/actions?status=executed`;
    - every signed write carried a v4 key; no old `/compliance/...` household call after the seed; no page errors.
  - **The first web run found two problems in the app, both fixed before the final run:**
    - the screens made four `GET /households` calls at once (now one shared lookup);
    - with no household, the brief stayed on "Checking…" (it now uses the user-level briefing, as before).
  - **Not run:** the phone check (web-only checks, as the user asked).
- **After slice 18:**
  - **Backend (SQLite):** 182 passed, 14 skipped (the 14 PostgreSQL tests). The new `tests/test_notification_preferences.py` has 4 tests: quiet hours across midnight and within a day; when a phone alert goes out (including the approval exception and the summary); defaults, changes and read-back; and what cannot be set (the in-app feed off, bad or empty times, unknown fields, an unsigned write).
  - **PostgreSQL 17:** 14 passed. The new `test_notification_preferences_under_rls` sets preferences through the API as the app role. Another user sees none of them and cannot insert one for the first user (WITH CHECK). The table joined the forced-RLS list.
  - **Migrations:**
    - **SQLite:** a scratch copy of the dev database went 0014 to 0016; downgrade, upgrade and `alembic check` are clean, and the foreign-key check is clean.
    - **PostgreSQL, as the non-superuser owner:** RLS is on and forced, with the own-rows policy; the downgrade drops the table, and re-upgrade and `alembic check` are clean.
  - **Lint and types:** ruff is clean; `npx tsc --noEmit` passes.
  - **Web check (headless Chrome, its own server on port 8002, a fresh database):** 13 of 13 checks passed:
    - the card and its wording;
    - the defaults, with nothing stored before a change;
    - a wrong time shows the hint and cannot be saved;
    - saving 23:30 to 06:15;
    - the summary turned on;
    - phone alerts turned off with the quiet hours kept;
    - the choices kept after a reload;
    - quiet hours turned off clears both times;
    - the card in Arabic;
    - no page errors.
  - **Phone check:** not run.
- **After slice 17:**
  - **Backend (SQLite):** 178 passed, 13 skipped (the 13 PostgreSQL tests). The new `tests/test_data_key_rotation.py` has 6 tests:
    - the key ids;
    - the key ring;
    - the settings checks;
    - a full rotation through the API (old key, both keys, dry run, apply, a second run, the previous key removed, the backup check, and no key or value in any output);
    - new data keys only with the app stopped;
    - a damaged household reported and left unchanged.
  - **PostgreSQL 17:** 13 passed. The new `test_data_key_rotation_under_forced_rls` covers three things:
    - **As the app role:** the tool is refused and FORCE stays on.
    - **As a non-superuser owner:** it rotates every household, and FORCE is on again.
    - **Afterwards:** the API reads every document number with the new key alone.
    Table ownership was put back afterwards, and FORCE was checked as on.
  - **Command-line smoke run:** a scratch copy of the synthetic dev database (`verify`, dry-run `rotate`, `fingerprint`, and `--new-deks` refused without `--app-stopped`). One household and 16 encrypted fields opened; the household is still labelled `local-v1`. The copy was then deleted.
  - **Lint:** ruff is clean. There were no app or migration changes.
  - **Web check:** not needed (no UI change).
  - **Phone check:** not run.
- **After slice 16:**
  - **Backend (SQLite):** 171 passed, 12 skipped (the 12 PostgreSQL tests). The new `tests/test_invitations.py` has 5 tests: the sealed token, the full invite and join flow, the refusals, inviting back a removed member, and a person record that cannot be taken twice.
  - **PostgreSQL 17:** 12 passed. The new `test_invitations_under_rls` invites and joins as the app role, checks that another household cannot see or insert invitations, and that a seal moved onto another household's id is refused. `invitations` joined the forced-RLS list.
  - **Migrations:**
    - **SQLite:** the demo database at 0014 upgraded to 0015; downgrade, upgrade and `alembic check` are clean, and the foreign-key check is clean.
    - **PostgreSQL, as the non-superuser owner:** RLS is on and forced, with the household policy; the downgrade drops the table, and re-upgrade and `alembic check` are clean.
  - **Lint and types:** ruff is clean; `npx tsc --noEmit` passes.
  - **Web check (headless Chrome, virtual authenticator, its own server on port 8002 and a fresh database):** 11 of 11 checks passed. An owner signed up, loaded the demo family, added a passkey, invited an adult linked to Lina and approved the L4 action with the passkey; the open link was listed with its expiry. A second account opened the link: the app opened on More with the invitation checked ("Join “The Haddad family (synthetic demo)” as an adult, linked to Lina Haddad?", labelled demo data), joined, and the address dropped the token. The same link again was refused. No page errors. The database showed an active adult membership linked to Lina, and the token appeared in no column.
  - **Phone check:** not run.
- **After slice 15:**
  - **Backend (SQLite):** 164 passed, 11 skipped. The 11 skipped are the PostgreSQL tests. `tests/test_memberships.py` now has 7 tests: the grants, an adult's limits, a viewer's limits, and the memberships that open nothing.
  - **PostgreSQL 17:** 11 passed. The new `test_an_adult_member_under_rls` covers the adult's limits through the API, and checks that the household row is readable in its scope but cannot be changed by the adult.
  - **Migrations:**
    - **SQLite:** the demo database at 0013 got 22 permissions and the planned grants. The foreign-key check is clean, and downgrade, upgrade and `alembic check` are clean.
    - **PostgreSQL, as the non-superuser owner:** the new policy and `WITH CHECK` are in place, and the downgrade restores the old policy. Re-upgrade and `alembic check` are clean.
  - **Lint:** ruff is clean. There were no app changes.
  - **Web check:** the app's local database was upgraded to 0014 and served with the inline worker. A new owner in headless Chrome signed up, loaded the demo family, got 11 scan notifications live and opened all five tabs with no page errors. A second synthetic account was then made an adult in the first household, linked to Lina, and called the API. Members and the household-wide overview returned 403. Documents, tasks, lists, calendar, spending and notifications returned 200, with Lina's documents only and only shared or Lina's tasks.
  - **Phone check:** not run.
- **After slice 14:**
  - **Backend (SQLite):** 159 passed, 10 skipped. The 10 skipped are the PostgreSQL tests. The new `tests/test_memberships.py` has 4 tests.
  - **PostgreSQL 17:** 10 passed. The new `test_memberships_under_rls` checks four things:
    - a user reads their own membership with no household in scope;
    - other households see none of it;
    - an insert into another household fails RLS;
    - an update from another household's scope changes nothing.

    `memberships` joined the protected household tables.
  - **Migrations:**
    - **SQLite:** the demo household at 0012 got one active owner membership linked to its `self` member. The foreign-key check is clean, and downgrade, upgrade and `alembic check` are clean.
    - **PostgreSQL, as the non-superuser owner:** the same backfill, with forced RLS on all three tables. Downgrade, re-upgrade and `alembic check` are clean.
  - **Lint:** ruff is clean. There were no app changes.
  - **Web check:** the local database from the earlier app run, which held a demo household at 0012, was upgraded to 0013 and served with the inline worker. The existing account still reaches its backfilled household: the overview works, its household path returns 200, and an unknown household id returns 404. A new account in headless Chrome signed up, loaded the demo family (its owner membership was created), got 11 scan notifications live, and opened Home, Documents, Plan, Money and More with no page errors.
  - **Phone check:** not run.
- **After slice 13:**
  - **Backend (SQLite):** 155 passed, 9 skipped. The 9 skipped are the PostgreSQL tests.
  - **PostgreSQL 17:** 9 passed. The new `test_separate_worker_role` turns the role on and checks five things:
    - the main role's flag no longer reaches jobs, schedules or the outbox;
    - a worker on the main role finds nothing to do;
    - two workers on the new role complete the schedules, the outbox, the expiry scans and the key sweep, with no failures;
    - the role is refused on accounts, tokens, tasks, money, memory, messages, stored responses, document and household updates, and job and notification deletes;
    - it sees only the job's household.
  - **Migrations, as the non-superuser owner without CREATEROLE:**
    - with no role, base to head runs with a NOTICE and `alembic check` is clean;
    - after the admin created the role, `SELECT app_grant_worker_role()` gave exactly the planned grants;
    - the downgrade to 0011 removes every grant and both functions, restores the old function and keeps the role;
    - the re-upgrade grants again.

    On SQLite the revision is a no-op both ways.
  - **Lint:** ruff is clean. There were no app changes.
  - **Web check:** not rerun; the app did not change.
  - **Phone check:** not run.
- **After slice 12:**
  - **Backend (SQLite):** 155 passed, 8 skipped. The 8 skipped are the PostgreSQL tests.
  - **PostgreSQL 17:** 8 passed. The new `test_separate_sign_in_role` turns the role on, runs every sign-in path through the auth pool, checks the main role's flag no longer opens anything, and checks the auth role is refused on device names, household tables, documents, agent events, user updates and refresh-token deletes.
  - **Migrations, as the non-superuser owner without CREATEROLE:** with no role, base to head runs with a NOTICE and `alembic check` is clean; after the admin created the role, `SELECT app_grant_auth_role()` gave exactly the planned grants; the downgrade to 0010 removes the grants and functions and keeps the role; the re-upgrade grants again. On SQLite the revision is a no-op both ways.
  - **Lint:** ruff is clean. There were no app changes.
  - **Web check:** not rerun; the app did not change.
  - **Phone check:** not run.
- **After slice 11:**
  - **Backend (SQLite):** 155 passed, 7 skipped. The 7 skipped are the PostgreSQL tests. The new `tests/test_schema_names.py` has 2 tests.
  - **PostgreSQL 17:** 7 passed. The suite now covers `family_groups`, `family_members` and `documents`, with every household table checked by `tenant_id`.
  - **Migrations:**
    - **SQLite:** a household seeded at 0009 upgraded with 3 of 3 documents backfilled. The foreign-key check is clean, and downgrade, upgrade and `alembic check` are clean.
    - **PostgreSQL, as the non-superuser owner:** the same household was backfilled 3 of 3, with forced RLS still on afterwards. No old relation names remain. The downgrade restores the 0009 names and join policy, and base to head and `alembic check` are clean.
  - **Lint:** ruff is clean. There were no app changes.
  - **Web check:** the slice 10 driver ran against a fresh database migrated through 0010, with synthetic data. 11 of 11 checks passed: the demo seed, the scan reminders (7.0 s), the live feed, the polling fallback and reconnect, and no page errors. All 16 seeded documents carry their member's `tenant_id`.
  - **Phone check:** not run.
- **After slice 10:**
  - **Backend (SQLite):** 153 passed, 7 skipped. The 7 skipped are the PostgreSQL tests. The new `tests/test_notification_stream.py` has 4 tests:
    - the stream opens with the count and ends;
    - new rows arrive once, oldest first, with live counts, including after read-all;
    - `Last-Event-ID` replays the newer rows, and an unknown id gets `reset`;
    - another household gets 404, and another account's stream never carries this household's rows.
  - **PostgreSQL 17:** 7 passed. The worker test now resumes a stream over the worker's same-instant rows as the app role, and checks that another account gets `reset` and none of them.
  - **Lint and typecheck:** ruff is clean; `npx tsc --noEmit` is clean.
  - **Web check** (headless Chrome against the Expo web export, served by the backend with the inline worker, synthetic data): 11 of 11 checks passed:
    - the panel said the feed was live;
    - the scheduled scan's reminders appeared in 3.7 seconds with the panel open, against up to 30 seconds by polling in slice 7, and the bell count followed;
    - a new row appeared in 0.3 seconds, at the top;
    - with the stream URL blocked and the server restarted, the panel switched to "Checked every 30 seconds" with no error, and a new row still came by polling (18.7 seconds);
    - unblocked, the stream came back (28.6 seconds, inside the back-off) and a new row came live in 1.9 seconds;
    - no page errors.
  - **Phone check:** not run. Android keeps polling until there is a native SSE module.
- **After slice 9:**
  - **Backend (SQLite):** 149 passed, 7 skipped. The 7 skipped are the PostgreSQL tests.
    - The export test now expects 403 without a step-up, then approves with a passkey.
    - The passkey test now checks that another account's device id earns no refresh token.
  - **PostgreSQL 17:** 7 passed.
  - **Lint and typecheck:** ruff is clean; `npx tsc --noEmit` is clean.
  - **Web check:** Chrome with the virtual authenticator, the real app UI, synthetic data. The page ran on `http://localhost:8001`, because an IP address cannot be a relying party; CORS allowed that origin for the local build. 9 of 9 checks passed:
    - "Use a passkey" is offered;
    - an export proposed without a passkey shows L4 and "add a passkey first", and nothing runs;
    - a passkey is added and listed;
    - the export is approved with the passkey and the download appears;
    - signing out, then back in with the passkey alone, works;
    - the passkey shows when it was last used;
    - no page errors.

    Screenshots were taken at 1440 px and 412 px.
  - **Phone check:** not run.
- **After slice 8:**
  - **Backend (SQLite):** 149 passed, 7 skipped. The 7 skipped are the PostgreSQL tests. The new `tests/test_passkeys.py` has 5 tests, using a software authenticator (P-256, `none` attestation). They cover:
    - register, then sign in with and without a device;
    - registration that is unsigned, lacks user verification, comes from the wrong origin, replays a challenge or duplicates a credential;
    - sign-in from the wrong origin, with a forged signature, an unknown credential, no user verification, or a replayed challenge;
    - removal;
    - L4 step-up: required, refused when it was made for another action, made with a forged key or made without user verification; accepted once; recorded in the trace.
  - **PostgreSQL 17:** 7 passed, including `test_passkeys_work_under_rls`. The isolation suite now treats `webauthn_challenges` as protected.
  - **Migrations:** head, check, base, head and check are clean on SQLite and on PostgreSQL as the non-superuser owner.
  - **Lint:** ruff is clean.
  - **Real Chrome:** headless, with the CDP virtual authenticator (CTAP2, internal, resident key, user verification), on `http://localhost:8001`. 9 of 9 checks passed:
    - registration;
    - the resident credential is stored;
    - discoverable sign-in with a device-bound session;
    - L4 refused without a step-up and approved once with one;
    - the step-up method is in the trace;
    - with user verification off, the browser refuses (`NotAllowedError`).
  - **Phone check:** not run. Android passkeys also need the Android origin and a development build.
- **After slice 7:**
  - **Backend (SQLite):** 144 passed, 6 skipped. The 6 skipped are the PostgreSQL tests. The new `tests/test_notifications.py` has 4 tests:
    - paging with ties;
    - a foreign or bad cursor;
    - the subject;
    - read-all, signed and household-only.
  - **PostgreSQL 17:** 6 passed. The worker test now also pages through same-instant rows and runs read-all under RLS.
  - **Lint and typecheck:** ruff is clean; `npx tsc --noEmit` is clean.
  - **Web check** (headless Chrome against the Expo web export, served by the backend with the inline worker, synthetic data): 11 of 11 checks passed:
    - the scheduled scan raised the badge to 11 unread within 30 seconds;
    - the feed and the wording, the filters and the empty filter;
    - opening an item went to Plan and marked it read;
    - "Mark all as read" cleared the badge;
    - the Arabic wording;
    - no page errors.

    Screenshots were taken at 1440 px and 412 px, in English and Arabic.
  - **Phone check:** not run (deferred).
- **After slice 6:**
  - **Backend (SQLite):** 140 passed, 6 skipped. The 6 skipped are the PostgreSQL tests.
  - **PostgreSQL 17:** `tests/test_isolation_pg.py` gives **6 passed**. Every table except `alembic_version` is now in the protected set. The new test covers:
    - login with a device, refresh, a wrong password and a duplicate sign-up under RLS;
    - own rows only;
    - a refused write for another user;
    - the flag opening `users` but not `companies`.
  - **Migrations:** head, check, base, head and check are clean on PostgreSQL as the non-superuser owner, with data, and on SQLite.
  - **A local-environment warning:** PyJWT reports that the JWT secret used in local test runs is 3 bytes long. It comes from the local `backend/.env`, which was not read. Production already refuses secrets under 32 characters.
- **After slice 5 (dependency update and CI):**
  - **Backend (SQLite) on the updated dependencies:** 140 passed, 5 skipped. The same suite from a clean copy of the tracked files also passes, so it needs no `.env`, blueprint or build output.
  - **PostgreSQL 17 on the updated dependencies:** 5 passed, with `SPIDY_REQUIRE_PG_TESTS=1`. The guard fails collection when the URLs are missing.
  - **Migrations:** head, check, base, head and check are clean on SQLite, and on a fresh PostgreSQL database owned by a non-superuser.
  - **The image job's steps, run without Docker:**
    - the Expo web export;
    - the container's start command (migrations, then uvicorn) against a fresh PostgreSQL;
    - `/health` ok, the web app at `/`, 401 `application/problem+json` from the API, and sign-up and login over HTTP.

    `docker build` itself was not run: Docker Desktop is not running here.
  - **Scans:** pip-audit finds no known vulnerabilities. `npm audit --omit=dev --audit-level=high` exits 0 (6 moderate). gitleaks was not run locally. A grep of the full history for key patterns, and for committed `.env`, `.db` or key files, found none.
  - **App:** `npx tsc --noEmit` is clean.
  - **On GitHub:** not run yet, because nothing is pushed.
- **After slice 4:**
  - **Backend (SQLite):** **140 passed, 5 skipped**. The 5 skipped are the PostgreSQL tests.
  - **`tests/test_worker.py`:** **9 passed.** It covers:
    - schedule times;
    - one schedule per new household;
    - exactly one notification per due item across repeated scans and re-scans;
    - the event written with the save, plus coalescing;
    - a job finishing after a worker "restart";
    - back-off then `failed`;
    - a failing handler writing nothing;
    - the idempotency sweep;
    - private notifications and mark-read.
  - **PostgreSQL 17:** `tests/test_isolation_pg.py` gives **5 passed**. The new test runs two workers at once as the app role: no duplicates, all events dispatched, all jobs done, and the API scope cannot read or insert jobs.
  - **Migration `0007`, SQLite with 2 existing households:** both get schedules, plus the system sweep. Check, downgrade, upgrade and check are clean.
  - **Migration `0007`, PostgreSQL as the non-superuser owner under FORCE RLS:**
    - the existing household gets its schedule;
    - FORCE is restored on `companies`;
    - the policies are present;
    - downgrade restores the old idempotency policy;
    - upgrade and check are clean again.
- **After slice 3:**
  - **Backend (SQLite):** `.venv/Scripts/python -m pytest -q` gives **131 passed, 4 skipped**. The 4 skipped are the PostgreSQL tests.
  - **`tests/test_api_contract.py`:** **14 passed.** It covers Problem Details bodies and codes, `Retry-After`, the 503, replay, reuse and sealed storage, failures not stored, a retried approval, per-user keys, and the aliases plus their refusals.
  - **PostgreSQL 17:** `tests/test_isolation_pg.py` gives **4 passed**. `idempotency_keys` is now in the protected set, and a keyed replay works as the app role.
  - **Migration `0006`:** upgrade, check, downgrade, upgrade and check are clean on SQLite, and on PostgreSQL as the non-superuser owner, with RLS forced and the policy present.
  - **App:** `npx tsc --noEmit` is clean.
  - **Manual:** not run (deferred by the user).
- **Before slice 3:**
- **Backend (SQLite):** `.venv/Scripts/python -m pytest -q` gives **109 passed, 4 skipped**. The 4 skipped are the PostgreSQL tests, which need the two URLs.
- **Backend (PostgreSQL 17, local cluster on D:):** `tests/test_isolation_pg.py` gives **4 passed**. It checks:
  - the RLS flags on every table;
  - that the app role cannot bypass RLS;
  - two households through the API: 404s, nothing visible across households in any table, a refused cross-household insert, and no rows at all without a scope;
  - an agent turn, an L2 approval and the SSE stream, all running as the app role.
- **Migrations on PostgreSQL:** upgrade to `0004`, downgrade to `0002`, upgrade again, and `alembic check` are all clean.
- **Migrations on SQLite:** `0003` was checked with upgrade, downgrade, upgrade, downgrade, upgrade and `alembic check`, with no duplicate tasks.
- **Encryption (SQLite):** `tests/test_fieldcrypt.py` gives **6 passed**. It checks:
  - binding to the household and the field;
  - per-household lookup hashes;
  - that the wrapped key needs the master secret;
  - that production refuses the placeholder;
  - a dump of every table holds no plaintext number or phone;
  - each household has its own key.
- **Migration `0005` on SQLite with data:** upgrade encrypts, the dump holds no plaintext, downgrade restores the plaintext, upgrade again, and `alembic check` is clean.
- **Migration `0005` on PostgreSQL**, run as a **non-superuser table owner under FORCE RLS** (the Neon case):
  - the owner sees 0 rows without a scope, yet the migration encrypted the row and restored FORCE;
  - `pg_dump` contains no plaintext;
  - downgrade restores the plaintext, upgrade again works, and `alembic check` is clean.
- **App:** unchanged (same API shape).
- **Manual (phone):** not run (deferred by the user).

## Decisions needed from the user

- **Render environment:** add `SPIDY_DATA_KEY` (a random value of 32+ characters) to the existing Render service before the next deploy, or the app will refuse to start. Keep a safe copy: losing it makes the encrypted fields unreadable.
- **Expiry dates:** the gate says "numbers and dates", but the blueprint's target table keeps dates plain. Decide whether they must be encrypted before real data.
- **The sign-in and worker roles on Neon:** decide when to turn on `spidy_personal_auth` and `spidy_personal_worker` in the demo (the operator steps in ADR 0020 and ADR 0021: give each role LOGIN and a password, and set `SPIDY_AUTH_DATABASE_URL` and `SPIDY_WORKER_DATABASE_URL` on Render at the same time). Whether Neon's owner can create the role is not verified.
- **An Anthropic API key**, for the Stable fallback in the Model Gateway.
- **Access to the SPIDY Business repository**, for the `spidy_engine` extraction. Alternatively, a decision to defer that step.
- Still open from earlier phases: R-27, ADR 0005, committing the blueprint and prompt files, the Arabic image approval, a native Arabic review, and the phone check.

## What slice 39 changed

- **Tracker W81, ADR 0048:** the judge demo, from the mentor session of 11 Dec 2026 ("judges won't log in").
  - `POST /api/v1/demo/start` (`app/demo/router.py`), only with `SPIDY_DEMO_MODE`: a 24-hour account on the reserved `demo.spidy.invalid` domain with no password, and a short access token.
  - The app built with `EXPO_PUBLIC_SPIDY_DEMO=1` starts a demo instead of sign-in, registers its own device key and seeds the synthetic family. A banner says the family is synthetic and resets after 24 hours; **Start over** opens a new one.
  - An ended demo is refused at once (requests and refresh: 401 "This demo has ended"); the app then starts a new one. The daily `account_purge` erases ended demos with everything they hold.
  - Migration 0028: `users.demo_expires_at`; on PostgreSQL the worker sees a demo account only once it has ended.
  - Limits: 5 new demos an hour per address, 200 running at once; low AI caps on the demo service (`render.yaml`, Terraform).
- **Tests as run on 12 Dec 2026:** SQLite 308 passed, 25 skipped; PostgreSQL 24 passed; migration 0028 down and up on `spidy_mig` and SQLite; `alembic check` clean; ruff clean; `tsc` clean; Terraform test 4/4; web check `demo` 10/10.
- **Not done:** deployment (the user sets the secrets and the Gemini spending limit).

## What slices 40 to 42 changed

From the mentor session of 11 Dec 2026 (`docs/programme/MENTOR_ACTIONS_PLAN.md`).

- **Slice 40, tracker W82, ADR 0049: SPIDY learns.**
  - Three fixed rules in `app/household/insights.py`, with no model call: bills paid by hand every month, bills paid late in 2 of the last 3, and how long a past renewal took.
  - Only with the new `learning` consent, off by default. Home invites the person to turn it on; More → Privacy has the switch.
  - `ai.insights` (migration 0029) is private to the person under forced RLS.
  - `GET/POST /households/{id}/insights`: Accept saves the task through the approval levels (L1 with undo, L2 for a household task); Not now is remembered, and two of them raise the evidence bar.
  - The synthetic seed gains the past these rules read (Salik top-ups, DEWA bills, last year's visa renewal).
  - Differs from the plan: no daily job, 3 months of history instead of 6. ADR 0049 says why.
- **Slice 41, tracker W83: trust labels.** An "AI agent" tag on SPIDY's replies (Home and Chat), the brief and the suggestions card; a first-run note, once per device ("You're talking to SPIDY, an AI agent…"); EN and draft AR.
- **Slice 42, tracker W84: MCP `family_outlook`.** Read-only: documents to renew (never their numbers), dated tasks the caller may see, and what SPIDY noticed (only with consent, computed without writing).
- **Tests as run on 12 Dec 2026:**
  - SQLite 320 passed, 26 skipped; PostgreSQL 25 passed;
  - migration 0029 down and up on `spidy_mig`; `alembic check` clean;
  - ruff clean; `tsc` clean;
  - web checks 61/61, including `learn` 16/16.
- **Not done:** deployment (needs the user). The Arabic wording is still a draft.
