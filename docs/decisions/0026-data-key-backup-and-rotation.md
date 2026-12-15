# 0026. SPIDY_DATA_KEY backup and rotation

- **Status:** Accepted (Phase 1, 10 Dec 2026). This is tracker item W29, the first item in the Priority 1 order of `docs/programme/SPIDY_IMPLEMENTATION_PLAN.md`. On 10 Dec 2026 the user said "start W29".
- **Phase:** 1 (§10.4 key hierarchy, §12.6 DC2 encryption, §25.5 data gate; follows ADR 0010)

## Context

ADR 0010 encrypts document numbers and member phones under per-household data keys (DEKs). One master secret, `SPIDY_DATA_KEY`, wraps those DEKs, and two more keys are derived from it:
- the key for the document lookup hashes;
- the key that seals stored idempotent responses (ADR 0011).

ADR 0010 left two things open before real data:
- **A recorded backup of the key.** Losing it loses every encrypted value.
- **A rotation procedure.**

Every wrapped DEK was labelled `local-v1`, which does not say which master wrapped it.

There is no Key Vault: the user stays on Render and Neon (10 Dec 2026). The key is a Render environment variable, so the procedure must work with environment variables and a command run by hand.

## Decision

1. **A key id for each master.**
   - The key id is `local-` followed by 12 hex characters, derived from the master with HKDF (label `key-id/v1`). It is one-way: it can be shown, logged and stored without revealing the key.
   - New DEKs store it in `family_groups.dek_key_version`.
   - Rows labelled `local-v1` (written before this change) are opened by trying every key the app holds.
   - No migration is needed: the column exists and is wide enough.
2. **A key ring during a rotation.**
   - `SPIDY_DATA_KEY` is the current key. It wraps new DEKs, makes lookup hashes and seals records.
   - The optional `SPIDY_DATA_KEY_PREVIOUS` only opens what it wrapped or sealed before.
   - A known key id is trusted: only that key is tried.
   - The app refuses to start when the previous key equals the current one, or when, in production, it is short or the development placeholder.
3. **One command for operators,** `python -m app.ops.data_key`:
   - `fingerprint`: the key ids, never the keys.
   - `verify`: read only. Every DEK opens and every encrypted field decrypts. It counts the households still on the previous key.
   - `check-backup`: reads a key on standard input (hidden when typed) and says whether it, on its own, opens every DEK. This is how a backup is proven, and the first step of a restore drill.
   - `rotate`: a dry run by default. With `--apply` it re-wraps each household's DEK under the current key and recomputes its lookup hashes, in batches (`--batch`, default 100).
     - A second run changes nothing.
     - A household whose key or fields fail to open is reported by id and left unchanged; the exit status is then 1.
   - `rotate --new-deks`: after a suspected leak, it also gives each household a fresh DEK and re-encrypts its fields. It needs `--app-stopped`, because a request in flight could still write with the old DEK.
   - **Output:** it never prints a key, a DEK or a decrypted value.
4. **Reaching every household under FORCE RLS.**
   - The tool must connect as the role that owns the household tables: `SPIDY_OPS_DATABASE_URL`, else `SPIDY_DATABASE_URL`.
   - Inside each of its own transactions it lifts FORCE ROW LEVEL SECURITY on `family_groups`, `family_members` and `documents`, then sets it again before committing, as migration 0005 does. A failure rolls the change back with everything else.
   - After every batch it reads `pg_class` and stops loudly if FORCE is off on any of the three tables.
   - Any other role (the app role, for example) is refused with a message saying which role to use.
   - When writing, it locks the rows it changes, so a concurrent edit of the same document waits for it.

The step-by-step procedure for operators is in `docs/ops/DATA_KEY_RUNBOOK.md`.

## Consequences

- **The key itself is backed up by a person.** It is never stored in the repository or the database. The runbook says where to keep it (a password manager entry with the key id), and how to prove the copy with `check-backup`.
- **Old backups need the old key.** A database backup taken before a rotation (including a Neon point-in-time restore) holds DEKs wrapped under the old key, so it needs the old key to restore. The runbook keeps the old key's backup for as long as such database backups exist.
- **Rotation is a planned task, with a short block on writes.** While a batch runs, other sessions wait on the three tables (one batch at a time). `--new-deks` needs the app stopped.
- **Nothing in the app changes for users.** On the Render demo the master stays `SPIDY_DATA_KEY`. Until the first rotation, existing rows stay labelled `local-v1`.
- **Tests:**
  - `backend/tests/test_data_key_rotation.py` (SQLite): key ids, the ring, the settings checks, a full rotation through the API (old and new keys, dry run, apply, second run, removing the previous key, backup check), new DEKs, a damaged household, and no secret in any output.
  - `test_data_key_rotation_under_forced_rls` in the PostgreSQL suite: the app role is refused with FORCE untouched; a non-superuser owner rotates; FORCE is on again; the API reads every number with the new key alone.
- **Not done:** a Key Vault or KMS provider (Render has none), automatic rotation, and DEK rotation without stopping the app.
