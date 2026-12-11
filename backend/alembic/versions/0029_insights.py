"""SPIDY learns: insights (ADR 0049).

- `insights`: what SPIDY noticed in one person's household records (a bill
  repeated by hand, bills paid late, how long a renewal took), offered as a
  suggestion. Created in schema `ai` on PostgreSQL.
- RLS (forced): an insight is its person's alone, in the household it was
  found in: `tenant_id = app_current_tenant() AND user_id = app_current_user()`.
- The worker role gets nothing: insights are found when the person opens the
  app, never by a background job. Deleting the account or the household
  deletes them (FK cascade).

Revision ID: 0029
Revises: 0028
Create Date: 2026-12-12 14:00:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

from app.db.schemas import table_schema


revision: str = '0029'
down_revision: Union[str, None] = '0028'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

SCOPE = "tenant_id = app_current_tenant() AND user_id = app_current_user()"


def upgrade() -> None:
    dialect = op.get_bind().dialect.name
    op.create_table(
        'insights',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('tenant_id', sa.Uuid(), nullable=False),
        sa.Column('user_id', sa.Uuid(), nullable=False),
        sa.Column('kind', sa.String(length=24), nullable=False),
        sa.Column('key', sa.String(length=200), nullable=False),
        sa.Column('params', sa.JSON(), nullable=False),
        sa.Column('proposal', sa.JSON(), nullable=False),
        sa.Column('status', sa.String(length=16), nullable=False),
        sa.Column('task_id', sa.Uuid(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column('decided_at', sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("kind IN ('repeating_bill', 'late_payment', 'renewal_lead')", name='ck_insights__kind'),
        sa.CheckConstraint("status IN ('open', 'accepted', 'dismissed')", name='ck_insights__status'),
        sa.ForeignKeyConstraint(['tenant_id'], ['family_groups.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['task_id'], ['tasks.id'], ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('tenant_id', 'user_id', 'key', name='uq_insights__tenant_user_key'),
        schema=table_schema('insights', dialect),
    )
    op.create_index(op.f('ix_insights_tenant_id'), 'insights', ['tenant_id'], unique=False)
    if dialect != "postgresql":
        return
    op.execute("ALTER TABLE insights ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE insights FORCE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY p_insights__scope ON insights USING ({SCOPE}) WITH CHECK ({SCOPE})")


def downgrade() -> None:
    op.drop_index(op.f('ix_insights_tenant_id'), table_name='insights')
    op.drop_table('insights')  # its policy goes with it
