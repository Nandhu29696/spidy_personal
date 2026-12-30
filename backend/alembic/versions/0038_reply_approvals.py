"""The approvals SPIDY's reply asked for, kept with the reply.

- `conversation_messages.action_ids` (JSON, nullable): on SPIDY's reply only, the ids of the
  `pending_actions` it created. The chat shows each one's real state (waiting, approved,
  declined, expired) from that table; before, "Waiting for your approval" was saved as text
  and never changed. NULL for every existing row.
- A new nullable column: no existing data changes, and the table's row-level security and
  grants cover it as they cover the other columns.

Revision ID: 0038
Revises: 0037
Create Date: 2026-12-30 12:00:00
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

from app.db.schemas import table_schema

revision: str = '0038'
down_revision: Union[str, None] = '0037'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _schema(table: str) -> str | None:
    return table_schema(table, op.get_bind().dialect.name)


def upgrade() -> None:
    with op.batch_alter_table('conversation_messages', schema=_schema('conversation_messages')) as batch:
        batch.add_column(sa.Column('action_ids', sa.JSON(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table('conversation_messages', schema=_schema('conversation_messages')) as batch:
        batch.drop_column('action_ids')
