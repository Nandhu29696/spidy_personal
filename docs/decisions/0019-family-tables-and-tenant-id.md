# 0019. Family tables and `tenant_id`, before the schema move

- **Status:** Accepted (Phase 1, 10 Dec 2026). On 10 Dec 2026 the user said "continue with the next slice"; the tracker's next Phase 1 item was the `tenant_id` rename and the schema move.
- **Phase:** 1 (§12.5, §12.10, DIS-01)

## Context

The household tables still carried the Business edition's names: `companies` held the household, `employees` the family members and `employee_documents` their documents. The household key had three names:
- `company_id` on members;
- `household_id` on the seven Phase 2 tables;
- `tenant_id` on the Phase 1 tables (jobs, schedules, outbox, notifications).

Documents had no household column at all, so their RLS policy joined through the members table.

§12.10 asks for:
- `personal.family_groups`, `personal.family_members` and `personal.documents`;
- `tenant_id` everywhere;
- tables split into the `core`, `ai` and `personal` schemas, with the migration history split into an `engine` branch and a `product` branch (§6).

## Decision

1. **This slice renames; it does not move schemas.**
   - **Renames:** `companies`, `employees` and `employee_documents` become `family_groups`, `family_members` and `documents`.
   - **Stays in the default schema.** The schema move goes with the `spidy_engine` branch split, which waits on the Business repository. SQLite, which runs the main test suite, has no schemas either. It is a separate later revision.
2. **One name for the household key.**
   - `company_id` and every `household_id` column become `tenant_id`, and `documents.employee_id` becomes `member_id`.
   - `documents` gains its own `tenant_id`, backfilled from the member. Its RLS policy becomes `tenant_id = app_current_tenant()`, the same rule as every other household table, with no join.
3. **ORM names follow.**
   - `Company`, `Employee` and `EmployeeDocument` become `FamilyGroup`, `FamilyMember` and `Document`.
   - The household attribute is `tenant_id` on every model.
4. **The API does not change.** JSON keys stay as they were (`household_id`, `member_id`, `sponsor_id`), and so do the paths (`/households/{household_id}`). The app needs no change.
5. **Migration `0010`.**
   - Tables and columns are renamed in place. PostgreSQL keeps foreign keys and policies through a rename, and SQLite 3.26+ rewrites them.
   - Indexes, constraints and the three policies get the new names. PostgreSQL renames them in place; SQLite drops and recreates its indexes.
   - The backfill lifts forced RLS on `documents` and `family_members` inside the migration's own transaction only, as 0007 did.
   - The downgrade restores 0009 exactly, including the old join policy.
6. **Left as they were:**
   - `sponsor_id` (the blueprint's `sponsor_member_id`) and `role`, because the API patches `sponsor_id` by name and nothing here needs it;
   - the `tenant_id` on reminders, pending actions, agent events and messages, which goes with the `ai` tables and their execution ids;
   - the encryption labels (`documents.number`, `members.phone`), which are authenticated data inside the ciphertext. Changing them would make every stored value unreadable.

## Consequences

- RLS, the isolation suite and the future shared engine can rely on one column name.
- The documents policy no longer depends on another table's policy.
- The demo database on Render upgrades in place at the next start, because `alembic upgrade head` runs at container start.
- **Still open for §12.10:** the schema move and the engine and product migration branches; `core.memberships`; the `sponsor_member_id` and `role` changes; `tenant_id` on the `ai` tables.

## Verification (10 Dec 2026, synthetic data)

- **SQLite:** a household seeded at 0009 upgraded to 0010:
  - 3 of 3 documents got their member's `tenant_id`;
  - the foreign-key check is clean;
  - a downgrade restores the old joins, and upgrade, `alembic check` and the reverse are all clean.
- **PostgreSQL 17, as the non-superuser owner:**
  - the same seeded household got 3 of 3 backfilled, with forced RLS still on afterwards;
  - policies, constraints and indexes carry the new names, and no old relation names remain;
  - the downgrade restores the 0009 names and the join policy;
  - base to head and `alembic check` are clean.
- **Tests:** `tests/test_schema_names.py` fails if an old table or column name comes back, or if a household key is called anything but `tenant_id`. The PostgreSQL isolation suite now treats `documents` as a household table keyed by `tenant_id`.
