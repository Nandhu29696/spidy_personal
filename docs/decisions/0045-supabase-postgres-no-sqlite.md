# 0045. Supabase PostgreSQL as the database; the app no longer runs on SQLite

- **Status:** Accepted (11 Dec 2026). The user's request of 11 Dec 2026: "use this as database and storage purpose and remove sqlite", then, with the connection string in `backend/.env`, "if any data is there do a clean up then use". This replaces the choice of the same morning to use Supabase for storage only (ADR 0044 keeps its storage part).
- **Phase:** 1 (foundation). Blueprint references: §9 (PostgreSQL in UAE North), §12.7 (database roles), §25.5 (the data gate).

## Context

- Local development ran on a SQLite file (`backend/spidy_personal_dev.db`). The Render demo runs on Neon.
- The user made a Supabase project (region `ap-northeast-2`, Seoul) and put its URL, keys and the session pooler's connection string in `backend/.env`.
- The project's database was not empty. Its `public` schema held another app's tables:
  - 11 tables, among them `users` (3 rows), `people`, `documents` and `audit_log` (about 18,000 rows);
  - 10 functions and 10 types;
  - a trigger `on_auth_user_created` on Supabase's `auth.users`.
- Supabase's `postgres` role has `BYPASSRLS`. If the app connected as it, row-level security would not separate households (ADR 0009, rule 6).
- Supabase gives its API roles (`anon`, `authenticated`, `service_role`) every privilege on new tables in `public` by default. SPIDY's tables start in `public`, and migration 0018 moves them, so they kept those grants.

## Decision

1. **The cleanup, after a backup.**
   - `pg_dump -Fc -n public` saved the old schema with its data to `D:/spidy-backups/supabase-public-before-spidy-20261211-080600.dump` (542 KB), outside the repository. The trigger's definition is in the `-outside-triggers.sql` file next to it.
   - Then one transaction dropped the trigger and every table, function and type in `public`.
   - Supabase's own schemas were not touched: `auth` (its 3 sign-in accounts), `storage` (the buckets `documents` and `spidy-personal`) and the rest.
2. **Migrations as the owner.** `alembic/env.py` uses `SPIDY_OPS_DATABASE_URL` when it is set, else `SPIDY_DATABASE_URL`. The `%` in a URL is doubled for configparser. All 25 migrations ran on Supabase without change.
3. **The app role.** `python -m scripts.supabase_roles --apply`, run as the owner and safe to repeat:
   - It makes `spidy_app` (LOGIN, NOSUPERUSER, NOBYPASSRLS) with a random password. The password reaches the server only as a SCRAM verifier and is printed nowhere.
   - It writes the app role's URL into `backend/.env` as `SPIDY_DATABASE_URL` and moves the owner's URL to `SPIDY_OPS_DATABASE_URL`. A copy of the old file is kept as `.env.before-supabase-roles`, which git ignores.
   - It grants the app role DML on SPIDY's schemas, now and by default for later tables.
   - It revokes every privilege on SPIDY's tables, sequences and functions from `anon`, `authenticated` and `service_role`, now and by default.
   - Without `--apply` it only checks, and prints OK or the problems: RLS on and forced on every table except reference data, the app role's attributes, and any API-role privilege.
4. **No SQLite in the app.**
   - The settings refuse a `sqlite` URL unless `SPIDY_ALLOW_SQLITE` is set.
   - Only the web checks set it, for their throwaway database. The CI step that migrates it on SQLite sets it too.
   - The tests build their in-memory SQLite engine directly, not through the settings.
5. **Tests and checks never reach the hosted services.**
   - `tests/conftest.py` sets the main URL to a closed local port before the app is imported, and blanks the owner, sign-in and worker URLs. An accidental use fails at once, and Alembic in the PostgreSQL tests follows their own admin URL.
   - The web checks blank the same URLs and pin the object store to the local folder.

## Consequences

- **Checked on Supabase, 11 Dec 2026:**
  - The API was served on port 8002 as `spidy_app`, and `/readyz` reported the database ok.
  - Two synthetic accounts signed up and seeded the demo household. One read its 8 tasks; the other got 404 on them.
  - Without a user context, `spidy_app` saw 0 rows in `core.users`, `personal.family_groups`, `personal.tasks`, `personal.expenses` and `personal.documents`, while the owner saw 3, 3, 24, 33 and 48. An insert without context was refused.
  - `anon`, `authenticated` and `service_role` were refused on `core.users`.
  - The three synthetic accounts were then deleted. What is left is the seeded reference data: 4 roles, 22 permissions, 37 role permissions and 2 schedules.
- **Render is unchanged.** It still uses Neon until the user changes its `SPIDY_DATABASE_URL`. Then the same two steps apply: migrate as the owner, run `scripts.supabase_roles`.
- **Region.** Seoul is not the UAE. This is DIS-23, acceptable only while the data is synthetic (the data gate, W59).
- **After a migration** that adds a table, the default privileges already grant it to `spidy_app` and keep it from the API roles. Running `scripts.supabase_roles` confirms it.
- **The old SQLite file** stays on disk, unread.
- **The backup** of the other app's data is the user's to keep or delete. Nothing restores it automatically. `pg_restore` with that file would.
