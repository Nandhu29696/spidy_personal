# SPIDY Personal: architecture as built

- **Date:** 11 Dec 2026
- **Branch:** `phase-1-foundation`, through slice 31. Nothing is pushed or deployed from this branch.
- **Scope:** what is in the code today, after Phase 2 (personal MVP) and slices 1 to 31 of Phases 1 and 2. The Phase 0 competition design stays in [ARCHITECTURE.md](ARCHITECTURE.md) and on the `phase-0-competition` branch.
- **Sources:** the ADRs in `docs/decisions/` (indexed in [TECHNICAL_DECISIONS.md](TECHNICAL_DECISIONS.md)), [TRACEABILITY.md](TRACEABILITY.md) and `docs/gap-reports/phase-1.md`.

Status words: **Built** means it is in the code and covered by tests. **Partly built** means part of it is built and the rest is listed. **Not built** means only planned.

All demo data is **synthetic** (the Haddad family). SPIDY never pays, submits or sends anything on its own.

## 1. What SPIDY Personal does

SPIDY Personal is an AI agent for a family in the UAE. It keeps each family member's documents and works out the order of renewals: health insurance and passport before the visa, the sponsor's visa before the dependants' visas, car insurance before car registration. It also keeps the household's tasks, shopping, calendar, spending and memories. Every action that touches other people, deletes data or opens family records waits for an approval signed on the person's own device.

## 2. System diagram

```
  Web app (Expo / React Native web)        Android app (Expo, same code)       MCP client
            │ device-signed HTTPS, Idempotency-Key                                  │ MCP token
            └──────────────────────┬─────────────────────────────────────────────────┤ propose-only
                                   ▼                                                  ▼
                  FastAPI  /api/v1   (+ /health, /readyz)                         /mcp (JSON-RPC)
                                   │
         Rate limits (per user, per device) · Problem Details errors · RateLimit headers
                                   │
         Guardian (code, no model): refuses pay / submit / mass delete, English and Arabic
                                   │
         Agent loop: Model Gateway (metering, monthly allowance) → Gemini, fallback model
           ├─ Listener: the chat thread and recalled memories (keywords + vectors)
           ├─ Planner:  renewal plan, tasks, shopping, calendar, money (read tools)
           ├─ Reader:   document scan (Gemini vision, then checks in code)
           ├─ Doer / Memory: write tools at L1 to L3
           └─ Guardian: grounding check on the reply (measures, does not block)
                                   │
         Approval gate: PendingAction (payload hash, TTL, runs once, L2 to L4)
           L4 adds a passkey step-up (WebAuthn)
                                   │
         PostgreSQL (Supabase locally, Neon on Render) with forced row-level security · schemas core / ai / personal
         Jobs, schedules, transactional outbox · worker (inline on Render)
         Optional: outbox → Kafka → notifications service (ADR 0047, off by default)
         Notification feed, live over SSE · shared state in memory or Redis
```

## 3. Components

### 3.1 App (`app/`)

- **One Expo React Native codebase** for web and Android. Screens are in `app/src/screens/`: Home (the command bar, in `app/src/home/`), Chat, Vault (documents), Plan (tasks and calendar), Money, More (household, privacy, memories, devices, AI use), Notifications and Notification settings.
- **English and Arabic** (`app/src/i18n/en.json` and `ar.json`, with plural forms), right-to-left layout for Arabic. The Arabic wording has not had a native review (W53).
- **Device key and signing** (`app/src/lib/keys.ts`, `client.ts`): on web a non-extractable WebCrypto P-256 key in IndexedDB. On Android the interim key is `@noble/curves` in `expo-secure-store`, **not hardware-backed**; the Android Keystore is not built (W48).
- **Passkeys** on web (`app/src/lib/passkey.ts`) for sign-in and the L4 step-up (ADR 0016, 0017). Native passkeys on Android are not built.
- **Writes** carry an `Idempotency-Key` and use the household paths; the app reads the `RateLimit` headers (ADR 0028).
- **States:** skeletons while loading, an offline banner, and the full-screen ApprovalSheet (ADR 0035). There is no offline cache on the device.
- **Trace:** each turn's steps are shown, worded on the device (`app/src/ui/trace.tsx`).

### 3.2 Backend (`backend/app/`)

| Package | What it holds |
|---|---|
| `api/v1.py` | The `/api/v1` router: auth, passkeys, devices, agent, conversations, actions, compliance, household, aliases, invitations, notifications, notification preferences |
| `auth/` | Password sign-in (Argon2id), JWT access and refresh tokens, sign-out cut-offs checked on every request (ADR 0038), Google OAuth (optional), passkeys, device-key checks |
| `agent/` | The agent loop (`service.py`), stored conversations, memory recall (`recall.py`), retrieval over household records (`rag.py`) and pgvector ranking (`vectors.py`, ADR 0046), the grounding check (`grounding.py`), SPIDY's own sentences in Arabic (`arabic.py`, ADR 0039) |
| `compliance/` | The Guardian (`guard.py`), the household planner and rules, the document reader, `.ics` calendar files |
| `tools/` | The 23 tools, each with a risk level and an agent (section 4) |
| `actions/` | Pending actions: approve, reject, run once |
| `household/` | Members, documents, roles and permissions, invitations, member removal and account deletion, the household switcher |
| `notifications/` | The feed, SSE, preferences and quiet hours |
| `providers/` | Gemini, the Model Gateway (metering, prices, allowance), embeddings (Gemini and Azure OpenAI clients, off by default, and a MOCK) |
| `security/` | Request signing, nonce cache, field encryption (`fieldcrypt.py`), integrity verifier |
| `core/` | Settings, Problem Details, idempotency, rate limits, outbox, the event bus (`bus.py`: Kafka or an in-process stand-in, ADR 0047), object store, shared state, UAE time |
| `db/` | Models, sessions, tenancy context for RLS, schema names |
| `worker/` | Job runner, cron schedules, handlers (daily expiry scan, purges); with the Kafka bus on, it relays the outbox to Kafka |
| `services/` | The notifications service (`python -m app.services.notifications`): consumes Kafka and acts on each event once (ADR 0047) |
| `ops/` | `data_key.py`: back up, check and rotate `SPIDY_DATA_KEY` (household and voice data keys) |
| `voice/` | Personal voice V1 and V2 (ADR 0041, ADR 0042): consent, voices, takes with quality reports and progress, `VoiceCloneProvider` with a MOCK, the WAV quality analyser, `LocalEncryptedStore`, the L3 `voice_profile_delete` tool. Off unless `SPIDY_VOICE_ENABLED` is set |
| `mcp/` | The MCP server, propose-only |

### 3.3 Data

- **PostgreSQL** only (ADR 0045): Neon for the Render demo; Supabase (Seoul, `ap-northeast-2`) for local development, where the app connects as `spidy_app` (no RLS bypass) and Supabase's API roles hold no privilege on SPIDY's tables. The app refuses SQLite; only the tests' in-memory database and the web checks' throwaway file still use it.
- **25 Alembic migrations** (`backend/alembic/versions/0001` to `0025`). The container runs `alembic upgrade head` at start.
- **Schemas** (ADR 0031): `core` (users, devices, passkeys, memberships, roles, invitations, consents, notifications, usage records, jobs and the outbox), `ai` (conversations and messages, the trace, pending actions, memories and their embeddings), `personal` (family groups and members, documents, tasks, calendar, expenses, budgets, shopping). Tables are found through the database's `search_path`.
- **Row-level security, forced** (ADR 0009, 0014): every request sets the user and tenant with `set_context`; policies use `app_current_user()` and `app_current_tenant()`; with no context, nothing is visible (fail closed). The app connects as a role without `BYPASSRLS`. Optional separate roles exist for sign-in (`spidy_personal_auth`, ADR 0020) and the worker (`spidy_personal_worker`, ADR 0021); they are not turned on in Render yet.
- **Households are tenants** (`tenant_id`, ADR 0019), reached through memberships with roles and permissions (ADR 0022, 0023).
- **Field encryption** (ADR 0010): document numbers and member phones are envelope-encrypted (a data key per household, wrapped by `SPIDY_DATA_KEY`). Expiry dates are stored plain (decision W57 pending). The master key is a Render secret, not a key vault.
- **Scans are not stored.** Images go to Gemini for reading and are dropped.
- **Card numbers are masked** before logging, storage or the model.

## 4. Agents, tools and approval levels

**Levels.** L0 reads. L1 is saved at once for the user's own items, with an undo for 24 hours. L2 touches another family member and needs one device-signed tap. L3 needs a device-signed approval. L4 needs the approval plus a passkey step-up. Approvals are bound to a hash of the payload, expire, run once and refuse a changed payload.

| Tool | Level | Agent | Model can call it |
|---|---|---|---|
| `datetime_now` | 0 | — | yes |
| `compliance_overview`, `renewal_plan` | 0 | planner | yes |
| `task_list`, `shopping_list`, `calendar_list`, `finance_summary` | 0 | planner | yes |
| `task_create` | 1, or 2 for another member | doer | yes |
| `task_complete`, `calendar_add`, `expense_add`, `reminder_create` | 1 | doer | yes |
| `memory_save` | 1 | memory | yes |
| `shopping_add` | 2 | doer | yes |
| `prepare_renewal_pack`, `reminder_delete` | 3 | doer | yes |
| `document_delete` | 3 | doer | no (app only) |
| `memory_forget_all` | 3 | memory | no (app only) |
| `data_export`, `household_invite`, `member_remove`, `household_access`, `account_delete` | 4 | guardian | no (app only) |

A reminder is a task with an alarm (ADR 0008).

**A turn, step by step.**
1. The Guardian checks the request in code, before any model call. It refuses payments, government submissions and mass deletes in English and Arabic, and replies in the request's language (ADR 0037).
2. The rate limit and the monthly AI allowance are checked (ADR 0030).
3. The Listener loads the chat thread (ADR 0034) and, with memory consent, the most relevant memories: keyword ranking and vector ranking merged by reciprocal rank fusion, at most 20 memories and 4,000 characters (ADR 0036). Then the household's tasks, events and documents that the reader may see and that match the message, at most 8 (ADR 0046). Vectors are ranked by pgvector where the database has it.
4. The model (Gemini `gemini-3.5-flash-lite`, fallback `gemini-3-flash-preview`) calls tools through the Model Gateway, which records tokens and cost per call.
5. Writes at L2 and above become pending actions; nothing runs until approved.
6. The grounding check lists the dates, amounts, day counts and percentages in the reply and records which are not in the turn's tool results or memories. It does not change or block the reply (DIS-17).
7. Every step is written to the trace and shown in the app.

## 5. Background work and notifications

- **Jobs, schedules and a transactional outbox** (ADR 0012). The worker runs the daily expiry scan and the 30-day purge of deleted accounts (ADR 0032). On Render it runs inside the web service (`SPIDY_WORKER_MODE=inline`), because a separate worker is not free; a free service sleeps when idle, so due jobs run when it wakes.
- **Notification feed** (ADR 0015), live over Server-Sent Events (ADR 0018), with preferences and quiet hours (ADR 0027). An open stream checks the session and household access on every look, and ends on sign-out, device revocation, account closure, removal or token expiry (ADR 0038). Push delivery to phones is not built (W51).
- **Event bus** (ADR 0047): with `SPIDY_EVENT_BUS=kafka`, the worker relays outbox events to Kafka once acknowledged, and the notifications service runs the subscribers, recording each event in `core.consumed_events` so it is acted on once. If Kafka is down, events wait in the outbox. Off by default.
- **Shared state** (ADR 0029): device nonces, rate-limit counters and live-feed signals live in process memory (right for one instance) or in Redis (`SPIDY_STATE_BACKEND=redis`). Redis is tested with fakeredis only; no Redis is provisioned (W74).

## 6. Deployment shape

- **One Docker image** (`Dockerfile`): the Expo web export is served by FastAPI at `/`, on the same origin as the API at `/api/v1`. One process.
- **Render free plan** (`render.yaml`, `autoDeploy: false`) with a **Neon** PostgreSQL database. The user decided on 10 Dec 2026 to stay on Render and Neon, so the blueprint's "before any real user data" gate stays open and only synthetic data is allowed.
- **CI** (`.github/workflows/`, ADR 0013): lint, dependency scan, tests on SQLite and on PostgreSQL 17, migration round trips, the browser checks in `webcheck/` (ADR 0040), a secret scan of the whole history (gitleaks). It has never run, because nothing has been pushed.
- **Object storage** (`app/core/objects.py`, ADR 0044): encrypted objects in a local folder or a private Supabase Storage bucket; sealed before upload, so the store holds ciphertext only. The Supabase driver is tested against a fake, and was run against the user's Supabase project with a synthetic object (ADR 0045).
- **Separate services, locally** (ADR 0047): with `SPIDY_EVENT_BUS=kafka`, `backend/scripts/run_services.py` runs the API, the worker and the notifications service as three processes, with Kafka 4.4 (KRaft, one node) on D:. Render stays one process on the outbox: separate services and hosted Kafka are not free.
- **Terraform** (`infra/terraform/`, ADR 0043): the Render service, the Neon project and an optional Supabase storage project as code. Written and tested offline with mocked providers; never applied.

Details are in [SPIDY_DEPLOYMENT_GUIDE.md](SPIDY_DEPLOYMENT_GUIDE.md).

## 7. Built, partly built, not built

| Area | State | Notes |
|---|---|---|
| Household planner, 8 document types, gates, sponsor link | Built | Rules are SPIDY's planning policy, not official rules |
| Agent loop, Guardian, Planner, Reader, Doer, Memory | Built | |
| Guardian in Arabic | Built | The case set is a draft by Claude, not native-reviewed (DIS-16) |
| SPIDY's own sentences in Arabic (fixed replies, chat approval summaries, trace steps) | Built | Draft Arabic (ADR 0039) |
| Sign-out that reaches the server; Sign out everywhere | Built | ADR 0038 |
| Personal voice V1 and V2: consent, voices, takes with quality reports, the progress meter, encrypted store | Built, off by default | Fake provider only; synthetic audio only until the data gate (D-V2); V3 to V8 not built (ADR 0041, ADR 0042) |
| Grounding check | Built (measures only) | DIS-17 |
| Approvals L0 to L4, passkey step-up | Built (web) | Android biometrics and Keystore not built (W48) |
| RLS on PostgreSQL, separate roles | Built | Roles not turned on in Render (W58) |
| Field encryption, key backup and rotation | Built | The Render key backup is the user's step (W73) |
| Households, roles, invitations, removal, deletion, export | Built | |
| Stored conversations, memory recall | Built | |
| Embeddings, retrieval, pgvector | Built, embeddings off by default | pgvector ranks memories and records on Supabase, in code elsewhere; no ANN index (DIS-15). The Gemini and Azure clients have never been called live (ADR 0046) |
| Event bus with Kafka, separate services | Built locally, off by default | Checked live with a local Kafka; Render and CI on the outbox (DIS-24, ADR 0047) |
| Model Gateway metering and allowance | Built | Prices are list prices (Assumptions); no fallback provider beyond Gemini (W45) |
| Shared state in Redis | Built, not provisioned | W74 |
| Notification feed, SSE, preferences | Built | Push delivery not built (W51) |
| Web app, English and Arabic | Built | Checked in Chrome each slice |
| Android app | Builds from this code | Not checked on a phone in this run (W42) |
| Personal voice cloning (training, speaking) | Not built | V3 onwards in `docs/voice/` need a provider account (ADR 0025, W72) |
| Speech-to-text, calendar sync, blob storage | Not built | W49, W50, W52 |
| Government, bank or insurer integrations | Not built | None claimed |
