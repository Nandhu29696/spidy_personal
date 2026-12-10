"""usage_records (blueprint §7.5, §12.3 `core.usage_records`, §21.3; ADR 0030).

- `usage_records`: one row per model call, metered by the Model Gateway:
  tokens in and out, cost in USD from the list price, latency, the run it
  belongs to (`execution_id`) and its kind (agent turn, document read, ...).
- RLS (forced), append-only: rows are read and added in the household's
  scope, or as the user's own when there is no household yet. There is no
  update or delete policy, so the app role can do neither.

Revision ID: 0017
Revises: 0016
Create Date: 2026-12-10 23:45:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '0017'
down_revision: Union[str, None] = '0016'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

USER = "app_current_user()"
TENANT = "app_current_tenant()"


def upgrade() -> None:
    op.create_table(
        'usage_records',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('tenant_id', sa.Uuid(), nullable=True),
        sa.Column('user_id', sa.Uuid(), nullable=False),
        sa.Column('execution_id', sa.Uuid(), nullable=False),
        sa.Column('kind', sa.String(length=24), nullable=False),
        sa.Column('model_id', sa.String(length=64), nullable=False),
        sa.Column('tokens_in', sa.Integer(), nullable=False),
        sa.Column('tokens_out', sa.Integer(), nullable=False),
        sa.Column('cost_usd', sa.Numeric(precision=12, scale=6), nullable=False),
        sa.Column('price_known', sa.Boolean(), nullable=False),
        sa.Column('latency_ms', sa.Integer(), nullable=False),
        sa.Column('occurred_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("kind IN ('agent_turn', 'document_read', 'embedding', 'stt')", name='ck_usage_records__kind'),
        sa.ForeignKeyConstraint(['tenant_id'], ['family_groups.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_usage_records__tenant_id_occurred_at', 'usage_records', ['tenant_id', 'occurred_at'])
    op.create_index('ix_usage_records__user_id_occurred_at', 'usage_records', ['user_id', 'occurred_at'])
    if op.get_bind().dialect.name == "postgresql":
        op.execute("ALTER TABLE usage_records ENABLE ROW LEVEL SECURITY")
        op.execute("ALTER TABLE usage_records FORCE ROW LEVEL SECURITY")
        scope = f"(tenant_id = {TENANT} OR (tenant_id IS NULL AND user_id = {USER}))"
        op.execute(f"CREATE POLICY p_usage_records__read ON usage_records FOR SELECT USING {scope}")
        op.execute(f"CREATE POLICY p_usage_records__add ON usage_records FOR INSERT "
                   f"WITH CHECK (user_id = {USER} AND {scope})")


def downgrade() -> None:
    op.drop_index('ix_usage_records__user_id_occurred_at', table_name='usage_records')
    op.drop_index('ix_usage_records__tenant_id_occurred_at', table_name='usage_records')
    op.drop_table('usage_records')  # its policies go with it
