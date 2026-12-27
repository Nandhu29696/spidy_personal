"""The whole server's AI cost per day (ADR 0069).

- `ai_spend`: one row per metered model call (the Dubai day and its cost), written only while
  `SPIDY_AI_DAILY_BUDGET_USD` is set. It names no person and no household, so it is global with no RLS,
  and it stays when a demo account is erased: `usage_records` rows go with their household, so they
  can't show what the server spent today.

Revision ID: 0037
Revises: 0036
Create Date: 2026-12-27 12:00:00
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

from app.db.schemas import table_schema


revision: str = '0037'
down_revision: Union[str, None] = '0036'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    dialect = op.get_bind().dialect.name
    op.create_table(
        'ai_spend',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('day', sa.Date(), nullable=False),
        sa.Column('cost_usd', sa.Numeric(precision=12, scale=6), nullable=False),
        sa.PrimaryKeyConstraint('id'),
        schema=table_schema('ai_spend', dialect),
    )
    op.create_index('ix_ai_spend__day', 'ai_spend', ['day'], unique=False,
                    schema=table_schema('ai_spend', dialect))


def downgrade() -> None:
    dialect = op.get_bind().dialect.name
    op.drop_index('ix_ai_spend__day', table_name='ai_spend', schema=table_schema('ai_spend', dialect))
    op.drop_table('ai_spend', schema=table_schema('ai_spend', dialect))
