"""Memory embeddings (blueprint §12.4 `ai.memory_embeddings`, §7.6; ADR 0036).

- `memory_embeddings`: one vector per memory and embeddings model, with the
  SHA-256 of the text it was made from. Created in schema `ai` on
  PostgreSQL. The vector is JSON, not a pgvector column (DIS-15).
- Deleting a memory deletes its vectors (FK cascade).
- RLS (forced): a vector is its owner's alone, in the household it belongs
  to: `tenant_id = app_current_tenant() AND owner_user_id = app_current_user()`.
  Nothing is backfilled: vectors are made when recall first needs them.

Revision ID: 0022
Revises: 0021
Create Date: 2026-12-11 21:00:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

from app.db.schemas import table_schema


revision: str = '0022'
down_revision: Union[str, None] = '0021'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

SCOPE = "tenant_id = app_current_tenant() AND owner_user_id = app_current_user()"


def upgrade() -> None:
    dialect = op.get_bind().dialect.name
    op.create_table(
        'memory_embeddings',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('memory_id', sa.Uuid(), nullable=False),
        sa.Column('tenant_id', sa.Uuid(), nullable=False),
        sa.Column('owner_user_id', sa.Uuid(), nullable=False),
        sa.Column('model', sa.String(length=64), nullable=False),
        sa.Column('dims', sa.Integer(), nullable=False),
        sa.Column('content_hash', sa.String(length=64), nullable=False),
        sa.Column('vector', sa.JSON(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(['memory_id'], ['memory_records.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['tenant_id'], ['family_groups.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['owner_user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('memory_id', 'model', name='uq_memory_embeddings__memory_id_model'),
        schema=table_schema('memory_embeddings', dialect),
    )
    op.create_index(op.f('ix_memory_embeddings_memory_id'), 'memory_embeddings', ['memory_id'], unique=False)
    op.create_index(op.f('ix_memory_embeddings_tenant_id'), 'memory_embeddings', ['tenant_id'], unique=False)
    if dialect != "postgresql":
        return
    op.execute("ALTER TABLE memory_embeddings ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE memory_embeddings FORCE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY p_memory_embeddings__scope ON memory_embeddings USING ({SCOPE}) WITH CHECK ({SCOPE})")


def downgrade() -> None:
    op.drop_index(op.f('ix_memory_embeddings_tenant_id'), table_name='memory_embeddings')
    op.drop_index(op.f('ix_memory_embeddings_memory_id'), table_name='memory_embeddings')
    op.drop_table('memory_embeddings')  # its policy goes with it
