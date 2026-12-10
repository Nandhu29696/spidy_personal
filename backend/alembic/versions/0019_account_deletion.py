"""Account deletion: users.deleted_at and the daily purge (blueprint §10.9, §12.9 DC1; ADR 0032).

- `users.deleted_at`: when the account was deleted (status `deleted`). The
  account is closed at once and erased by the `account_purge` job 30 days later.
- `account_purge`: a daily system schedule, 03:45 Asia/Dubai.
- PostgreSQL: the users policy also lets the worker see and delete accounts
  whose status is `deleted`, and nothing else. Deleting the row removes the
  account's data through `ON DELETE CASCADE`; referential actions are not
  subject to RLS.
- The separate worker role (ADR 0021) gets the columns the purge reads and
  DELETE on users; `app_grant_worker_role()` now grants them too.

Revision ID: 0019
Revises: 0018
Create Date: 2026-12-11 14:00:00
"""
import importlib.util
import uuid
from pathlib import Path
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

from app.core.time import utcnow
from app.worker.cron import next_run


revision: str = '0019'
down_revision: Union[str, None] = '0018'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

ROLE = "spidy_personal_worker"
CRON, TZ = "45 3 * * *", "Asia/Dubai"
USER, AUTH, WORKER = "app_current_user()", "app_is_auth()", "app_is_worker()"
OLD_SCOPE = f"id = {USER} OR {AUTH}"
NEW_SCOPE = f"id = {USER} OR {AUTH} OR ({WORKER} AND status = 'deleted')"
PURGE_GRANTS = ["GRANT SELECT (id, status, deleted_at) ON users", "GRANT DELETE ON users"]

_schedules = sa.table(
    'schedules',
    sa.column('id', sa.Uuid()), sa.column('tenant_id', sa.Uuid()), sa.column('user_id', sa.Uuid()),
    sa.column('kind', sa.String()), sa.column('cron', sa.String()), sa.column('timezone', sa.String()),
    sa.column('next_run_at', sa.DateTime(timezone=True)), sa.column('enabled', sa.Boolean()),
)


def _worker_grants() -> list[str]:
    """0012's grants, frozen there; this revision adds the purge's."""
    spec = importlib.util.spec_from_file_location("m0012", Path(__file__).with_name("0012_worker_role.py"))
    m0012 = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m0012)
    return list(m0012.GRANTS)


def _grant_function(grants: list[str]) -> str:
    lines = "\n".join(f"            {g} TO {ROLE};" for g in grants)
    return f"""
        CREATE OR REPLACE FUNCTION app_grant_worker_role() RETURNS void LANGUAGE plpgsql AS $fn$
        BEGIN
            EXECUTE format('GRANT USAGE ON SCHEMA %I TO {ROLE}', current_schema());
{lines}
        END $fn$
    """


def _users_policy(scope: str) -> None:
    op.execute("DROP POLICY IF EXISTS p_users__scope ON users")
    op.execute(f"CREATE POLICY p_users__scope ON users USING ({scope}) WITH CHECK ({scope})")


def upgrade() -> None:
    pg = op.get_bind().dialect.name == "postgresql"
    op.add_column('users', sa.Column('deleted_at', sa.DateTime(timezone=True), nullable=True))
    if pg:  # schedules: the worker's rows; this session is the owner, not the worker.
        op.execute("ALTER TABLE schedules NO FORCE ROW LEVEL SECURITY")
    op.bulk_insert(_schedules, [{"id": uuid.uuid4(), "tenant_id": None, "user_id": None, "kind": "account_purge",
                                 "cron": CRON, "timezone": TZ, "next_run_at": next_run(CRON, TZ, utcnow()),
                                 "enabled": True}])
    if not pg:
        return
    op.execute("ALTER TABLE schedules FORCE ROW LEVEL SECURITY")
    _users_policy(NEW_SCOPE)
    op.execute(_grant_function(_worker_grants() + PURGE_GRANTS))
    op.execute(f"DO $$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{ROLE}') "
               f"THEN PERFORM app_grant_worker_role(); END IF; END $$")


def downgrade() -> None:
    pg = op.get_bind().dialect.name == "postgresql"
    if pg:
        op.execute(f"""
            DO $$ BEGIN
                IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{ROLE}') THEN
                    REVOKE DELETE ON users FROM {ROLE};
                    REVOKE SELECT (id, status, deleted_at) ON users FROM {ROLE};
                END IF;
            END $$
        """)
        op.execute(_grant_function(_worker_grants()))
        _users_policy(OLD_SCOPE)
        op.execute("ALTER TABLE schedules NO FORCE ROW LEVEL SECURITY")
    op.execute("DELETE FROM schedules WHERE kind = 'account_purge'")
    if pg:
        op.execute("ALTER TABLE schedules FORCE ROW LEVEL SECURITY")
    with op.batch_alter_table('users') as batch:
        batch.drop_column('deleted_at')
