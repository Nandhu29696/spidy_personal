# 0022. Household roles and memberships

- **Status:** Accepted (Phase 1, 10 Dec 2026). On 10 Dec 2026 the user said "continue with the next slice". The slice 13 report proposed `core.memberships` as the next buildable Phase 1 item.
- **Phase:** 1 (§10.7 household roles; §12.3 `memberships`, `roles`; §11.9 and §14.3: "`household_id` in the path must match an active `core.memberships` row")

## Context

A user reached a household only by owning it. Each of these checked `family_groups.owner_user_id`:
- the path check (`owned_household`);
- the account's first household (`set_user_context`, `get_company`, the alarm helper);
- the notification stream.

The blueprint's model is a membership:
- a user belongs to a household in a role (`owner`, `adult`, `viewer`, `platform_admin`);
- the membership has a status (`invited`, `active`, `removed`);
- the path check asks for an active membership.

Invitations and the adult and viewer screens need that table first.

## Decision

1. **Two tables (migration `0013`).**
   - `roles` holds the four §10.7 codes. Each id is derived from its code (uuid5), so the migration, `create_all` and the code agree without a lookup. It is a global table of fixed rows, with no RLS.
   - `memberships` follows §12.3: `tenant_id`, `user_id`, `role_id`, `member_id` (the person record this account is), `status`, `invited_by`, `created_at` and `updated_at`.
     - Constraints: unique `(tenant_id, user_id)`; `ix_memberships__user_id`; a check on `status`.
2. **Backfill.**
   - Every existing household gets an `active` `owner` membership for its `owner_user_id`, linked to its `self` member when there is one.
   - On PostgreSQL, forced RLS on `family_groups` and `family_members` is lifted only inside the migration's own transaction, as in 0007 and 0010.
   - `owner_user_id` stays, as the §12.10 mapping says.
3. **RLS on `memberships` (forced).**
   - `p_memberships__read_own` (SELECT): `user_id = app_current_user()`. This lets the API find a user's households before one is in scope.
   - `p_memberships__scope`: `tenant_id = app_current_tenant()` for reads and writes.
   - A user can never add themselves to another household: the insert fails WITH CHECK.
4. **The code asks memberships.**
   - `app/db/membership.py` resolves the first household (`first_household`, `first_household_id`) and the path check (`is_admitted`) through an active membership.
   - The demo seed adds the owner's membership with the household.
5. **Only the `owner` role is admitted for now.** No route has role permissions yet, because `core.permissions` and the invitation flow are not built. So these open nothing yet:
   - an `adult`, `viewer` or `platform_admin` membership;
   - one that is `invited` or `removed`.

   No route is looser than before. The one change in behaviour is that removing the owner's membership closes the household, even though `owner_user_id` still names them.
6. **Left as they were.** The worker notifies `owner_user_id`, the household's owner. The `family_groups` policy is still `owner_user_id = app_current_user()`. The blueprint's `id = current_tenant()` rule is needed only when a non-owner member must read the household row, which goes with invitations.

## Consequences

- The path check matches §14.3 for the owner role. Invitations, and the adult and viewer access rules from §10.7, can be added by admitting more roles once their permissions exist.
- **The API does not change.** The responses, paths and the app stay as they were.
- **Still open:**
  - `permissions` and `role_permissions`;
  - invitations, adult and viewer access, and member removal at L4;
  - the `family_groups` self policy;
  - the move into the `core` schema.

## Verification (10 Dec 2026, synthetic data)

- **`tests/test_memberships.py`** (SQLite) checks:
  - the four roles and their fixed ids;
  - that a new household starts with exactly one active owner membership, linked to the `self` member, and that a second seed finds the same household;
  - that a removed membership closes the household's paths (404 for reads and signed writes) and that reactivating it opens them again;
  - that an adult, viewer or platform-admin membership for another account opens nothing, including the notification stream.
- **`tests/test_isolation_pg.py::test_memberships_under_rls`** (PostgreSQL 17):
  - in user scope only, a user reads exactly their own membership;
  - another household's scope sees none of it;
  - an insert naming another household fails RLS;
  - an update from another household's scope changes nothing.

  The isolation suite now lists `memberships` as a protected household table, and `roles` as a table outside RLS.
- **Migrations:**
  - **SQLite:** a database with the demo household at 0012 upgraded with one active owner membership, linked to the `self` member. The foreign-key check is clean; downgrade, upgrade and `alembic check` are clean.
  - **PostgreSQL, as the non-superuser owner:** a seeded household was backfilled the same way, and forced RLS is on for `family_groups`, `family_members` and `memberships`. The owner sees no membership without a scope and its own in user scope. Downgrade, re-upgrade and `alembic check` are clean.
