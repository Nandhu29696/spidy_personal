"""jobs, schedules, domain_events (outbox) and notifications (blueprint §11.12,
§12.3; ADR 0012), with RLS on PostgreSQL.

RLS:
- `app_is_worker()` reads the transaction-local setting `app.worker`, which
  only the worker process sets. Unset means false: fail closed.
- jobs: the worker only. schedules and domain_events: the worker, or the
  household in scope (the API writes them with the change). notifications:
  the household and its owner. idempotency_keys: also the worker, for the
  expiry sweep.

Backfill: every existing household gets its daily expiry-scan schedule, and
one system schedule sweeps expired idempotency keys. On PostgreSQL, FORCE RLS
on `companies` is lifted only inside this transaction to list the households
(as in 0005), then restored.

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-10 18:00:00
"""
import uuid
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

from app.core.time import utcnow
from app.worker.cron import next_run


revision: str = '0007'
down_revision: Union[str, None] = '0006'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

WORKER = "app_is_worker()"
TENANT = "app_current_tenant()"
USER = "app_current_user()"
POLICIES = {
    "jobs": WORKER,
    "schedules": f"{WORKER} OR tenant_id = {TENANT}",
    "domain_events": f"{WORKER} OR tenant_id = {TENANT}",
    "notifications": f"tenant_id = {TENANT} AND user_id = {USER}",
}
IDEM_BEFORE = f"user_id = {USER}"
IDEM_AFTER = f"user_id = {USER} OR {WORKER}"

_schedules = sa.table(
    'schedules',
    sa.column('id', sa.Uuid()), sa.column('tenant_id', sa.Uuid()), sa.column('user_id', sa.Uuid()),
    sa.column('kind', sa.String()), sa.column('cron', sa.String()), sa.column('timezone', sa.String()),
    sa.column('next_run_at', sa.DateTime(timezone=True)), sa.column('enabled', sa.Boolean()),
)


def _is_pg() -> bool:
    return op.get_bind().dialect.name == "postgresql"


def upgrade() -> None:
    op.create_table(
        'jobs',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('tenant_id', sa.Uuid(), nullable=True),
        sa.Column('kind', sa.String(length=64), nullable=False),
        sa.Column('payload', sa.JSON(), nullable=False),
        sa.Column('status', sa.String(length=16), nullable=False),
        sa.Column('run_after', sa.DateTime(timezone=True), nullable=False),
        sa.Column('attempts', sa.Integer(), nullable=False),
        sa.Column('max_attempts', sa.Integer(), nullable=False),
        sa.Column('locked_by', sa.String(length=128), nullable=True),
        sa.Column('locked_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('last_error', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column('finished_at', sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(['tenant_id'], ['companies.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_jobs__status_run_after', 'jobs', ['status', 'run_after'], unique=False)

    op.create_table(
        'schedules',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('tenant_id', sa.Uuid(), nullable=True),
        sa.Column('user_id', sa.Uuid(), nullable=True),
        sa.Column('kind', sa.String(length=64), nullable=False),
        sa.Column('cron', sa.String(length=64), nullable=False),
        sa.Column('timezone', sa.String(length=64), nullable=False),
        sa.Column('next_run_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('last_run_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('enabled', sa.Boolean(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(['tenant_id'], ['companies.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(op.f('ix_schedules_next_run_at'), 'schedules', ['next_run_at'], unique=False)

    op.create_table(
        'domain_events',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('tenant_id', sa.Uuid(), nullable=True),
        sa.Column('user_id', sa.Uuid(), nullable=True),
        sa.Column('aggregate', sa.String(length=64), nullable=False),
        sa.Column('aggregate_id', sa.Uuid(), nullable=True),
        sa.Column('type', sa.String(length=64), nullable=False),
        sa.Column('payload', sa.JSON(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column('dispatched_at', sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(['tenant_id'], ['companies.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_domain_events__undispatched', 'domain_events', ['dispatched_at', 'created_at'], unique=False)

    op.create_table(
        'notifications',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('tenant_id', sa.Uuid(), nullable=False),
        sa.Column('user_id', sa.Uuid(), nullable=False),
        sa.Column('kind', sa.String(length=32), nullable=False),
        sa.Column('title', sa.String(length=200), nullable=False),
        sa.Column('body', sa.String(length=500), nullable=False),
        sa.Column('link', sa.String(length=300), nullable=True),
        sa.Column('severity', sa.String(length=16), nullable=False),
        sa.Column('dedupe_key', sa.String(length=200), nullable=False),
        sa.Column('source_job_id', sa.Uuid(), nullable=True),
        sa.Column('read_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(['tenant_id'], ['companies.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('tenant_id', 'dedupe_key', name='uq_notifications__tenant_id_dedupe_key'),
    )
    op.create_index(op.f('ix_notifications_user_id'), 'notifications', ['user_id'], unique=False)

    # Backfill the schedules (before RLS is enabled on the new tables).
    pg = _is_pg()
    if pg:
        op.execute("ALTER TABLE companies NO FORCE ROW LEVEL SECURITY")
    households = op.get_bind().execute(sa.text("SELECT id, owner_user_id FROM companies")).all()
    if pg:
        op.execute("ALTER TABLE companies FORCE ROW LEVEL SECURITY")
    now = utcnow()
    # Raw rows hold UUID objects on PostgreSQL and hex strings on SQLite.
    rows = [{"id": uuid.uuid4(), "tenant_id": uuid.UUID(str(hid)), "user_id": uuid.UUID(str(owner)), "kind": "expiry_scan", "cron": "0 7 * * *",
             "timezone": "Asia/Dubai", "next_run_at": next_run("0 7 * * *", "Asia/Dubai", now), "enabled": True}
            for hid, owner in households]
    rows.append({"id": uuid.uuid4(), "tenant_id": None, "user_id": None, "kind": "idempotency_sweep",
                 "cron": "30 3 * * *", "timezone": "Asia/Dubai",
                 "next_run_at": next_run("30 3 * * *", "Asia/Dubai", now), "enabled": True})
    op.bulk_insert(_schedules, rows)

    if pg:
        op.execute("""
            CREATE OR REPLACE FUNCTION app_is_worker() RETURNS boolean LANGUAGE sql STABLE AS
            $$ SELECT coalesce(current_setting('app.worker', true), '') = 'on' $$
        """)
        for table, scope in POLICIES.items():
            op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
            op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
            op.execute(f"CREATE POLICY p_{table}__scope ON {table} USING ({scope}) WITH CHECK ({scope})")
        op.execute("DROP POLICY p_idempotency_keys__scope ON idempotency_keys")
        op.execute(f"CREATE POLICY p_idempotency_keys__scope ON idempotency_keys USING ({IDEM_AFTER}) WITH CHECK ({IDEM_AFTER})")


def downgrade() -> None:
    if _is_pg():
        op.execute("DROP POLICY p_idempotency_keys__scope ON idempotency_keys")
        op.execute(f"CREATE POLICY p_idempotency_keys__scope ON idempotency_keys USING ({IDEM_BEFORE}) WITH CHECK ({IDEM_BEFORE})")
        for table in reversed(list(POLICIES)):
            op.execute(f"DROP POLICY IF EXISTS p_{table}__scope ON {table}")
    op.drop_index(op.f('ix_notifications_user_id'), table_name='notifications')
    op.drop_table('notifications')
    op.drop_index('ix_domain_events__undispatched', table_name='domain_events')
    op.drop_table('domain_events')
    op.drop_index(op.f('ix_schedules_next_run_at'), table_name='schedules')
    op.drop_table('schedules')
    op.drop_index('ix_jobs__status_run_after', table_name='jobs')
    op.drop_table('jobs')
    if _is_pg():
        op.execute("DROP FUNCTION IF EXISTS app_is_worker()")
