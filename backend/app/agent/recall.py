"""Memory recall: which consented memories go into the prompt, in what order
(blueprint §5.4, §7.6 retrieval pipeline; ADR 0036).

Before this, the agent was given the user's 20 newest memories. Now:

1. **Keywords.** The message and each memory are split into words, normalised
   for English and Arabic (case, Arabic diacritics and letter forms, common
   prefixes such as "ال" and suffixes such as "-s"), and ranked by how many
   rare words they share (an IDF-weighted overlap).
2. **Vectors**, when an embeddings provider is on: the message and any memory
   without a current vector are embedded in one call; memories are ranked by
   cosine similarity to the message. A failed call is noted in the trace and
   recall carries on with keywords alone.
3. The two rankings are merged by reciprocal rank (k = 60). Relevant memories
   come first; the newest others fill the remaining places, up to 20
   memories and 4,000 characters, so a message that matches nothing still
   sees what it saw before.

Only the user's own memories in this household are read (the same rule as
the memory list, and RLS on PostgreSQL), only while memory consent is on.
Keywords are ranked in code over at most 500 memories. Vectors are ranked
by PostgreSQL with pgvector where migration 0026 found the extension (ADR
0046), and in code elsewhere (SQLite, the test databases).
"""

import hashlib
import logging
import math
import re
import unicodedata
import uuid
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.time import utcnow
from app.db.models.household import MemoryEmbedding, MemoryRecord
from app.household.service import active_memories, mask_card_numbers

logger = logging.getLogger("spidy.recall")

SCAN = 500          # memories read per turn
LIMIT = 20          # memories put in the prompt
BUDGET_CHARS = 4000
RRF_K = 60
MIN_COSINE = 0.3    # below this a vector match is noise, not relevance (an Assumption; the W36 evals tune it)
EMBED_BATCH = 32    # memories embedded per turn at most; the rest wait for the next


# ------------------------------------------------------------------ words
_WORD = re.compile(r"\w+", re.UNICODE)
_ARABIC_MARKS = re.compile("[ً-ٰٟـ]")  # harakat, superscript alef, tatweel
_ARABIC_LETTERS = str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ٱ": "ا", "ى": "ي", "ة": "ه", "ؤ": "و", "ئ": "ي"})
_AR_PREFIXES = ("وال", "بال", "كال", "فال", "لل", "ال")
_AR_SUFFIXES = ("ات", "ون", "ين", "ها", "ه")
_EN_STOP = frozenset(
    "a an and are as at be but by do does for from has have i in is it its me my of on or our so that the this "
    "to was we were what when where which who will with you your about can please spidy remember".split())
_AR_STOP = frozenset("في من على الى عن ان او ما هل هذا هذه ذلك التي الذي انا انت نحن هو هي مع كان".split())


def _arabic(word: str) -> bool:
    return any("؀" <= ch <= "ۿ" for ch in word)


def _stem(word: str) -> str:
    if _arabic(word):
        for prefix in _AR_PREFIXES:
            if word.startswith(prefix) and len(word) - len(prefix) >= 2:
                word = word[len(prefix):]
                break
        for suffix in _AR_SUFFIXES:
            if word.endswith(suffix) and len(word) - len(suffix) >= 2:
                return word[: -len(suffix)]
        return word
    if word.endswith("ies") and len(word) > 4:
        return word[:-3] + "y"
    for suffix in ("ing", "ed", "es", "s"):
        if word.endswith(suffix) and len(word) - len(suffix) >= 3:
            return word[: -len(suffix)]
    return word


def words(text: str) -> list[str]:
    """Normalised, stemmed words of a text, stop words left out."""
    text = unicodedata.normalize("NFKC", text or "").casefold()
    text = _ARABIC_MARKS.sub("", text).translate(_ARABIC_LETTERS)
    out = []
    for word in _WORD.findall(text):
        if len(word) < 2 or (word.isdigit() and len(word) < 3) or word in _EN_STOP or word in _AR_STOP:
            continue
        out.append(_stem(word))
    return out


def keyword_rank(query: str, records: list[MemoryRecord]) -> list[tuple[MemoryRecord, float]]:
    """Memories sharing words with the query, best first: each shared word
    scores its inverse document frequency over these memories."""
    wanted = set(words(query))
    if not wanted or not records:
        return []
    bags = [set(words(r.content)) for r in records]
    n = len(records)
    idf = {w: math.log(1 + (n - df + 0.5) / (df + 0.5))
           for w in wanted if (df := sum(1 for bag in bags if w in bag))}
    scored = [(r, sum(idf[w] for w in wanted & bag if w in idf)) for r, bag in zip(records, bags)]
    return sorted((pair for pair in scored if pair[1] > 0), key=lambda pair: -pair[1])


# ---------------------------------------------------------------- vectors
def content_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def cosine(a: list[float], b: list[float]) -> float:
    if len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    return dot / (na * nb) if na and nb else 0.0


async def _vector_rank(db: AsyncSession, query: str, records: list[MemoryRecord], embedder,
                       stats: "Recall") -> list[tuple[MemoryRecord, float]]:
    by_id = {r.id: r for r in records}
    stored = {e.memory_id: e for e in (await db.scalars(
        select(MemoryEmbedding).where(MemoryEmbedding.memory_id.in_(list(by_id)),
                                      MemoryEmbedding.model == embedder.model)
    )).all()}
    stale = [r for r in records
             if (e := stored.get(r.id)) is None or e.content_hash != content_hash(r.content)][:EMBED_BATCH]
    # Card numbers are masked before any text leaves for an embeddings model.
    vectors, _ = await embedder.embed([mask_card_numbers(query)] + [mask_card_numbers(r.content) for r in stale])
    query_vector = vectors[0]
    for record, vector in zip(stale, vectors[1:]):
        row = stored.get(record.id)
        if row is None:
            row = MemoryEmbedding(memory_id=record.id, tenant_id=record.tenant_id, owner_user_id=record.owner_user_id,
                                  model=embedder.model)
            try:  # a turn running at the same moment may have stored it first
                async with db.begin_nested():
                    _fill(row, record, vector, embedder)
                    db.add(row)
            except IntegrityError:
                continue
        else:
            _fill(row, record, vector, embedder)
        stored[record.id] = row
        stats.embedded += 1
    current = {memory_id: content_hash(by_id[memory_id].content) for memory_id, e in stored.items()
               if e.content_hash == content_hash(by_id[memory_id].content)}
    from app.agent.vectors import nearest, pgvector_schema  # here: vectors imports nothing of recall's

    schema = await pgvector_schema(db)
    if schema is not None:  # ADR 0046: the database ranks
        await db.flush()  # the trigger fills `embedding` for the rows just written
        stats.ranking = "pgvector"
        found = await nearest(db, schema, table="memory_embeddings", id_column="memory_id", current=current,
                              model=embedder.model, query=query_vector, min_similarity=MIN_COSINE, limit=SCAN)
        return [(by_id[i], score) for i, score in found]
    stats.ranking = "in code"
    scored = [(by_id[memory_id], cosine(query_vector, stored[memory_id].vector)) for memory_id in current]
    return sorted((pair for pair in scored if pair[1] >= MIN_COSINE), key=lambda pair: -pair[1])


def _fill(row: MemoryEmbedding, record: MemoryRecord, vector: list[float], embedder) -> None:
    row.vector = vector
    row.dims = len(vector)
    row.content_hash = content_hash(record.content)
    row.created_at = utcnow()


# ------------------------------------------------------------------ merge
@dataclass
class Recall:
    records: list[MemoryRecord] = field(default_factory=list)
    relevant: int = 0      # how many came first because they matched
    keyword_hits: int = 0
    vector_hits: int = 0
    embedded: int = 0      # memories given a vector this turn
    ranking: str = "keywords"  # keywords | in code | pgvector (ADR 0046)
    vector_error: str | None = None


def fuse(*rankings: list[tuple[MemoryRecord, float]]) -> list[MemoryRecord]:
    """Reciprocal rank fusion: each list adds 1 / (k + rank)."""
    score: dict[uuid.UUID, float] = {}
    first: dict[uuid.UUID, MemoryRecord] = {}
    for ranking in rankings:
        for rank, (record, _) in enumerate(ranking, start=1):
            score[record.id] = score.get(record.id, 0.0) + 1.0 / (RRF_K + rank)
            first.setdefault(record.id, record)
    return [first[i] for i in sorted(score, key=lambda i: -score[i])]


async def recall(db: AsyncSession, household_id: uuid.UUID, user_id: uuid.UUID, query: str,
                 embedder=None) -> Recall:
    """The memories for this turn, most relevant first. The caller has
    checked memory consent."""
    records = await active_memories(db, household_id, user_id, limit=SCAN)  # newest first
    result = Recall()
    if not records:
        return result
    by_keyword = keyword_rank(query, records)
    by_vector: list[tuple[MemoryRecord, float]] = []
    if embedder is not None:
        try:
            async with db.begin_nested():  # a failed vector query must not spoil the turn's transaction
                by_vector = await _vector_rank(db, query, records, embedder, result)
        except Exception as exc:  # noqa: BLE001 — recall carries on with keywords
            logger.warning("embeddings failed, recall uses keywords only: %s", type(exc).__name__)
            result.vector_error, result.ranking, result.embedded = type(exc).__name__, "keywords", 0
    result.keyword_hits, result.vector_hits = len(by_keyword), len(by_vector)
    relevant = fuse(by_keyword, by_vector)
    chosen_ids = {r.id for r in relevant}
    ordered = relevant + [r for r in records if r.id not in chosen_ids]
    used = 0
    for record in ordered:
        if len(result.records) >= LIMIT:
            break
        if used + len(record.content) > BUDGET_CHARS:
            continue  # a shorter one may still fit
        result.records.append(record)
        used += len(record.content)
    result.relevant = sum(1 for r in result.records if r.id in chosen_ids)
    return result
