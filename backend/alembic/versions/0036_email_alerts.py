"""Email alerts to the person's own verified address (ADR 0067).

- `delivery_addresses.alerts_since`: alerts are on since this time; NULL is off.
- `notifications.emailed_at`: set once a notification was in an alert email, or when
  alerts were switched on, so a digest only carries what is new.
- `alert_emails`: one row per alert email (sample, digest or approval waiting), for the
  daily limit and so an approval is emailed once (`dedupe_key`). Schema `personal`,
  forced RLS on the user's own rows, as 0031.
- The worker role gets what the `alert_email` job reads and writes. (`pack_delivery`,
  0031, was never granted its tables either; that is noted in ADR 0067, not changed here.)
- Downgrade drops the table and the columns and puts the grants back as 0035 left them.

Revision ID: 0036
Revises: 0035
Create Date: 2026-12-22 18:00:00
"""
import importlib.util
from pathlib import Path
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

from app.db.schemas import table_schema


revision: str = '0036'
down_revision: Union[str, None] = '0035'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

USER = "app_current_user()"
ALERT_GRANTS = [
    "GRANT SELECT (id, user_id, channel, address, verified_at, alerts_since) ON delivery_addresses",  # not the code
    "GRANT SELECT, INSERT ON alert_emails",                             # the log and its daily limit
    "GRANT UPDATE (emailed_at) ON notifications",                       # marks what it emailed
    "GRANT SELECT (id, user_id, tool_id, status, expires_at) ON pending_actions",  # approval waiting; never args
]


def _load(name: str, filename: str):
    spec = importlib.util.spec_from_file_location(name, Path(__file__).with_name(filename))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _grants_before() -> list[str]:
    """The worker role's grants as 0035 left them."""
    m35 = _load("m0035", "0035_memory_privacy.py")
    return m35._grants_before() + m35.PURGE_GRANTS


def _apply(grants: list[str]) -> None:
    m19 = _load("m0019", "0019_account_deletion.py")
    op.execute(m19._grant_function(grants))
    op.execute(f"DO $$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{m19.ROLE}') "
               f"THEN PERFORM app_grant_worker_role(); END IF; END $$")


def upgrade() -> None:
    dialect = op.get_bind().dialect.name
    op.add_column('delivery_addresses', sa.Column('alerts_since', sa.DateTime(timezone=True), nullable=True),
                  schema=table_schema('delivery_addresses', dialect))
    op.add_column('notifications', sa.Column('emailed_at', sa.DateTime(timezone=True), nullable=True),
                  schema=table_schema('notifications', dialect))
    op.create_table(
        'alert_emails',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('user_id', sa.Uuid(), nullable=False),
        sa.Column('kind', sa.String(length=16), nullable=False),
        sa.Column('masked_to', sa.String(length=320), nullable=False),
        sa.Column('status', sa.String(length=16), nullable=False),
        sa.Column('items', sa.Integer(), nullable=False),
        sa.Column('detail', sa.String(length=300), nullable=True),
        sa.Column('dedupe_key', sa.String(length=120), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("kind IN ('sample', 'digest', 'approval')", name='ck_alert_emails__kind'),
        sa.CheckConstraint("status IN ('sent', 'mock', 'failed')", name='ck_alert_emails__status'),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('dedupe_key', name='uq_alert_emails__dedupe_key'),
        schema=table_schema('alert_emails', dialect),
    )
    op.create_index('ix_alert_emails__user_id_created_at', 'alert_emails', ['user_id', 'created_at'], unique=False,
                    schema=table_schema('alert_emails', dialect))
    if dialect != "postgresql":
        return
    op.execute("ALTER TABLE alert_emails ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE alert_emails FORCE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY p_alert_emails__own ON alert_emails USING (user_id = {USER}) "
               f"WITH CHECK (user_id = {USER})")
    _apply(_grants_before() + ALERT_GRANTS)


def downgrade() -> None:
    dialect = op.get_bind().dialect.name
    if dialect == "postgresql":
        m19 = _load("m0019", "0019_account_deletion.py")
        op.execute(f"DO $$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{m19.ROLE}') THEN "
                   "REVOKE UPDATE (emailed_at) ON notifications FROM " + m19.ROLE + "; "
                   "REVOKE ALL ON delivery_addresses, pending_actions FROM " + m19.ROLE + "; END IF; END $$")
        _apply(_grants_before())
    op.drop_index('ix_alert_emails__user_id_created_at', table_name='alert_emails',
                  schema=table_schema('alert_emails', dialect))
    op.drop_table('alert_emails', schema=table_schema('alert_emails', dialect))  # its policy goes with it
    op.drop_column('notifications', 'emailed_at', schema=table_schema('notifications', dialect))
    op.drop_column('delivery_addresses', 'alerts_since', schema=table_schema('delivery_addresses', dialect))
