"""the separate worker role, spidy_personal_worker (blueprint §12.3 jobs and
domain_events "Worker role", §12.7; ADR 0021). PostgreSQL only; on SQLite this
revision does nothing.

- Creates `spidy_personal_worker` NOLOGIN NOBYPASSRLS, if it is missing and
  this role may create roles. If it may not, the revision says so (NOTICE) and
  goes on, as 0011 does: the worker then keeps the main role and the flag.
- `app_grant_worker_role()` grants that role exactly what `app/worker` uses:
  the job tables, the expiry scan's reads (family groups, members, documents)
  and writes (notifications, agent events), and the idempotency-key sweep.
  Nothing on users, devices, tokens, tasks, money, memory or messages.
- `app_is_worker()` changes: once `spidy_personal_worker` can log in (an
  operator turns it on with `SPIDY_WORKER_DATABASE_URL`), the worker flag
  counts only for that role, so the API's role cannot reach the jobs table or
  every household's schedules and outbox even if the flag is set. While the
  role cannot log in, the flag works as before (ADR 0012).

Roles belong to the whole cluster, so the downgrade revokes the grants and
restores the old function but leaves the role itself.

Revision ID: 0012
Revises: 0011
Create Date: 2026-12-11 02:00:00
"""
from typing import Sequence, Union

from alembic import op


revision: str = '0012'
down_revision: Union[str, None] = '0011'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

ROLE = "spidy_personal_worker"
TABLES = ("jobs", "schedules", "domain_events", "notifications", "idempotency_keys", "family_groups",
          "family_members", "documents", "agent_events")

# Exactly what app/worker (runner.py, handlers.py) does as this role.
GRANTS = [
    "GRANT SELECT, INSERT ON jobs",                                     # claim, enqueue
    "GRANT UPDATE (status, run_after, attempts, locked_by, locked_at, last_error, finished_at, payload) ON jobs",
    "GRANT SELECT ON schedules",                                        # due schedules
    "GRANT UPDATE (last_run_at, next_run_at) ON schedules",
    "GRANT SELECT ON domain_events",                                    # the outbox
    "GRANT UPDATE (dispatched_at) ON domain_events",
    "GRANT SELECT, INSERT ON notifications",                            # expiry scan, deduplicated
    "GRANT SELECT (user_id, expires_at) ON idempotency_keys",           # the sweep; never the stored responses
    "GRANT DELETE ON idempotency_keys",
    "GRANT SELECT ON family_groups, family_members, documents",         # expiry scan, in the job's household
    "GRANT INSERT ON agent_events",                                     # the scan's trace step
]

OLD_IS_WORKER = "SELECT coalesce(current_setting('app.worker', true), '') = 'on'"
NEW_IS_WORKER = f"""SELECT CASE
        WHEN coalesce(current_setting('app.worker', true), '') <> 'on' THEN false
        WHEN NOT app_worker_role_in_use() THEN true
        ELSE pg_has_role(current_user, '{ROLE}', 'MEMBER')
    END"""


def upgrade() -> None:
    if op.get_bind().dialect.name != "postgresql":
        return
    op.execute(f"""
        DO $$ BEGIN
            IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{ROLE}') THEN
                BEGIN
                    CREATE ROLE {ROLE} NOLOGIN NOBYPASSRLS;
                EXCEPTION WHEN insufficient_privilege THEN
                    RAISE NOTICE '{ROLE} was not created: this role may not create roles. See ADR 0021.';
                END;
            END IF;
        END $$
    """)
    grants = "\n".join(f"            {g} TO {ROLE};" for g in GRANTS)
    op.execute(f"""
        CREATE OR REPLACE FUNCTION app_grant_worker_role() RETURNS void LANGUAGE plpgsql AS $fn$
        BEGIN
            EXECUTE format('GRANT USAGE ON SCHEMA %I TO {ROLE}', current_schema());
{grants}
        END $fn$
    """)
    op.execute(f"DO $$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{ROLE}') "
               f"THEN PERFORM app_grant_worker_role(); END IF; END $$")
    op.execute(f"""
        CREATE OR REPLACE FUNCTION app_worker_role_in_use() RETURNS boolean LANGUAGE sql STABLE AS
        $$ SELECT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{ROLE}' AND rolcanlogin) $$
    """)
    op.execute(f"CREATE OR REPLACE FUNCTION app_is_worker() RETURNS boolean LANGUAGE sql STABLE AS $$ {NEW_IS_WORKER} $$")


def downgrade() -> None:
    if op.get_bind().dialect.name != "postgresql":
        return
    op.execute(f"CREATE OR REPLACE FUNCTION app_is_worker() RETURNS boolean LANGUAGE sql STABLE AS $$ {OLD_IS_WORKER} $$")
    op.execute("DROP FUNCTION IF EXISTS app_worker_role_in_use()")
    tables = ", ".join(TABLES)
    op.execute(f"""
        DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{ROLE}') THEN
                REVOKE ALL ON {tables} FROM {ROLE};
                EXECUTE format('REVOKE USAGE ON SCHEMA %I FROM {ROLE}', current_schema());
            END IF;
        END $$
    """)
    op.execute("DROP FUNCTION IF EXISTS app_grant_worker_role()")
