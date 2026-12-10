# Gap report: Phase 1 (Foundation), interim

- **Date:** 10 Dec 2026
- **Branch:** `phase-1-foundation`, branched from `phase-2-personal-mvp` (Phase 2 ran first, ADR 0007). Nothing has been pushed.
- **Scope decisions:** ADR 0009 (Phase 1 in slices) and ADR 0010 (encryption, key on Render). On 10 Dec 2026 the user decided to **stay on Render and Neon**.
- **Slices done:** 1, tenant isolation on PostgreSQL; 2, DC2 envelope encryption.
- **Verdict:** Phase 1 is **not finished**. The phase gate ("Before any real user data", §25.5) needs:

| Gate item | State |
|---|---|
| Isolation suite on PostgreSQL with RLS forced | **Passes** on a local PostgreSQL 17, as a NOBYPASSRLS app role (4 tests). The identity tables are not covered yet |
| DC2 fields encrypted | **Done for numbers and phones**. Document numbers and member phones are envelope-encrypted, and a `pg_dump` holds no plaintext. Expiry dates stay plain, as in the blueprint's target table (§12.6). The key is a Render secret, not Key Vault |
| Render retired | **No, by the user's decision** (10 Dec 2026). The gate stays open, so no real user data is allowed |

## Gap check output

Command: `python docs/scripts/trace_check.py`

```
By status: Done 15, In progress 161, Built 69, Not started 107, Deferred 38, N/A 235
Missing: 0
No gaps: every blueprint item has a row, and every Done/Deferred/N-A row is justified.
```

## Phase 1 deliverables (blueprint §24.4)

| Deliverable | Status | Evidence or blocker |
|---|---|---|
| Table renames, `tenant_id`, RLS forced; isolation suite on PostgreSQL | **In progress (RLS done)** | Migration `0004`, `backend/app/db/tenancy.py`, `backend/tests/test_isolation_pg.py`. Still to do: rename the household column to `tenant_id`, move tables into the `core`, `ai` and `personal` schemas (§12.10, DIS-01), and RLS on the identity tables through an auth role |
| Field-level envelope encryption for DC2 | **In progress (numbers and phones done)** | `backend/app/security/fieldcrypt.py`, `backend/app/household/sensitive.py`, migration `0005`, `backend/tests/test_fieldcrypt.py` (ADR 0010). Still open: key backup and rotation procedure; whether dates must be encrypted too |
| Problem Details errors, `Idempotency-Key`, tenant-scoped aliases | Not started | Slice 3 |
| Transactional outbox, job table, worker, expiry scans | Not started | Slice 4 |
| GitHub Actions: tests, build, deploy | Not started | Slice 5 (tests on SQLite and PostgreSQL). Deploy needs the hosting choice |
| Redis nonce cache, rate limits, idempotency across replicas | Not started | The `redis` client is installed; no Redis server here yet |
| Model Gateway with the Stable `claude-haiku-5-5` fallback, budget caps, cost logging | **Blocked** | No Anthropic API key is configured. Budget caps and cost logging can be built without it |
| Android Keystore key, biometric confirm key | **Blocked** | Needs the phone and an Expo dev build with a native module |
| Passkeys for sign-in and L4 step-up | Not started | Server side can be built and tested with a virtual authenticator in Chrome; the phone check needs the phone |
| `spidy_engine` package shared with Business | **Blocked** | Needs the SPIDY Business repository |
| Azure UAE North staging via Terraform | **Not planned** | The user decided to stay on Render and Neon (10 Dec 2026) |
| Render and Neon retired | **Not planned** | Same decision. The gate item "Render retired" stays open, so no real user data |
| Product strings in configuration, no Business wording | Done in Phase 0 for user-visible text | `backend/tests/test_personal_wording.py`. Table names still use Business words until the renames |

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

## Tests as run on 10 Dec 2026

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
- **An Anthropic API key**, for the Stable fallback in the Model Gateway.
- **Access to the SPIDY Business repository**, for the `spidy_engine` extraction. Alternatively, a decision to defer that step.
- Still open from earlier phases: R-27, ADR 0005, committing the blueprint and prompt files, the Arabic image approval, a native Arabic review, and the phone check.
