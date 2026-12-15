# Restore drill

Tracker W39, part. Blueprint §24.6 ("restore drill"). Synthetic data only.

This drill shows that a SPIDY Personal database can be dumped and restored on PostgreSQL, and that the restored copy still works: RLS, grants, encrypted fields, sign-in. It runs on a **local** PostgreSQL 17 cluster. It does not touch Render, Neon or the development database.

## What it does

`backend/scripts/restore_drill.py`:

1. Creates `spidy_drill_src` owned by the non-superuser owner role, migrates it to head, and fills it through the real API with two synthetic households.
2. Dumps it with `pg_dump -Fc -Z 0`. The dump is left uncompressed so its bytes can be searched for plaintext document numbers; there should be none, because those fields are encrypted.
3. Restores the dump into a new database, `spidy_drill_dst`.
4. Checks the copy against the source:
   - the Alembic revision;
   - row counts in every table;
   - RLS enabled and forced on every table that is scoped to a user or household;
   - policies;
   - table grants to the app roles;
   - the database `search_path`.
5. Opens every encrypted field with the drill's own data key (`python -m app.ops.data_key verify`), and shows that a wrong key opens nothing.
6. Signs in to the restored copy through the API and reads the household.
7. Writes `drill.json` and `drill.md` to `--out`, then drops both databases unless `--keep` is given.

The drill makes its own data key and never prints it.

## How to run it

You need a local PostgreSQL 17 cluster with the roles from the PG test setup (`spidy` as admin, `spidy_owner` as the table owner, plus `spidy_app`, `spidy_personal_auth` and `spidy_personal_worker`). Then, from `backend/`:

```
python -m scripts.restore_drill --out <folder>
```

| Option | Default | Meaning |
|---|---|---|
| `--host`, `--port` | `127.0.0.1`, `55432` | The local cluster |
| `--admin` | `spidy` | A role that can create databases and run `pg_dump` |
| `--owner` | `spidy_owner` | The non-superuser that owns the tables |
| `--pg-bin` | `C:/Program Files/PostgreSQL/17/bin` | Where `pg_dump`, `pg_restore` and `psql` are |
| `--keep` | off | Keep both databases and the dump |

The exit code is 0 when every step passes and 1 otherwise.

## Two things a restore must do by hand

- **Set the `search_path` again.** A `-Fc` dump does not carry `ALTER DATABASE … SET search_path` (ADR 0031). After `pg_restore`, run:

  ```
  ALTER DATABASE <db> SET search_path = public, core, ai, personal;
  ```

  The drill checks that the source has no such setting in the dump, sets it on the copy, and checks the result.
- **Keep the data key with the backup.** Encrypted fields open only with the same `SPIDY_DATA_KEY` (and `SPIDY_DATA_KEY_PREVIOUS` during a rotation). A backup without its key is useless. See [DATA_KEY_RUNBOOK.md](DATA_KEY_RUNBOOK.md).

## Tables without RLS

`core.roles`, `core.permissions` and `core.role_permissions` are the global role catalog. They hold no user or household data and have no RLS by design (ADR 0022 and 0023, migrations 0013 and 0014). The drill checks that the other 32 tables in `core`, `ai` and `personal` have RLS enabled and forced.

## Result, 11 Dec 2026

Local PostgreSQL 17.2, revision 0023, 36 tables, 176 rows of synthetic data. Dump 0.4 s, restore 7.7 s. **15 of 15 steps passed.**

| Step | Result | Note |
|---|---|---|
| Source migrated to head as the owner | pass | |
| Two synthetic households made through the API | pass | |
| `pg_dump -Fc`, uncompressed | pass | 163,654 bytes |
| The dump holds no plaintext document number | pass | The seed's numbers are `DEMO-..-2000` onwards |
| `pg_restore` into a new database | pass | 7.7 s |
| The `-Fc` dump does not carry the database `search_path` | pass | As ADR 0031 says |
| The copy is at the same Alembic revision | pass | 0023 (head) |
| Row counts match in every table | pass | 36 tables, 176 rows |
| RLS enabled and forced as in the source | pass | 32 tables forced; the 3 global catalog tables have no RLS |
| Policies match | pass | 34 policies |
| Table grants to the app roles match | pass | 1,752 grants |
| `search_path` set again on the copy | pass | `public, core, ai, personal` |
| Every encrypted field opens with the backed-up key | pass | 32 encrypted fields |
| A wrong key opens nothing | pass | |
| Sign-in and the household work on the copy | pass | 1 household, 3 members |

The first run that day reported 14 of 15. The RLS step wrongly expected forced RLS on the global catalog tables too. The script was corrected to exempt those three documented tables, and the second run passed.

## What this drill does not cover

These parts of W39 need the user:

- **Neon's own backups.** Point-in-time restore and branch restore on the live Neon project have not been tried. They need the user's Neon account. A Neon branch is the safer first step (see `SPIDY_DEPLOYMENT_GUIDE.md`).
- **A production environment, billing and a paid beta.**
- **Timings at production size.** 176 rows say nothing about restore time for a real database.
