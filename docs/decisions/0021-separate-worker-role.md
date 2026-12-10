# 0021. A separate worker role, `spidy_personal_worker`

- **Status:** Accepted (Phase 1, 10 Dec 2026). On 10 Dec 2026 the user said "continue with the next slice". The next open Phase 1 item was the separate worker role, which ADR 0012 and the slice 12 report left for later.
- **Phase:** 1 (§12.3: `jobs` and `domain_events`, "Worker role"; §12.7)

## Context

Since ADR 0012 the background worker sets a transaction-local flag, `app.worker`. The flag opens the worker-only tables to it:
- `jobs`;
- `schedules` and `domain_events` (the outbox) across every household;
- the expired rows of `idempotency_keys`.

Each household job then runs in that household's own scope.

The main application role sets that flag. The API also uses that role, and it reads and writes every table. So a bug or an injection in the API that sets `app.worker` would reach the job queue and every household's schedules and outbox.

The blueprint marks `jobs` and `domain_events` as "Worker role" tables. ADR 0020 gave sign-in its own role. This slice does the same for the worker.

## Decision

1. **A second, optional connection.**
   - `SPIDY_WORKER_DATABASE_URL` gives the worker its own engine (`WorkerSessionLocal`, a pool of 2 plus 2 overflow).
   - `get_worker_session_factory()` returns it, or the main sessions when it is unset.
   - Both the inline worker (`SPIDY_WORKER_MODE=inline`, as on Render) and `python -m app.worker` use it.
   - **Unset:** nothing changes.
2. **Migration `0012`.**
   - **The role:** creates `spidy_personal_worker NOLOGIN NOBYPASSRLS`. If the migrating role lacks CREATEROLE, the migration raises a NOTICE and carries on, as 0011 does.
   - **The grants:** `app_grant_worker_role()` grants exactly what `app/worker` uses:

     | Table | Grant | Used by |
     |---|---|---|
     | `jobs` | SELECT, INSERT; UPDATE of `status`, `run_after`, `attempts`, `locked_by`, `locked_at`, `last_error`, `finished_at` and `payload` | Enqueue, claim, finish and retry |
     | `schedules` | SELECT; UPDATE of `last_run_at` and `next_run_at` | Due schedules |
     | `domain_events` | SELECT; UPDATE of `dispatched_at` | The outbox |
     | `notifications` | SELECT, INSERT | The expiry scan, deduplicated |
     | `idempotency_keys` | SELECT of `user_id` and `expires_at`; DELETE | The expiry sweep. The stored responses stay unreadable |
     | `family_groups`, `family_members`, `documents` | SELECT | The expiry scan, inside the job's household scope |
     | `agent_events` | INSERT | The scan's trace step |

     There are no grants on:
     - users, devices, refresh tokens or passkeys;
     - tasks, calendar, shopping, expenses or budgets;
     - memory or messages;
     - pending actions.

     The role cannot update or delete household data.
   - **The flag check:** `app_is_worker()` now asks `app_worker_role_in_use()`, which is true when the role can log in. The flag then counts only for members of `spidy_personal_worker`. While the role cannot log in, the flag works as in ADR 0012.
   - **The downgrade:** restores the old function, revokes the grants and drops the two functions. It keeps the role, because roles belong to the whole cluster.
3. **RLS still applies to the worker role.** It is NOBYPASSRLS, so it sees household rows only in the job's household scope, and the job tables only with its flag. Without either it sees nothing.
4. **What stays as it was.**
   - The documents and members tables are granted whole, because the scan loads full rows through the ORM. The role can therefore read the ciphertext of document numbers and phones, but not decrypt it without `SPIDY_DATA_KEY`. Column limits there would need the scan to load fewer columns.
   - The blueprint's own table (§11.8) has the API and worker sharing `spidy_personal_app`. Here the worker has its own role, which follows the "Worker role" notes on `jobs` and `domain_events` and the least-privilege rule.

## Turning it on (Render and Neon, operator steps)

Run these as the database owner on Neon:

1. If the migration reported the NOTICE, create the role and grant to it:
   `CREATE ROLE spidy_personal_worker NOLOGIN NOBYPASSRLS; SELECT app_grant_worker_role();`
   Whether Neon's owner role has CREATEROLE is **not verified**. The role may have to be created in the Neon console first.
2. `ALTER ROLE spidy_personal_worker LOGIN PASSWORD '<new secret>';`
3. In Render, set `SPIDY_WORKER_DATABASE_URL` to a connection string for `spidy_personal_worker`, then redeploy.

Between steps 2 and 3 the worker finds nothing to do. Its flag no longer works on the main role, but the service does not use the new role yet. Due schedules wait and run once step 3 is deployed; nothing is lost. To turn it off, run `ALTER ROLE spidy_personal_worker NOLOGIN;` and remove the variable.

## Consequences

- With the role on, the API's role cannot see a job, a schedule or an outbox row of another household, even with the worker flag.
- The worker cannot read accounts, tokens, devices, money, memory or messages.
- The worker pool adds up to 4 connections, and the sign-in pool up to 5. Neon's connection limit for this project has not been checked.
- **Still open:**
  - turning both roles on in the Render demo (the operator steps here and in ADR 0020);
  - the `spidy_personal_migrator` and `ops_readonly` roles;
  - the schema move (§12.10).

## Verification (10 Dec 2026, local PostgreSQL 17, synthetic data)

- **`tests/test_isolation_pg.py::test_separate_worker_role`.** The test makes the role able to log in, then checks four things:
  - **The main role's flag stops working:** it sees no jobs, schedules or outbox rows, and a worker on the main role finds nothing to do.
  - **Two workers at once on the worker role complete everything:**
    - the due schedules;
    - the outbox event from a document save;
    - the expiry scans, after which both households have notifications;
    - the idempotency-key sweep.

    None failed or retried.
  - **The worker role is refused ("permission denied"), even with the flag and a household scope, on:**
    - users, devices and refresh tokens;
    - tasks, expenses, memories and messages;
    - stored idempotent responses;
    - updates to documents and households;
    - deletes of jobs and notifications.
  - **Scope still applies:** without the flag or a scope it sees nothing, and in one household's scope it sees only that household's documents.

  Afterwards the test turns the role off and checks that the flag path works again.
- **Migrations, as `spidy_owner`, a non-superuser without CREATEROLE:**
  - **Role absent:** base to head ran with the NOTICE, and `alembic check` is clean. The owner's flag path still works.
  - **Operator path:** the admin then created the role and the owner ran `SELECT app_grant_worker_role()`, which gave exactly the grants in the table above.
  - **Downgrade to 0011:** removes every table and column grant and both functions, restores the old `app_is_worker()`, and keeps the role.
  - **Re-upgrade:** grants again, and `alembic check` is clean.
  - **SQLite:** the revision is a no-op both ways.
