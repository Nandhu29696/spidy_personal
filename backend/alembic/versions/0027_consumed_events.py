"""The event bus: what a consumer has acted on (tracker W78, W79; ADR 0047).

With SPIDY_EVENT_BUS=kafka the worker relays the outbox to Kafka and the
notifications service runs the subscribers. Kafka delivers at least once, so
the service records each event id it acts on in `consumed_events`, in the same
transaction as the jobs the event makes; a second delivery finds the row and
is skipped.

- `consumed_events` (consumer, event_id) in schema `core` on PostgreSQL. RLS
  (forced): the worker only (`app_is_worker()`), as for `jobs`.
- The separate worker role (ADR 0021) gets SELECT and INSERT on it, through
  `app_grant_worker_role()` as in 0019 and 0020.

Revision ID: 0027
Revises: 0026
Create Date: 2026-12-11 23:30:00
"""
import importlib.util
from pathlib import Path
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

from app.db.schemas import table_schema


revision: str = '0027'
down_revision: Union[str, None] = '0026'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

BUS_GRANTS = ["GRANT SELECT, INSERT ON consumed_events"]


def _load(name: str, filename: str):
    spec = importlib.util.spec_from_file_location(name, Path(__file__).with_name(filename))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _grants_before() -> list[str]:
    """The worker role's grants as 0020 left them."""
    m19 = _load("m0019", "0019_account_deletion.py")
    m20 = _load("m0020", "0020_invitation_notice.py")
    return m19._worker_grants() + m19.PURGE_GRANTS + m20.NOTICE_GRANTS


def _apply(grants: list[str]) -> None:
    m19 = _load("m0019", "0019_account_deletion.py")
    op.execute(m19._grant_function(grants))
    op.execute(f"DO $$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{m19.ROLE}') "
               f"THEN PERFORM app_grant_worker_role(); END IF; END $$")


def upgrade() -> None:
    dialect = op.get_bind().dialect.name
    op.create_table(
        'consumed_events',
        sa.Column('consumer', sa.String(length=64), nullable=False),
        sa.Column('event_id', sa.Uuid(), nullable=False),
        sa.Column('consumed_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint('consumer', 'event_id'),
        schema=table_schema('consumed_events', dialect),
    )
    if dialect != "postgresql":
        return
    op.execute("ALTER TABLE consumed_events ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE consumed_events FORCE ROW LEVEL SECURITY")
    op.execute("CREATE POLICY p_consumed_events__worker ON consumed_events "
               "USING (app_is_worker()) WITH CHECK (app_is_worker())")
    _apply(_grants_before() + BUS_GRANTS)


def downgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        role = _load("m0019", "0019_account_deletion.py").ROLE
        op.execute(f"DO $$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{role}') "
                   f"THEN REVOKE ALL ON consumed_events FROM {role}; END IF; END $$")
        op.execute(_load("m0019", "0019_account_deletion.py")._grant_function(_grants_before()))
    op.drop_table('consumed_events')  # its policy goes with it
