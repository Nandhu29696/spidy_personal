# 0009. Phase 1 starts with tenant isolation on PostgreSQL

- **Status:** Accepted (Phase 1, 10 Dec 2026). The user said "start phase 1" on 10 Dec 2026, after Phase 2 (ADR 0007).
- **Phase:** 1

## Context

The Phase 1 gate (blueprint §24.4, §25.5 "Before any real user data") needs three things:

- the isolation suite on PostgreSQL with RLS forced;
- DC2 fields encrypted;
- Render retired.

Several Phase 1 deliverables need things this build does not have yet:

| Deliverable | Needs |
|---|---|
| Azure UAE North staging, Terraform, Key Vault, Blob | An Azure subscription. Hosting stays on Render and Neon until the user chooses otherwise (build prompt) |
| `spidy_engine` package shared with SPIDY Business | The Business repository |
| Android Keystore key, biometric confirm key | The physical phone and an Expo dev build with a native module |
| Model Gateway with the Stable `claude-haiku-5-5` fallback | An Anthropic API key (none is configured) |

So Phase 1 runs in slices, starting with what can be built and tested here:

1. **Tenant isolation (this ADR).**
2. Field-level envelope encryption for DC2, with a local key provider behind an interface that Key Vault can replace later.
3. Problem Details errors and `Idempotency-Key`.
4. The outbox, the Postgres job table, a worker and the scheduled expiry scan.
5. CI (tests on SQLite and PostgreSQL).

## Decision

1. **RLS on PostgreSQL, fail closed** (§12.7). Migration `0004` enables and **forces** RLS on 15 tables, with one policy each (`USING` and `WITH CHECK` the same):
   - **household tables** (`employees`, `employee_documents` through its member, `tasks`, `calendar_events`, `shopping_lists`, `shopping_list_items`, `expenses`, `budgets`, `memory_records`) by `app_current_tenant()`;
   - **the household root** (`companies`) by owner, because membership is ownership today;
   - **user content** (`reminders`, `pending_actions`, `agent_events`, `conversation_messages`, `consents`) by `app_current_user()`.
   On SQLite the migration does nothing.
2. **The context is transaction-local and re-applied.** `app/db/tenancy.py` keeps the user and tenant ids on the session and runs `set_config(..., true)` at the start of **every** transaction (an `after_begin` listener), because request handlers commit more than once. Transaction-local settings are also safe behind a transaction-pooling proxy such as Neon's.
3. **Where the context is set:**
   - after the bearer token is checked (`get_current_user`): the user, and the user's first household as the tenant;
   - `owned_household`: the household in the path, after the ownership check;
   - the MCP endpoint, after its token check;
   - the demo seed, right after it creates the household;
   - the SSE route copies the request's scope into each poll session.
4. **The tenant column keeps its built name for now** (`household_id`, `company_id`). Renaming it to `tenant_id` and moving tables into the `core`, `ai` and `personal` schemas (§12.10, DIS-01) is a later expand-and-contract step. The policies do not depend on the column's name.
5. **Identity tables are not covered yet:** `users`, `devices`, `refresh_tokens`, `oauth_accounts`, `passkeys`. Sign-in and the device-signature check read them before a user context exists. They need the separate `spidy_personal_auth` role from §12.7, which is a later slice. The isolation test fails if a new table is neither protected nor on this list.
6. **The app role must not bypass RLS.** It must be a NOBYPASSRLS role that is not a superuser. The test checks this.
7. **The isolation suite runs on a real PostgreSQL**: `backend/tests/test_isolation_pg.py`, skipped unless `SPIDY_TEST_PG_ADMIN_URL` and `SPIDY_TEST_PG_APP_URL` are set. It covers:
   - the RLS flags on every table;
   - the app role's attributes;
   - two households through the API (404s, no cross-visibility in any table, a refused cross-tenant insert, fail-closed with no scope);
   - an agent turn, an L2 approval and the SSE stream, all running as the app role.

## Running the suite locally

The local cluster lives on D: and listens on 127.0.0.1:55432 with `trust` auth (local test data only). It uses the PostgreSQL 17 binaries already on the machine.

```sh
# once
"C:/Program Files/PostgreSQL/17/bin/initdb.exe" -D D:/spidy-pg/data -U spidy --auth=trust -E UTF8 --locale=C
# add to D:/spidy-pg/data/postgresql.conf: listen_addresses = '127.0.0.1' and port = 55432
"C:/Program Files/PostgreSQL/17/bin/pg_ctl.exe" -D D:/spidy-pg/data -l D:/spidy-pg/server.log start
psql -h 127.0.0.1 -p 55432 -U spidy -d postgres -c "create database spidy_test" \
     -c "create role spidy_app login password 'local-test-only' nosuperuser nobypassrls"

# each run (from backend/)
SPIDY_TEST_PG_ADMIN_URL=postgresql+asyncpg://spidy@127.0.0.1:55432/spidy_test \
SPIDY_TEST_PG_APP_URL=postgresql+asyncpg://spidy_app:local-test-only@127.0.0.1:55432/spidy_test \
.venv/Scripts/python -m pytest -q tests/test_isolation_pg.py
```

The suite drops and re-creates the `public` schema of that test database on every run.

## Consequences

- **Render and Neon:** migration 0004 runs at container start, as today. The app sets its context on every transaction, so it works whether or not Neon's role is subject to RLS. If that role bypasses RLS, the repository filters remain the only layer there. The demo holds synthetic data only.
- **Future migrations** that touch rows must run as a role that bypasses RLS (the migrator), or set a context first.
- **GATE-3 is not met yet.** DC2 encryption and retiring Render are still open, and the identity tables are not covered.
