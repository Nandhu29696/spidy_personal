"""Retrieval over household records, and pgvector where the database has it
(blueprint §7.6, §12.4; tracker W34, W77; ADR 0046).

- `item_embeddings`: one vector per task, calendar event or document and
  embeddings model, with the SHA-256 of the text it was made from. Created in
  schema `ai` on PostgreSQL. RLS (forced) scopes it to the household:
  `tenant_id = app_current_tenant()`. Which records a reader may see is
  decided when retrieving, as for the lists.
- pgvector, only on PostgreSQL and only where the `vector` extension is
  available (Supabase and Neon have it; the test and CI databases do not):
  the extension is created (in schema `extensions` when that exists, as on
  Supabase), and `memory_embeddings` and `item_embeddings` get an
  `embedding` column of type `vector`. A trigger fills it from the JSON
  `vector` on every insert or update, so the application writes JSON
  everywhere, and existing rows are filled now. No ANN index: vectors of
  different sizes share the column, and a household's rows are few enough
  for an exact scan. If creating the extension is refused, the migration
  goes on without it.

Revision ID: 0026
Revises: 0025
Create Date: 2026-12-11 23:00:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

from app.db.schemas import table_schema


revision: str = '0026'
down_revision: Union[str, None] = '0025'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

SCOPE = "tenant_id = app_current_tenant()"
VECTOR_TABLES = ("memory_embeddings", "item_embeddings")


def _vector_schema(bind) -> str | None:
    """Make the `vector` extension if the server offers it; return its schema, or None."""
    available = bind.execute(sa.text("SELECT 1 FROM pg_available_extensions WHERE name = 'vector'")).scalar()
    if not available:
        return None
    installed = bind.execute(sa.text(
        "SELECT n.nspname FROM pg_extension e JOIN pg_namespace n ON n.oid = e.extnamespace "
        "WHERE e.extname = 'vector'")).scalar()
    if installed:
        return installed
    wanted = "extensions" if bind.execute(sa.text(
        "SELECT 1 FROM pg_namespace WHERE nspname = 'extensions'")).scalar() else "public"
    try:
        with bind.begin_nested():
            bind.execute(sa.text(f"CREATE EXTENSION IF NOT EXISTS vector WITH SCHEMA {wanted}"))
    except sa.exc.DBAPIError:
        return None  # not allowed here: the JSON vectors and ranking in code carry on
    return wanted


def upgrade() -> None:
    bind = op.get_bind()
    dialect = bind.dialect.name
    op.create_table(
        'item_embeddings',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('tenant_id', sa.Uuid(), nullable=False),
        sa.Column('item_kind', sa.String(length=16), nullable=False),
        sa.Column('item_id', sa.Uuid(), nullable=False),
        sa.Column('model', sa.String(length=64), nullable=False),
        sa.Column('dims', sa.Integer(), nullable=False),
        sa.Column('content_hash', sa.String(length=64), nullable=False),
        sa.Column('vector', sa.JSON(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(['tenant_id'], ['family_groups.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('item_kind', 'item_id', 'model', name='uq_item_embeddings__item_model'),
        schema=table_schema('item_embeddings', dialect),
    )
    op.create_index(op.f('ix_item_embeddings_tenant_id'), 'item_embeddings', ['tenant_id'], unique=False)
    if dialect != "postgresql":
        return
    op.execute("ALTER TABLE item_embeddings ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE item_embeddings FORCE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY p_item_embeddings__scope ON item_embeddings USING ({SCOPE}) WITH CHECK ({SCOPE})")

    schema = _vector_schema(bind)
    if schema is None:
        return
    # SECURITY DEFINER with a fixed search_path: the app role needs no rights on
    # the extension's schema to write a row; the trigger casts for it.
    op.execute(f"""
        CREATE OR REPLACE FUNCTION app_embedding_from_json() RETURNS trigger
        LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, {schema} AS $$
        BEGIN
            NEW.embedding := replace(NEW.vector::text, ' ', '')::{schema}.vector;
            RETURN NEW;
        END $$""")
    for table in VECTOR_TABLES:
        op.execute(f"ALTER TABLE {table} ADD COLUMN embedding {schema}.vector")
        op.execute(f"CREATE TRIGGER t_{table}__embedding BEFORE INSERT OR UPDATE OF vector ON {table} "
                   "FOR EACH ROW EXECUTE FUNCTION app_embedding_from_json()")
        op.execute(f"UPDATE {table} SET embedding = replace(vector::text, ' ', '')::{schema}.vector")


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        for table in VECTOR_TABLES:
            op.execute(f"DROP TRIGGER IF EXISTS t_{table}__embedding ON {table}")
            op.execute(f"ALTER TABLE {table} DROP COLUMN IF EXISTS embedding")
        op.execute("DROP FUNCTION IF EXISTS app_embedding_from_json()")
        # The extension stays: other objects may use it, and it holds no data.
    op.drop_index(op.f('ix_item_embeddings_tenant_id'), table_name='item_embeddings')
    op.drop_table('item_embeddings')  # its policy goes with it
