"""Usage rows for live two-way voice (ADR 0056).

- `usage_records.kind` may now also be `live_voice`: one or more rows per turn of a
  Gemini Live call, so each turn counts as one AI action against the allowance.
- Only the check constraint changes; no data is touched.
- Downgrade puts the 0032 list back (it fails if `live_voice` rows exist; delete them first).

Revision ID: 0033
Revises: 0032
Create Date: 2026-12-19 18:00:00
"""
from typing import Sequence, Union

from alembic import op

from app.db.schemas import table_schema

revision: str = '0033'
down_revision: Union[str, None] = '0032'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_OLD = "kind IN ('agent_turn', 'document_read', 'embedding', 'stt', 'speech')"
_NEW = "kind IN ('agent_turn', 'document_read', 'embedding', 'stt', 'speech', 'live_voice')"


def _swap(check: str) -> None:
    schema = table_schema('usage_records', op.get_bind().dialect.name)
    with op.batch_alter_table('usage_records', schema=schema) as batch_op:
        batch_op.drop_constraint('ck_usage_records__kind', type_='check')
        batch_op.create_check_constraint('ck_usage_records__kind', check)


def upgrade() -> None:
    _swap(_NEW)


def downgrade() -> None:
    _swap(_OLD)
