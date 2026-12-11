"""Ranking stored vectors with pgvector when the database has it (ADR 0046).

Migration 0026 adds an `embedding` column of pgvector's type to
`memory_embeddings` and `item_embeddings` where the `vector` extension is
available, filled by a trigger from the JSON `vector`. When it is there,
`nearest` asks PostgreSQL for the closest vectors by cosine distance (`<=>`).
Elsewhere (SQLite, a PostgreSQL without pgvector) `pgvector_schema` returns
None and the callers rank in code, as before.

Only rows whose `content_hash` matches the record's current text are ranked,
so a vector made from an older version of a record is never used.
"""

import uuid

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

_schema_of: dict[str, str | None] = {}  # per database, for the life of the process


async def pgvector_schema(db: AsyncSession) -> str | None:
    """The schema of the `vector` extension when this database's embedding
    tables have pgvector columns; None otherwise."""
    bind = db.get_bind()
    if bind.dialect.name != "postgresql":
        return None
    engine = getattr(bind, "engine", bind)
    key = engine.url.render_as_string(hide_password=True)
    if key not in _schema_of:
        _schema_of[key] = (await db.execute(text(
            "SELECT n.nspname FROM pg_extension e JOIN pg_namespace n ON n.oid = e.extnamespace "
            "WHERE e.extname = 'vector' AND EXISTS (SELECT 1 FROM information_schema.columns "
            "WHERE table_name = 'item_embeddings' AND column_name = 'embedding')"))).scalar()
    return _schema_of[key]


def forget_schema() -> None:
    """For tests: look again on the next call."""
    _schema_of.clear()


def _literal(vector: list[float]) -> str:
    return "[" + ",".join(repr(float(v)) for v in vector) + "]"


async def nearest(db: AsyncSession, schema: str, *, table: str, id_column: str,
                  current: dict[uuid.UUID, str], model: str, query: list[float],
                  min_similarity: float, limit: int) -> list[tuple[uuid.UUID, float]]:
    """(record id, cosine similarity) for the records in `current` (id to the
    hash of its current text), closest first, at least `min_similarity`."""
    if not current:
        return []
    ids = list(current)
    # The query goes as text and is cast on the server: asyncpg has no codec for pgvector's type.
    distance = f"t.embedding OPERATOR({schema}.<=>) CAST(CAST(:q AS text) AS {schema}.vector)"
    rows = (await db.execute(text(f"""
        SELECT t.{id_column} AS id, 1 - ({distance}) AS similarity
        FROM {table} t
        JOIN unnest(CAST(:ids AS uuid[]), CAST(:hashes AS text[])) AS w(id, hash)
          ON w.id = t.{id_column} AND w.hash = t.content_hash
        WHERE t.model = :model AND t.dims = :dims AND t.embedding IS NOT NULL
        ORDER BY {distance}
        LIMIT :limit"""), {
        "q": _literal(query), "ids": ids, "hashes": [current[i] for i in ids],
        "model": model, "dims": len(query), "limit": limit,
    })).all()
    return [(uuid.UUID(str(row.id)), float(row.similarity)) for row in rows if row.similarity >= min_similarity]
