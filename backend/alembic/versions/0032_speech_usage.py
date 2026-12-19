"""Usage rows for SPIDY's natural speaking voice (ADR 0055).

- `usage_records.kind` may now also be `speech`: one row per reply read aloud by the
  text-to-speech model, so it counts against the household's monthly AI allowance.
- Only the check constraint changes; no data is touched.
- Downgrade puts the old list back (it fails if `speech` rows exist; delete them first).

Revision ID: 0032
Revises: 0031
Create Date: 2026-12-19 12:00:00
"""
from typing import Sequence, Union

from alembic import op

from app.db.schemas import table_schema

revision: str = '0032'
down_revision: Union[str, None] = '0031'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_OLD = "kind IN ('agent_turn', 'document_read', 'embedding', 'stt')"
_NEW = "kind IN ('agent_turn', 'document_read', 'embedding', 'stt', 'speech')"


def _swap(check: str) -> None:
    schema = table_schema('usage_records', op.get_bind().dialect.name)
    with op.batch_alter_table('usage_records', schema=schema) as batch_op:
        batch_op.drop_constraint('ck_usage_records__kind', type_='check')
        batch_op.create_check_constraint('ck_usage_records__kind', check)


def upgrade() -> None:
    _swap(_NEW)


def downgrade() -> None:
    _swap(_OLD)
