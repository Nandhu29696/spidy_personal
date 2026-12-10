# 0023. Role permissions on the household routes

- **Status:** Accepted (Phase 1, 10 Dec 2026). On 10 Dec 2026 the user said "continue with the next slice". The slice 14 report proposed "role permissions plus inviting an adult". This ADR covers the permissions; the invitation flow (L4) is the next slice.
- **Phase:** 1 (§10.7 household roles; §12.3 `permissions`, `role_permissions`; §12.7 `p_family_groups__self`; §14.3 "the role's permissions gate the route")

## Context

ADR 0022 added memberships but admitted only the `owner` role. That was deliberate: no route checked a role's rights, and many routes returned every row in the household.

Before an adult or a viewer can be let in, each route must name what it allows, and each list must hide what the role may not see. §10.7 sets the limits:
- **Adult:**
  - may see and use: their own records; shared lists and calendar;
  - may not see: other adults' documents;
  - may not: export, or change roles.
- **Viewer:** assigned lists and chores; may tick items.
- **Platform admin:** no household content.

## Decision

1. **Two global tables (migration `0014`).**
   - `permissions`: 22 codes, with ids derived from the code like `roles`.
   - `role_permissions`: what each role holds, per §10.7. The migration carries a frozen copy of the data, so a later change to the grants is a new revision.

   | Role | Holds |
   |---|---|
   | `owner` | All 22, including `household.all_records` (every record, whoever created it), members, every document, `actions.approve`, `household.export`, `household.invite` and `roles.manage` |
   | `adult` | `documents.read_own`, `tasks.read` and `tasks.write`, `shopping.read` and `shopping.write`, `calendar.read` and `calendar.write`, `finance.read` and `finance.write`, `memory.own`, `notifications.read` |
   | `viewer` | `tasks.assigned`, `shopping.read`, `shopping.tick`, `notifications.read` |
   | `platform_admin` | None |

2. **Every `/households/{household_id}` route names its permission.**
   - `need("tasks.read", ...)` (`app/household/access.py`) admits an active membership whose role holds one of the named permissions.
     - **No active membership:** 404, as before, so another household's id is not confirmed.
     - **A membership without the permission:** 403 (`forbidden`).
   - The route list:

     | Permission | Routes |
     |---|---|
     | `members.read` / `members.manage` | Members |
     | `documents.read_all` or `documents.read_own` | Reading documents |
     | `documents.manage` | Changing and deleting documents |
     | `actions.approve` | Forget-all |

   - Tasks, shopping, calendar, finance, memories, undo and notifications each have their own read and write permissions.
3. **Non-owners see shared and their own records (`app/household/visibility.py`).**
   - **Tasks:** shared (`visibility = household`), their own, or assigned to the member they are.
   - **Shopping lists and calendar events:** shared or their own.
   - **Spending:** already filtered to shared or own.
   - **Memories:** own, as before.
   - **Changes:** only their own records; another member's shared record is read-only (403), and a private one is invisible (404).
   - **Documents:** only those of the member their membership links to. The calendar shows only those documents' expiry dates.
   - **Viewer:** sees the chores assigned to their member and may only change their status. On shopping lists they can see, they may only tick items.
   - **Owner:** holds `household.all_records`, so nothing changes for them.
4. **A household sees itself (PostgreSQL).**
   - The `family_groups` policy becomes `owner_user_id = app_current_user() OR id = app_current_tenant()`. This is the blueprint's `p_family_groups__self`.
   - The API sets the tenant only after the membership and permission check, so a member can read the household row in its scope.
   - Writes stay with the owner (`WITH CHECK owner_user_id = app_current_user()`).
5. **What stays with the owner.** The routes that act on the whole household keep using the account's own household (the first where it is `owner`, ADR 0022):
   - the overview, plans, briefings, document reading, the agent and export;
   - the household-scoped aliases of those routes, now gated by `household.all_records`.

   The L3 routes whose tools find the household that way also stay owner-only: document delete and forget-all.

## Consequences

- An adult or viewer membership now works on the household routes, within §10.7, with no change for owners. The API and the app do not change.
- **There is no way to create such a membership yet, other than an operator.** That is the invitation flow, `POST /households/{hid}/invitations` at L4 with step-up, and `POST /invitations/{token}/accept`, which is next.
- **Still open:**
  - invitations;
  - an adult's own view in the app (the overview and agent run for the account's own household);
  - member removal at L4;
  - the agent's tools for non-owners;
  - `household.export` and `roles.manage` routes;
  - the move into the `core` schema.

## Verification (10 Dec 2026, synthetic data)

- **`tests/test_memberships.py`** (SQLite, 7 tests):
  - **Seeding:** the grants are seeded exactly as above.
  - **An adult linked to Lina:**
    - sees shared tasks but not the owner's private one;
    - sees Lina's documents only, and Lina's renewals only in the calendar;
    - gets 403 on members, document edits and forget-all;
    - may add, delete and undo their own task;
    - gets 403 on the owner's shared task and 404 on the private one;
    - may add to the shared list;
    - cannot delete the owner's spending.
  - **A viewer linked to a domestic worker:**
    - sees only her chore, and may tick it but not rename or delete it;
    - may tick but not rename list items;
    - gets 403 on documents, members, calendar, spending and memories.
  - **Other memberships:**
    - a platform admin gets 403 everywhere;
    - invited and removed memberships get 404;
    - the household-wide routes still use the account's own household.
- **`tests/test_isolation_pg.py::test_an_adult_member_under_rls`** (PostgreSQL 17):
  - the same limits through the API;
  - in its own scope, the adult's account sees only its own household;
  - in the owner's household scope, it reads that household's row, but an update fails RLS.
- **Migrations:**
  - **SQLite** (the demo database from the earlier run, at 0013): 22 permissions, and grants of 22, 11, 4 and 0. The foreign-key check is clean; downgrade, upgrade and `alembic check` are clean.
  - **PostgreSQL, as the non-superuser owner:** the new policy and `WITH CHECK` are in place, with the same grants and no RLS on the two global tables. The downgrade restores the old policy exactly, and re-upgrade and `alembic check` are clean.
