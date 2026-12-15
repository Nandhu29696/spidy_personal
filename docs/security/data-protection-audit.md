# Data protection audit (15 December 2026)

**Verdict: SPIDY Personal is not ready for real family data.** Document numbers, phone numbers and voice
clips are encrypted. Almost all other family text is plaintext in the database, and five defects need
fixing before any encryption is extended.

- **Scope:** branch `security/post-demo-data-protection`, from `main` at `1912319`. Every table in
  `backend/app/db/models/`, plus the agent, actions, household, voice, MCP, worker and key-rotation code.
- **Method:** code reading, and three small probes on throwaway SQLite databases with invented values.
  No PostgreSQL, Supabase or deployed server was contacted. No code, migration or data was changed.
- **The proposed fix** is [ADR 0053](../decisions/0053-encrypt-family-data.md).
- Paths are under `backend/app/` unless they start with another folder.

Priorities: **P0** before any real family data; **P1** before a closed beta; **P2** planned improvement.

## Fix status (15 December 2026)

The findings below describe `main` at `1912319` and are kept as found. Fixed since, on this branch only.
None of it is on `main` or any server, and no fix changes the database structure.

| # | What changed | Checked by |
|---|---|---|
| F1 | A key is written only if none is stored, then read back, so two requests share one. Voice keys too. | `tests/test_key_races.py`; parallel requests on PostgreSQL in `tests/test_isolation_pg.py` |
| F2 | Cached keys are dropped when a transaction or savepoint ends. | `tests/test_key_races.py` |
| F3 | Engines hide parameters. The job table stores the error type and code location. Production tracebacks drop every message, including the web server's own. **Rows already in `jobs.last_error` are not cleaned:** that is a data change, for the migration step. | `tests/test_safe_errors.py` |
| F4 | Chat, photo reading and embeddings check the switch before anything is sent. It covers the person asking: their chat can still mention other family members who have no switch of their own. | `tests/test_ai_consent.py` |
| F5 | On a `family` server, an action above Level 1 from an unproven device needs a passkey. Real device checks are still not built (F20). | `tests/test_deployment_rules.py` |
| F8 | `SPIDY_DEPLOYMENT` and its startup rules. A `family` server cannot start today. | same |
| F10 | The database role is checked at startup: refused for `family`, a warning for the judge demo. | same, and PostgreSQL |

**The verdict does not change:** most family text is still plaintext.

## 1. Defects to fix first

| # | Finding | Evidence | Priority |
|---|---|---|---|
| F1 | **Two requests can each create a household's first data key. The second replaces the first, and what the first encrypted can never be read again.** | `security/fieldcrypt.py:174-192` reads then writes with no lock. Probe: the first writer's phone number failed to decrypt (`InvalidTag`). `voice/store.py:36-53` has the same pattern, but its insert would fail on the primary key instead of overwriting. | P0 |
| F2 | **A data key created in a transaction that rolls back stays in the session's cache.** Later writes in that session use a key that was never stored, so they are lost. | `security/fieldcrypt.py:177-191`, and the same cache in `voice/store.py:38-52`. Probe on the household key: the value failed to decrypt after a rollback. | P0 |
| F3 | **Database errors carry personal data into logs and into `jobs.last_error`.** SQLAlchemy puts the parameters in its error text. | Engines without `hide_parameters`: `db/session.py:26,30,36`, `ops/data_key.py:309`. Written by `core/problems.py:153` and `worker/runner.py:215,220,244`. Probe: the error text contained the reminder's title. | P0 |
| F4 | **The "AI processing outside the UAE" switch does nothing.** A person can turn it off, and chat, document photos and embeddings still go to Google. | The purpose is declared in `db/models/household.py:43` and shown by `app/src/screens/More.tsx:23`. No server code checks it. Calls leave from `agent/service.py:339`, `compliance/reader.py:137`, `agent/recall.py:136`, `agent/rag.py:147`. | P0 |
| F5 | **Every device is marked "basic" trust, and nothing reads the mark.** The app sends a constant token and the development verifier accepts any token. `integrity.py` says failed devices are limited to Level 1 and that startup enforces this. Neither exists. | `app/src/lib/client.ts:158`; `security/integrity.py:5-8,27-43`; `trust_level` is only written (`devices/service.py:37,76`). | P0 |

## 2. Other findings

| # | Finding | Evidence | Priority |
|---|---|---|---|
| F6 | Chat is stored twice. The activity trace keeps the first 300 characters of each question and reply, and all tool arguments. Deleting or editing a chat leaves those copies. | `agent/service.py:299,302,360,394`; `agent/conversations.py:136-142,153-172` | P0 |
| F7 | A deleted task, event, expense, memory or document is only hidden. No job erases it after the 24-hour undo window. "Forget all" does erase. The trace, finished approvals and notifications have no retention limit. | `household/router.py:850-860`; `tools/household.py:642-651`; `worker/handlers.py` has no such job | P0 |
| F8 | Production starts with the development integrity verifier, with demo mode on, and with personal voice on. In-memory shared state only logs a warning. | `core/config.py:253-275`; `main.py:21-27` | P0 |
| F9 | Level 3 approval proves which device asked, not that its owner was present. `confirm_pubkey` is stored and never used. On native, the signing key is loaded into app memory. | `actions/service.py:36-43`; `db/models/device.py:30`; `app/src/lib/platform.ts:72-92` | P0 |
| F10 | Nothing at startup checks that the API's database role is subject to row-level security. A superuser connection would switch it off silently. | Only `backend/scripts/supabase_roles.py:85-88` and the test suite check | P0 |
| F11 | Unkeyed hashes of private text can be confirmed by guessing: `content_hash`, `payload_hash` and the idempotency `request_hash`. | `agent/recall.py:113`; `compliance/service.py:32-34`; `core/idempotency.py:70` | P0, with the encryption |
| F12 | Embedding vectors are stored as plaintext numbers. They can reveal roughly what the text said. | `db/models/household.py:258,285`; migration 0026 | P0, with the encryption |
| F13 | The memory table's row policy admits the whole household. Only application code limits a memory to its owner. The embeddings table already has the stricter policy. | Migration 0004 `memory_records` (renamed by 0010) against migration 0022 | P0 |
| F14 | Privacy between members of one household (private tasks, events, expenses) is enforced in application code only. | `household/visibility.py`; tenant-wide policies in 0004 | P1 |
| F15 | A household adult's finance summary includes the number and monthly total of other members' private subscriptions. | `household/service.py:263`: the query has no visibility filter | P1 |
| F16 | Ciphertext is bound to its household and column, not its row. Someone who can write to the database could swap two members' values undetected. | `security/fieldcrypt.py:144-157` | P0, with the encryption |
| F17 | `rotate --new-deks` knows two fields by name. Any new encrypted field it does not know would become unreadable. | `ops/data_key.py:54-55,168,280-284` | P0, with the encryption |
| F18 | The self-hosted voice server keeps training recordings as plain WAV files. | `voice_engine/spidy_voice/admin.py:199` | P0 before voice is enabled |
| F19 | `SPIDY_DATA_KEY` and the database password sit in the same environment, so one leaked environment exposes both. | `core/config.py` `data_key`; `render.yaml` | P1 (managed key service) |
| F20 | Play Integrity and App Attest are not implemented. `PlayIntegrityVerifier` raises an error, so choosing it blocks device registration. | `security/integrity.py:46-54` | P0 for a mobile release |

## 3. Remediation matrix

"Key" is the proposed data key: **H** household, **U** user, **V** voice. "Now" is the protection today besides
row-level security, which is on and forced for all these tables. Every encrypted row needs a migration and these
tests: round trip, isolation, backfill, rotation and API response. Extra tests are named.

### Family and household data

| Table and lines | Data | Now | Risk | Proposed fix | Key | Priority |
|---|---|---|---|---|---|---|
| `family_groups`, `models/compliance.py:30` | household name | plaintext | identifies a family | encrypt | H | P0 |
| `family_members`, `models/compliance.py:47-56` | full name, role, nationality, birth date | plaintext | identity theft | encrypt; sort by name in Python (`compliance/service.py:82`, `household/service.py:143`) | H | P0 |
| same, `:52-53,59` | relationship, sponsor, emergency contact | plaintext | low without names | keep: the planner needs them | n/a | accept |
| same, `:58` | phone | encrypted | F1, F2, F16 | move to the new format | H | P0 |
| `documents`, `models/compliance.py:77-78` | number and lookup hash | encrypted; keyed hash | F1, F2, F16 | move to the new format | H | P0 |
| same, `:79` | last 4 characters | plaintext | helps a guess | encrypt | H | P0 |
| same, `:80-81` | issue and expiry dates | plaintext | reveals visa status | encrypt; filter in Python (`household/router.py:291`, `mcp/server.py:190`). **Decision D1** | H | P0 |
| `tasks`, `models/household.py:79-80,84` | title, notes, amount | plaintext | health, school and money details | encrypt; compare titles after decryption (`household/insights_router.py:76`) | H | P0 |
| same, `:78,81-91` | kind, due time, status | plaintext | shows activity, not content | keep: scheduling needs them | n/a | accept |
| `calendar_events`, `models/household.py:109,112,114` | title, place, outside id | plaintext | shows where people will be | encrypt | H | P0 |
| `shopping_lists`, `shopping_list_items`, `models/household.py:131,145-146` | names, quantities | plaintext | can reveal medicines | encrypt | H | P0 |
| `expenses`, `models/household.py:163,166,168` | amount, merchant, card label | plaintext | financial profile | encrypt; add up in Python (`household/service.py:244-258`). **Decision D2** | H | P0 |
| `budgets`, `models/household.py:188` | limit | plaintext | financial profile | encrypt | H | P0 |
| `expenses`, `budgets`, `:165,167,186-187` | category, date | plaintext | low without amounts | keep: filters and the unique rule need them | n/a | accept |
| `insights`, `models/household.py:313-315` | pattern key, facts, suggestion | plaintext, with task titles | same as tasks | encrypt; make `key` a keyed hash | U | P0 |
| `item_embeddings`, `:284-285` | hash, vector | plaintext | F11, F12 | keyed hash; encrypt and rank in code. **Decision D3** | H | P0 |

### Personal data

| Table and lines | Data | Now | Risk | Proposed fix | Key | Priority |
|---|---|---|---|---|---|---|
| `conversations`, `models/compliance.py:125` | title (the first question) | plaintext | private chat | encrypt | U | P0 |
| `conversation_messages`, `:144` | full chat text | plaintext | the most sensitive text held | encrypt. Covers list, read, rewind, memory loading, export and `voice/speak.py` | U | P0 |
| `reminders`, `models/reminder.py:29` | title | plaintext | health, family | encrypt. Covers `household/alarms.py`, the tools, the confirmation text (`agent/service.py:174-183`) and Arabic summaries | U | P0 |
| `pending_actions`, `models/pending_action.py:30,32,44` | arguments, summary, result (calendar file, draft message) | plaintext; hash checked | names, dates, messages | encrypt all three; verify the hash on decrypted arguments. Extra tests: changed ciphertext, other user, other device | U | P0 |
| same, `:42` | payload hash | unkeyed | F11 | encrypt; keyed copy for the duplicate lookup | U | P0 |
| `agent_events`, `models/compliance.py:106-107` | title, detail | plaintext | F6 | encrypt; remove chat text from the trace; link events to their chat | U | P0 |
| `memory_records`, `models/household.py:226` | what SPIDY remembers | plaintext | intimate facts | encrypt with the **owner's** key; stricter row policy (F13) | U | P0 |
| `memory_embeddings`, `models/household.py:257-258` | hash, vector | plaintext | F11, F12 | as for `item_embeddings` | U | P0 |
| `notifications`, `models/jobs.py:109-110` | title, body (names, documents, dates) | plaintext | same as documents | encrypt. The worker's role needs rights on the user key | U | P0 |
| same, `:113` | dedupe key (holds the expiry date) | plaintext | reveals dates | keyed hash. The app words notices from this key, so it needs a separate encrypted subject | U | P0 |
| `idempotency_keys`, `models/idempotency.py:29,32` | request hash; stored response | unkeyed hash; response encrypted | F11 | keyed hash | n/a | P1 |

### Identity, voice and operations

| Table and lines | Data | Now | Risk | Proposed fix | Key | Priority |
|---|---|---|---|---|---|---|
| `users`, `models/user.py:25`; `oauth_accounts`, `models/oauth_account.py:28-29` | email, Google id | plaintext | contact data | keep `users.email`: sign-in looks it up. Drop the copy in `oauth_accounts`. Recorded limitation | n/a | P2 |
| `devices`, `models/device.py:22-25` | device name and model | plaintext | low | keep | n/a | accept |
| `passkeys`, `refresh_tokens` | public keys, token hashes | no secrets held | low | keep | n/a | accept |
| `voice_consent_records`, `models/voice.py:49` | typed full name | plaintext | identifies a voice | encrypt | V | P0 before voice |
| `voice_speakers`, `models/voice.py:188-190` | a third person's name and relationship | plaintext | identifies a voice | encrypt | V | P0 before voice |
| `voice_profiles`, `models/voice.py:72` | profile name | plaintext | low | encrypt | V | P0 before voice |
| Voice objects, `voice/store.py` | recordings | encrypted, bound to the object | F2 | fix the cache only | V | P0 |
| `jobs.last_error`, `models/jobs.py:43` | error text | plaintext | F3 | store the error type and a trace id only | n/a | P0 |
| `jobs.payload`, `domain_events.payload`, Kafka | ids, document type, counts | no names found | low | keep; add a test that fails on free text | n/a | P1 |

## 4. Where data leaves SPIDY

| Destination | What is sent | Control today | Needed |
|---|---|---|---|
| Google Gemini, chat | the question, recent turns, matching memories and records, tool results | card numbers masked; document and phone numbers never sent by tools | the consent check (F4), **Decision D4** |
| Google Gemini, document photo | the whole photo, including the number | the photo is not stored by SPIDY | the consent check (F4) |
| Embeddings provider | memories, task, event and document text | off by default; no document numbers | the consent check; decision D3 |
| Self-hosted voice server | the reply to be spoken; a speaker's recordings | voice is off by default; listed accounts only | F18 |
| MCP client | names, document dates, tasks | signed 24-hour token; read and propose only | say in the app which data an outside agent receives |
| Data export | everything | Level 4 passkey, 15 minutes | add `Cache-Control: no-store` |

## 5. What is already sound

- AES-256-GCM with random nonces, HKDF-SHA-256, a separate label for each kind of key, and rotation with a previous key.
- Row-level security is forced and fails closed. Settings are local to each transaction, which also suits a transaction pooler.
- Approvals recompute the payload hash before running, so a changed payload is refused.
- Level 4 passkey challenges are bound to the action and payload, used once, and require user verification.
- Level 2 to 4 actions never run from the model or MCP. They wait for a signed approval.
- Stored idempotent responses are encrypted.

## 6. Limits of this audit

- It was not a penetration test, and no deployed server or real database was examined.
- Line numbers refer to commit `1912319`.
- Database backups were not examined. Any backup made before the encryption will still hold plaintext.
