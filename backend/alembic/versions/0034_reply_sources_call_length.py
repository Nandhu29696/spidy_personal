"""Web sources kept with SPIDY's replies, and the length of live voice calls.

- `conversation_messages.sources` (JSON, nullable): on SPIDY's reply only, the public
  web pages a web_research answer came from ([{title, url}], at most 6), so the app's
  "Sources from the web" still shows after a reload. NULL for every existing row.
- `conversations.call_seconds` (integer, nullable): how long a live voice call
  (channel "voice", ADR 0056) lasted, shown in the chat list. NULL for typed chats.
- Both are new nullable columns: no existing data changes, and the tables' row-level
  security and grants cover them as they cover the other columns.

Revision ID: 0034
Revises: 0033
Create Date: 2026-12-19 22:00:00
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

from app.db.schemas import table_schema

revision: str = '0034'
down_revision: Union[str, None] = '0033'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _schema(table: str) -> str | None:
    return table_schema(table, op.get_bind().dialect.name)


def upgrade() -> None:
    with op.batch_alter_table('conversation_messages', schema=_schema('conversation_messages')) as batch:
        batch.add_column(sa.Column('sources', sa.JSON(), nullable=True))
    with op.batch_alter_table('conversations', schema=_schema('conversations')) as batch:
        batch.add_column(sa.Column('call_seconds', sa.Integer(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table('conversations', schema=_schema('conversations')) as batch:
        batch.drop_column('call_seconds')
    with op.batch_alter_table('conversation_messages', schema=_schema('conversation_messages')) as batch:
        batch.drop_column('sources')
