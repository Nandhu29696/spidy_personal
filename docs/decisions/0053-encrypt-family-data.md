# 0053. Encrypt family and personal text with household, user and voice keys

- **Status:** Accepted (15 Dec 2026). Steps 1 and 2, the startup rules and the passkey rule for unproven
  devices are built on `security/post-demo-data-protection`. **Encryption of family text (steps 3 to 9) is not built.**
- **Relates to:** ADR 0010 (encrypted numbers and phones), ADR 0026 (key rotation), ADR 0041 (voice key),
  ADR 0016 (passkey step-up), ADR 0048 (judge demo), ADR 0046 (pgvector).
- **Evidence:** [data protection audit](../security/data-protection-audit.md). F-numbers below are its findings.

## Context

Only document numbers, phones and voice clips are encrypted. Chat, names, birth dates, tasks, reminders,
money, memories, approvals and the activity trace are plaintext. The existing scheme (ADR 0010) is sound
and stays the foundation, but it can lose a household's key (F1, F2), so that is fixed before anything
else is encrypted with it.

## Decision

### 1. Three separate keys

| Key | Protects | Stored in | Wrapping label |
|---|---|---|---|
| Household | names, documents, tasks, events, lists, money | `family_groups.dek_wrapped` (exists) | `dek\|` (exists) |
| User | chat, reminders, approvals, trace, memories, notifications, insights | `user_keys` (new) | `user-dek\|` (new `USER_DEK`) |
| Voice | voice clips, and the names in the voice tables | `voice_keys` (exists) | `voice-dek\|` (exists) |

`user_keys`: `user_id` (primary key and foreign key, delete cascades), `dek_wrapped`, `dek_key_version`,
`created_at`. Row-level security is on and forced, with `user_id = app_current_user()` for reads and writes.

A memory uses its owner's key, not the household's, because other members may not read it. The
`memory_records` row policy gains the owner check that `memory_embeddings` already has (F13).

The worker writes notifications and trace steps for a household's owner. Its role therefore needs
`SELECT` on `user_keys`, and works only inside that owner's scope, as it does today.

### 2. Keys are never lost

- A key is made when its household or account is made, so the worker and busy requests never create one.
- For older rows, creation locks the row, reads it again, and writes only if there is still no key.
- A rollback, including of a savepoint, clears the session's key cache.

### 3. Format version 2

`0x02 | nonce (12) | ciphertext and tag`, with associated data built from the key scope, owner id,
`table.column` and **row id**. A value copied to another row, column, household or user does not open (F16).
Version 1 values still open, and are rewritten by the backfill.

JSON fields are encrypted as canonical JSON text. Equality checks use a keyed hash (HMAC), never plain SHA-256 (F11).

### 4. One list of protected fields

`app/security/protected.py` names every encrypted field: table, column, key scope and type. The read and
write helpers, backfill, rotation and checks all use this list, so rotation cannot miss a field (F17).
A test fails when any text, JSON, number or date column is neither on the list nor on a short list of
accepted plaintext columns with a reason.

### 5. Reading and writing

- The stored column is `title_enc`. The model's `title` is an ordinary Python attribute, not a column.
- `await protected.load(db, rows)` decrypts after the caller's access has been checked. `await protected.store(db, row, title=...)` encrypts.
- **Reading `title` before `load` raises an error.** So a Pydantic `from_attributes` schema can never return
  ciphertext or an empty value by accident; the request fails and the test shows it.
- Sorting, adding up and title matching on encrypted fields move to Python. Households hold few rows.

### 6. Approvals keep their guarantee

1. Check that the action belongs to the caller, then decrypt.
2. Recompute the SHA-256 of the decrypted tool id and arguments.
3. Require it to equal both the stored hash and the hash the owner approved. Any difference, or a failed decryption, refuses and runs nothing.
4. Run exactly those decrypted arguments.

The stored hash is encrypted too. A keyed copy finds duplicate proposals. The Level 4 passkey challenge
keeps using the original hash, so its binding does not change.

### 7. Less data kept

- The trace records what kind of step ran, not the words of the chat (F6). Trace rows link to their chat and go when it goes.
- A daily job erases hidden rows after the 24-hour undo window (F7).
- Proposed limits, to confirm: trace 90 days; finished approvals and their results 30 days.

### 8. Migration in three steps

| Step | What happens | Way back |
|---|---|---|
| **Expand** (0031, 0032) | Add `user_keys`, the nullable `_enc` and keyed-hash columns and the policies. Plaintext columns stay and may be empty. | Downgrade drops the new columns. It refuses if any row exists only encrypted. |
| **Backfill** | The app writes only encrypted values and reads either form. `python -m app.ops.protect backfill` works in small, resumable batches as the table owner, then `verify` decrypts and compares every value. | `python -m app.ops.protect restore` writes the plaintext back, and the earlier app version runs again. |
| **Contract** (0033) | Drop the plaintext columns. It refuses to run until `verify` passes with nothing left. | Downgrade decrypts back, as migration 0005 does. Needs the data key. |

Each step runs on a disposable PostgreSQL first. Before any run on kept data: back up the database **and**
`SPIDY_DATA_KEY`, separately, and prove both with the restore drill.

Dropping a column does not scrub the old bytes. After the contract step, rewrite the tables (`VACUUM FULL`)
and expire older backups and point-in-time recovery, which still hold plaintext.

### 9. Connections

Security settings stay local to each transaction, and key caches live on the session, never on the
database connection. That suits Supabase's transaction pooler. The app uses the session pooler today;
a move to the transaction pooler also needs asyncpg's statement cache turned off, and is a separate change.

### 10. Startup rules

A new setting, `SPIDY_DEPLOYMENT`, says what a production server is for:

| Check at startup | `family` (default) | `judge_demo` |
|---|---|---|
| Demo mode on | refuse | required |
| Development integrity verifier | refuse | allowed |
| In-memory shared state | refuse | allowed, one process |
| Personal voice on | refuse until its gate passes | refuse |
| Mock providers | refuse | refuse |
| Database role can bypass row-level security | refuse | refuse |
| Ordinary sign-up | allowed | refuse, so no real person's data arrives |

**This must ship together with the deployment files.** Today's judge demo is a production server with demo
mode on, so the rules on their own would stop it from starting. `render.yaml`, `judge-demo.sh` and the
Hostinger example all need `SPIDY_DEPLOYMENT=judge_demo` in the same commit, and the VPS's existing `.env`
needs the line added by hand before its next update.

**Consequence:** a `family` server cannot start until a real integrity verifier exists. That is intended.

**Built, with two differences from the table:**

- A judge demo whose database role can bypass row-level security logs a warning and starts. It holds synthetic
  data only, and some hosts give no other role. A `family` server refuses, also when it cannot check.
- `judge-demo.sh` adds the missing line to an existing `.env` itself, so the VPS needs no hand edit. Any other
  demo server does, including the Render service if its settings are not synced from `render.yaml`.
- Both kinds of server refuse personal voice, so the hosted voice setup of ADR 0051 waits for its safety checks.

### 11. Approvals and device trust

- **Not built.** Level 3 will need a fresh user check: a passkey on the web, and a biometric-bound `confirm_pubkey` signature on mobile. A device signature alone will no longer count.
- **Built** (`needs_passkey` in `app/security/integrity.py`), for `family` servers. A device whose integrity is unproven is limited to Level 1, as the blueprint says. A browser has no Play Integrity, so on the web a passkey check is what allows Levels 2 and 3.
- The signature covers the action id, payload hash and a single-use challenge.

## Order of work

1. **Done.** F1, F2, F3: key creation, the rollback cache and error logging. No schema change.
2. **Done.** F4: enforce the consent switch. No schema change. F5 and the startup rules of step 10 came with it.
3. The field list, version 2 format, `user_keys`, and rotation for all three keys.
4. Chat and trace. 5. Reminders and approvals. 6. Memories and embeddings. 7. Family, documents and tasks. 8. Money, notifications and insights. 9. Voice names.
10. Level 3 checks; retention jobs. (The startup rules are done.)
11. The contract migration, after `verify` passes.

Each of steps 4 to 9 is its own commit, with its migration, backfill, response checks and tests.

## Tests

- Round trip, wrong row, wrong household, wrong user, wrong key and damaged ciphertext.
- Two requests creating a key at once, and a rollback after creating one (F1, F2).
- Rotation with a previous key, and new keys for every field on the list.
- Backfill stopped halfway and resumed; restore; contract refusing while work is left.
- Every route that returns a protected field, as owner, adult, viewer and outsider.
- Approval refused for changed ciphertext, another user, another device and a stale hash.
- A full database dump, the logs and error responses contain none of the planted test values.
- Row-level security on a disposable PostgreSQL with separate owner and app roles. The test runner refuses any host that is not local.

## Work that needs something outside this repository

| Item | Needs |
|---|---|
| Play Integrity | a Google Cloud project, service account and Play Console app |
| App Attest | an Apple developer account and an iOS build |
| Biometric-bound key | a native module and a new Android build; not possible in Expo Go |
| Key service (F19) | a cloud account with a key vault or KMS |
| Redis for `family` servers | a Redis instance |
| Encrypted recordings on the voice server (F18) | a change to `voice_engine`, and who holds its key |

## Decisions taken

All four recommendations were accepted on 15 December 2026.

| # | Question | Decision |
|---|---|---|
| D1 | Encrypt document issue and expiry dates? The blueprint keeps them plain. | **Yes.** They reveal visa status, and planning already loads the whole family. |
| D2 | Encrypt money amounts but keep category and month readable? | **Yes.** Totals are added up in the app; filters keep working. |
| D3 | Keep semantic search for real families? Encrypted vectors cannot use pgvector. | **Keep it, ranked in code** from encrypted vectors. Drop the pgvector column for real data. |
| D4 | What happens when a person switches off AI processing outside the UAE? | **Stop chat and photo reading** with a clear message. The rest of the app keeps working. |

D4 left one case open: a person who was never asked. On a `family` server AI stays off until they turn it on.
Local work and the judge demo hold synthetic data only, so AI works there until it is turned off.

## Limits that remain

- The server decrypts data to use it. Someone who controls the running server can read it. This is not end-to-end encryption.
- Email addresses, times, statuses, categories and ids stay readable in the database.
- Chat and document photos still go to Google when the person has agreed.
- Losing `SPIDY_DATA_KEY` loses everything it protects.
