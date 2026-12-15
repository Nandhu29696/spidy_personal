# 0031. Tables in the core, ai and personal schemas, found through search_path

- **Status:** Accepted (Phase 1, 11 Dec 2026). This is tracker item W24, the last of Priority 1 in `docs/programme/SPIDY_IMPLEMENTATION_PLAN.md` ("Move tables into `core`, `ai` and `personal` schemas with `search_path`; one migration, tested up, down and up on SQLite and PostgreSQL"). On 10 Dec 2026 the user said "continue with W27. No need to ask further. continue until everything completed".
- **Phase:** 1. Blueprint references:
  - §12.3, §12.4, §12.5: the `core`, `ai` and `personal` schemas and their tables;
  - §12.10: the migration from the built schema;
  - §24.4: "Table renames, `tenant_id`, RLS forced".

## Context

All 33 tables were in `public`. The blueprint files each table in one of three schemas: the shared engine's `core` and `ai`, and the product's `personal`. The renames (ADR 0019), `tenant_id` and forced RLS were already done. The schema move was the part left.

§12.10 also plans to split the Alembic history into an `engine` branch and a `product` branch. That split only pays off once the `spidy_engine` package is shared with SPIDY Business, and that package is blocked on the Business repository.

## Decision

### 1. One migration, `0018`, PostgreSQL only

| Schema | Tables |
|---|---|
| `core` (20) | `users`, `oauth_accounts`, `refresh_tokens`, `passkeys`, `webauthn_challenges`, `devices`, `memberships`, `roles`, `permissions`, `role_permissions`, `invitations`, `consents`, `usage_records`, `notifications`, `notification_preferences`, `reminders`, `jobs`, `schedules`, `domain_events`, `idempotency_keys` |
| `ai` (4) | `agent_events`, `conversation_messages`, `pending_actions`, `memory_records` |
| `personal` (9) | `family_groups`, `family_members`, `documents`, `tasks`, `calendar_events`, `expenses`, `budgets`, `shopping_lists`, `shopping_list_items` |

- **`ALTER TABLE … SET SCHEMA`**, not copy-and-drop. A table keeps its rows, indexes, constraints, sequences, RLS policies and grants, and foreign keys follow it. No data is rewritten, so the step is quick and reversible.
- **Only the schema changes.** The §12.10 renames still to come (`refresh_tokens` to `authentication_sessions`, `agent_events` to `agent_execution_steps`, `conversation_messages` to `messages`) change columns and code. They stay separate items.
- `alembic_version` and the SQL functions (`app_current_user()` and the others) stay in `public`.
- **On SQLite** the revision does nothing. SQLite has no schemas, and the tests and the local dev database keep one file.

### 2. Unqualified names, found through `search_path`

The ORM models, the raw SQL and the RLS policies keep plain table names. The migration sets the database's `search_path` to `public, core, ai, personal`.
- **Why this way.** Qualifying every model would need a schema translation for SQLite and would touch every foreign key. The plan asked for `search_path`.
- **`public` comes first on purpose.** A future migration that forgets its schema then creates its table in `public`, and `test_rls_is_enabled_and_forced_on_every_scoped_table` and `test_every_table_is_in_its_schema_and_found_by_search_path` both fail on it. It is caught, not silently filed in the wrong schema.
- **The setting is on the database, so every role has it:** the app role, the sign-in and worker roles (ADR 0020, ADR 0021), and an operator's `psql`.
  - It takes effect for new sessions. The migration also sets it in its own session, so later revisions in the same run see it.
  - Only the database's owner may change a database setting. If the migrating role does not own the database, the migration sets the path for that role in this database instead (any role may set its own defaults) and raises a notice. Other roles then need `ALTER ROLE … IN DATABASE … SET search_path` from the owner. This was tested on a scratch database owned by another role.
- **USAGE on the three schemas goes to PUBLIC.** Every role already has USAGE on `public`. USAGE only lets a role look a name up: table grants and forced RLS still decide what it can read or write. So the move changes no one's access.
- **`app/db/schemas.py`** is the map from table to schema. `table_schema(name, dialect)` gives the schema for a new table's migration: its schema on PostgreSQL, none on SQLite. `tests/test_schema_names.py` fails if a model has no schema, and checks that migration 0018's frozen list matches the map.

### 3. `alembic check` on PostgreSQL

Autogenerate compares the models with what it reflects. Unqualified models would be looked for in the first schema only. So `alembic/env.py` compares a copy of the models instead, placed in their schemas once `core` exists, and the copy follows what PostgreSQL reflection reports under this `search_path`:
- a foreign key to a table in the same schema names that schema;
- a foreign key to a table in another schema names none, so it points at an unqualified stand-in that is left out of the comparison;
- index names stay `ix_<table>_<column>`.

A probe in `env.py` ends its own transaction before the migrations run. Without that, a whole `upgrade` would run inside the probe's transaction and never be committed.

## Consequences

**Deploying.** The Docker image runs `alembic upgrade head` at start, so the next Render deploy applies 0017 and 0018 to Neon by itself.
- The Neon role in `SPIDY_DATABASE_URL` should own the database. A Neon project's default owner role does, but this is Unverified for the live project.
- If it does not, the path is set for that role only and the app still works, because the app connects as the same role.
- The step is transactional: if anything fails, nothing is moved and the container does not start.

**Restoring.** A database-level `search_path` is not in a plain `pg_dump`; `pg_dump --create` keeps it. Neon branches and point-in-time restores copy the whole database, settings included (Unverified on the live project). After a restore into a new database by other means, run as the owner: `ALTER DATABASE <db> SET search_path TO public, core, ai, personal`. Without it, every query fails at once with "relation … does not exist". Nothing is read or written wrongly.

**Not done here:**
- the `engine` and `product` Alembic branches (§12.10 step 1; needs `spidy_engine` and the Business repository);
- the §12.10 renames and new tables (`user_profiles`, `agent_executions`, `conversations`, `approvals`);
- the `migrator` and `ops_readonly` roles.

**Tests:**
- `tests/test_isolation_pg.py`:
  - `test_every_table_is_in_its_schema_and_found_by_search_path`: every table in its schema, nothing of the app's left in `public`, and the app role's `search_path` finds each table by its plain name;
  - `test_schema_move_down_and_up_keeps_rows_policies_and_grants`: on a database with a seeded household, migrates down to 0017 and back up. Rows, policies and forced RLS are unchanged, `alembic check` is clean, and the app role still reads its own household and nothing outside it, directly and through the API.
- The fixture now resets and grants on all four schemas; the RLS catalogue test reads them all.
- `tests/test_schema_names.py`: every model has a schema, and 0018 moves exactly those tables.
- By hand: up, down and up with `alembic check` on `spidy_mig` (non-superuser owner), on a scratch database owned by another role (the fallback), and on a scratch copy of a SQLite database.
