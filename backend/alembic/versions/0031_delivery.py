"""Sending after approval: the person's own verified address, and one row per send (ADR 0054).

- `delivery_addresses`: where SPIDY may send this person's own approved items; one per
  channel (email only for now); a hash of the pending code, never the code.
- `deliveries`: one row per send of one approved action, unique `dedupe_key`
  (`email:<action id>`), so an approved pack is emailed at most once.
- `calendar_connections`: the person's own Google Calendar; the refresh token sealed with
  the household data key, a pending connect's `state` kept only as a hash.
- Created in schema `personal` on PostgreSQL, with forced RLS: the user's own rows,
  `user_id = app_current_user()`, as in 0024, 0025 and 0030.
- Downgrade drops the tables.

Revision ID: 0031
Revises: 0030
Create Date: 2026-12-17 12:00:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

from app.db.schemas import table_schema


revision: str = '0031'
down_revision: Union[str, None] = '0030'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

USER = "app_current_user()"
TABLES = ("delivery_addresses", "deliveries", "calendar_connections")


def upgrade() -> None:
    dialect = op.get_bind().dialect.name

    op.create_table(
        'delivery_addresses',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('user_id', sa.Uuid(), nullable=False),
        sa.Column('channel', sa.String(length=16), nullable=False),
        sa.Column('address', sa.String(length=320), nullable=False),
        sa.Column('verified_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('code_sha256', sa.String(length=64), nullable=True),
        sa.Column('code_expires_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('code_attempts', sa.Integer(), nullable=False),
        sa.Column('codes_window_start', sa.DateTime(timezone=True), nullable=True),
        sa.Column('codes_sent', sa.Integer(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("channel IN ('email')", name='ck_delivery_addresses__channel'),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('user_id', 'channel', name='uq_delivery_addresses__user_id_channel'),
        schema=table_schema('delivery_addresses', dialect),
    )

    op.create_table(
        'deliveries',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('user_id', sa.Uuid(), nullable=False),
        sa.Column('action_id', sa.Uuid(), nullable=False),
        sa.Column('channel', sa.String(length=16), nullable=False),
        sa.Column('masked_to', sa.String(length=320), nullable=False),
        sa.Column('status', sa.String(length=16), nullable=False),
        sa.Column('detail', sa.String(length=300), nullable=True),
        sa.Column('dedupe_key', sa.String(length=120), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("status IN ('sent', 'mock', 'failed', 'skipped')", name='ck_deliveries__status'),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['action_id'], ['pending_actions.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('dedupe_key', name='uq_deliveries__dedupe_key'),
        schema=table_schema('deliveries', dialect),
    )
    op.create_index('ix_deliveries__user_id', 'deliveries', ['user_id'], unique=False)

    op.create_table(
        'calendar_connections',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('user_id', sa.Uuid(), nullable=False),
        sa.Column('tenant_id', sa.Uuid(), nullable=False),
        sa.Column('provider', sa.String(length=16), nullable=False),
        sa.Column('status', sa.String(length=16), nullable=False),
        sa.Column('account_email', sa.String(length=320), nullable=True),
        sa.Column('refresh_token_enc', sa.LargeBinary(), nullable=True),
        sa.Column('state_sha256', sa.String(length=64), nullable=True),
        sa.Column('state_expires_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('connected_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("provider IN ('google')", name='ck_calendar_connections__provider'),
        sa.CheckConstraint("status IN ('pending', 'connected', 'needs_reconnect')",
                           name='ck_calendar_connections__status'),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['tenant_id'], ['family_groups.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('user_id', 'provider', name='uq_calendar_connections__user_id_provider'),
        schema=table_schema('calendar_connections', dialect),
    )

    if dialect != "postgresql":
        return
    for table in TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY p_{table}__own ON {table} USING (user_id = {USER}) WITH CHECK (user_id = {USER})")


def downgrade() -> None:
    op.drop_table('calendar_connections')
    op.drop_index('ix_deliveries__user_id', table_name='deliveries')
    op.drop_table('deliveries')
    op.drop_table('delivery_addresses')  # their policies go with them
