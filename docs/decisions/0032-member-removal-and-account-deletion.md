# 0032. Removing a member and deleting an account, both at L4

- **Status:** Accepted (Phase 1, 11 Dec 2026). This is tracker item W31, the first of Priority 2 in `docs/programme/SPIDY_IMPLEMENTATION_PLAN.md`. On 10 Dec 2026 the user said "continue with W27. No need to ask further. continue until everything completed".
- **Phase:** 1 and 2. Blueprint references:
  - §5.13.1: PM-15 "Remove a member and their documents" and PM-19 "Delete the account", both L4 and in the app only;
  - §10.9: deletion only in the app, with step-up for a member or the account;
  - §12.9 DC1: on account deletion, soft delete at once and hard delete after 30 days;
  - §14.10: `DELETE /households/{hid}/members/{mid}` (removes their documents too) and `POST /me/delete` (step-up, 30-day grace).

## Context

The app said both actions were "not available yet". Data export was already L4 (ADR 0017), and the passkey step-up existed (ADR 0016). The plan's outline said "a 7-day grace period". The blueprint says 30 days in three places (§10.9, §12.9, §14.10), so this ADR follows the blueprint.

## Decision

### 1. Both are L4 proposals, approved with a passkey

Each route only creates a PendingAction. Nothing changes until the owner approves on a signed device with a passkey step-up bound to the action. Neither tool is offered to the model.

- `member_remove`:
  - asked with `DELETE /households/{hid}/members/{mid}`;
  - needs `members.manage`, which only the owner role holds;
  - the summary names the person, the number of document records and any account that loses access.
- `account_delete`:
  - asked with `POST /me/delete`;
  - the summary gives the erase date and says whether owned households go too and how many other accounts lose access. It also says to export first.

### 2. Removing a member

All of this happens at once, in the household's RLS scope:
- **Refused:** removing yourself (409 `cannot_remove_yourself`) and removing the owner's own record (409 `cannot_remove_owner`).
- **Deleted:** the person's document records and the person.
- **Ended:** any account linked to that person loses access (membership `removed`), and their open invitations are revoked.
- **Kept, unlinked:** tasks and memories that pointed at the person stay, with the link cleared by `ON DELETE SET NULL`.

### 3. Deleting an account

**Closed at once:**
- status `deleted` and `deleted_at`;
- every refresh token and device revoked, and pending actions cancelled;
- the access token stops working on the next request: `get_current_user` refuses an account that is not active.

**Ripple effects, also at once:**
- other accounts in the households it owns are shut out, and open invitations are revoked;
- it leaves the households it was invited into.

**Erased after 30 days:** the daily `account_purge` job (03:45 Asia/Dubai, migration 0019) deletes the user row. `ON DELETE CASCADE` takes everything the account owns: its households and their records, devices, passkeys, traces, usage records. The erase date shown is the first purge run at least 30 days after the deletion.

**Worker access (PostgreSQL):** the users policy also lets the worker see and delete accounts whose status is `deleted`, and no other account. Cascaded deletes are referential actions, which RLS does not apply to. The separate worker role (ADR 0021) gets SELECT on `id, status, deleted_at` and DELETE on `users`, nothing more.

**In the app:**
- a **Delete your account** card, shown with or without a household: export first (it becomes Download once the export is approved), then Delete my account;
- after the approval the app signs out and the sign-in screen says when everything is erased;
- signing in again says "This account is closed." The server checks the password before it says so.

### 4. SQLite enforces foreign keys

SQLite ignores foreign keys unless each connection turns them on. The app's engine and the test engine now do (`enforce_sqlite_foreign_keys`), so cascades behave as on PostgreSQL. Alembic's engine does not, because SQLite table rebuilds in old migrations need them off. The full suite passes with them on.

## Deviations and limits

**DIS-13:**
- **A removed member is deleted at once, not soft-deleted for 30 days.** §10.9 says "soft delete then hard delete after 30 days" for deletions. Members have no soft-delete column and are read in many places. Immediate deletion after a passkey approval is the stricter choice for official-document data, and the summary says "This cannot be undone".
- **No self-service restore** during the 30 days. The account can be restored only by an operator (status back to `active`), and no tool for that is built.
- **No crypto-shredding.** §10.9 names destroying the household data key. The wrapped key lives in the same row as the data, so deleting the row removes it. A database backup still holds both until the backup ages out (Neon's restore window).

**Also noted:**
- Records the deleted account created in someone else's household (tasks, shopping items) are removed at the purge: their `created_by` keys cascade.
- The email address stays taken until the purge.
- An open live-feed stream is not closed at deletion. It ends within 5 minutes (ADR 0018) and is refused when the app reopens it.
- Account deletion cannot be approved on Android until native passkeys exist (ADR 0017), same as export.

## Consequences

- Migration 0019 adds `users.deleted_at`, the `account_purge` schedule, the users policy and the worker grants.
- **Tests:**
  - `backend/tests/test_account_deletion.py`, 6 tests:
    - the erase date;
    - member removal: L4, step-up required, records and person gone from the database, the linked account shut out, the rest untouched;
    - what removal refuses;
    - account deletion: closed at once, tokens, password and devices, the invited adult shut out, data kept;
    - an invited adult leaving by deletion;
    - the purge: not at 29 days, everything erased at 30, another account untouched.
  - `backend/tests/test_isolation_pg.py::test_account_purge_under_rls`: on PostgreSQL the worker sees only deleted accounts, cannot delete an active one, and the purge cascades. `test_separate_worker_role` now expects the worker role to read `users.status` but not `email`, and ran the purge schedule as that role.
  - Migration 0019 up, down and up on PostgreSQL and a SQLite copy, `alembic check` clean.
  - Web check, 11 Dec 2026, synthetic data, Chrome's virtual authenticator: 19/19. It covered:
    - member removal end to end, with the database checked;
    - export first, then account deletion;
    - the closing notice with its date;
    - sign-in refused;
    - the Arabic card;
    - no page errors.
