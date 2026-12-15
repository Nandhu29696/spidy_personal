"""Retrieval over household records for the agent's prompt (blueprint §7.6;
tracker W77; ADR 0046).

Memories have their own recall (ADR 0036). This module does the same for
the household's tasks, calendar events and documents, so a question such as
"when is the DEWA bill due?" reaches the model with the matching record
already in front of it, as quoted data.

1. **Who may see what.** Only records the reader may see are read, by the
   same rules as the lists: `visible_tasks`, `visible_events` and
   `document_members` (ADR 0023). A member never gets another member's
   private task into their prompt.
2. **The text of a record.** A task's title, notes, due date, amount, person
   and status; an event's title, time, place and people; a document's
   holder, kind and dates. A document's number is never part of it, and card
   numbers are masked.
3. **Ranking.** Keywords over what people wrote (titles, notes, places,
   names, the kind of document), with the same words and IDF weighting as
   memory recall,
   and vectors when an embeddings provider is on. A record without a current
   vector is embedded (32 per turn at most) and stored in `item_embeddings`.
   With pgvector the database ranks the vectors (`app.agent.vectors`);
   otherwise they are ranked in code. The two rankings are merged by
   reciprocal rank.
4. **What goes in.** Only records that matched, at most 8 and 2,000
   characters. A message that matches nothing adds nothing.
"""

import logging
import uuid
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent.recall import MIN_COSINE, content_hash, cosine, fuse, keyword_rank
from app.agent.vectors import nearest, pgvector_schema
from app.compliance.rules import DOC_LABELS
from app.compliance.service import UAE_TZ, list_employees_with_docs
from app.core.time import as_aware_utc, utcnow
from app.db.membership import Access
from app.db.models.household import CalendarEvent, ItemEmbedding, Task
from app.household.service import mask_card_numbers, members, money
from app.household.visibility import document_members, visible_events, visible_tasks

logger = logging.getLogger("spidy.rag")

SCAN = 300          # records of each kind read per turn, newest first
LIMIT = 8           # records put in the prompt
BUDGET_CHARS = 2000
EMBED_BATCH = 32


@dataclass
class Item:
    kind: str           # task | event | document
    id: uuid.UUID
    content: str        # the line for the prompt, also the text that is embedded
    tenant_id: uuid.UUID
    words: str = ""     # what people wrote (titles, notes, places, names): the keywords


@dataclass
class _Words:
    """keyword_rank reads `.id` and `.content`; this gives it an item's own words only,
    so labels every record carries ("due", "Task") match nothing."""
    id: uuid.UUID
    content: str


@dataclass
class Retrieval:
    items: list[Item] = field(default_factory=list)
    scanned: int = 0
    keyword_hits: int = 0
    vector_hits: int = 0
    embedded: int = 0
    ranking: str = "keywords"   # keywords | in code | pgvector
    vector_error: str | None = None


def _when(value) -> str:
    return as_aware_utc(value).astimezone(UAE_TZ).strftime("%Y-%m-%d %H:%M")


async def household_items(db: AsyncSession, access: Access) -> list[Item]:
    """The records this reader may see, as text."""
    hid = access.household_id
    people = {m.id: m.full_name for m in await members(db, hid)}
    items: list[Item] = []

    tasks = (await db.scalars(
        select(Task).where(Task.tenant_id == hid, Task.deleted_at.is_(None), visible_tasks(access))
        .order_by(Task.created_at.desc()).limit(SCAN))).all()
    for t in tasks:
        parts = [f"{t.kind.capitalize()}: {t.title}"]
        if t.notes:
            parts.append(f"notes: {t.notes}")
        if t.due_at:
            parts.append(f"due {_when(t.due_at)}")
        if t.amount is not None:
            parts.append(f"AED {money(t.amount):.2f}")
        if t.assignee_member_id in people:
            parts.append(f"for {people[t.assignee_member_id]}")
        parts.append(t.status)
        own = " ".join(filter(None, [t.title, t.notes, people.get(t.assignee_member_id)]))
        items.append(Item("task", t.id, mask_card_numbers(", ".join(parts)), hid, mask_card_numbers(own)))

    events = (await db.scalars(
        select(CalendarEvent).where(CalendarEvent.tenant_id == hid, CalendarEvent.deleted_at.is_(None),
                                    visible_events(access))
        .order_by(CalendarEvent.starts_at.desc()).limit(SCAN))).all()
    for e in events:
        parts = [f"Event: {e.title}", f"at {_when(e.starts_at)}"]
        if e.location:
            parts.append(f"in {e.location}")
        names = [people[uuid.UUID(m)] for m in e.member_ids if uuid.UUID(m) in people]
        if names:
            parts.append("with " + ", ".join(names))
        own = " ".join(filter(None, [e.title, e.location, *names]))
        items.append(Item("event", e.id, mask_card_numbers(", ".join(parts)), hid, mask_card_numbers(own)))

    whose = document_members(access)
    if whose is not False:
        for member, docs in await list_employees_with_docs(db, hid):
            if whose is not True and member.id != whose:
                continue
            for d in docs[:SCAN]:
                label = DOC_LABELS.get(d.doc_type, d.doc_type)
                parts = [f"Document: {member.full_name}'s {label}", f"expires {d.expiry_date.isoformat()}"]
                if d.issue_date:
                    parts.append(f"issued {d.issue_date.isoformat()}")
                # Never the number, nor its last digits: the text may leave for an embeddings model.
                items.append(Item("document", d.id, ", ".join(parts), hid, f"{member.full_name} {label} {d.doc_type}"))
    return items


async def _vector_rank(db: AsyncSession, query: str, items: list[Item], embedder,
                       result: Retrieval) -> list[tuple[Item, float]]:
    by_id = {i.id: i for i in items}
    stored = {e.item_id: e for e in (await db.scalars(
        select(ItemEmbedding).where(ItemEmbedding.item_id.in_(list(by_id)), ItemEmbedding.model == embedder.model)
    )).all()}
    stale = [i for i in items
             if (e := stored.get(i.id)) is None or e.content_hash != content_hash(i.content)][:EMBED_BATCH]
    vectors, _ = await embedder.embed([mask_card_numbers(query)] + [i.content for i in stale])
    query_vector = vectors[0]
    for item, vector in zip(stale, vectors[1:]):
        row = stored.get(item.id)
        if row is None:
            row = ItemEmbedding(tenant_id=item.tenant_id, item_kind=item.kind, item_id=item.id, model=embedder.model)
            try:  # a turn running at the same moment may have stored it first
                async with db.begin_nested():
                    _fill(row, item, vector)
                    db.add(row)
            except IntegrityError:
                continue
        else:
            _fill(row, item, vector)
        stored[item.id] = row
        result.embedded += 1
    current = {i: content_hash(by_id[i].content) for i, e in stored.items() if e.content_hash == content_hash(by_id[i].content)}

    schema = await pgvector_schema(db)
    if schema is not None:
        await db.flush()  # the trigger fills `embedding` for the rows just written
        result.ranking = "pgvector"
        found = await nearest(db, schema, table="item_embeddings", id_column="item_id", current=current,
                              model=embedder.model, query=query_vector, min_similarity=MIN_COSINE, limit=LIMIT * 4)
        return [(by_id[i], score) for i, score in found]
    result.ranking = "in code"
    scored = [(by_id[i], cosine(query_vector, stored[i].vector)) for i in current]
    return sorted((pair for pair in scored if pair[1] >= MIN_COSINE), key=lambda pair: -pair[1])


def _fill(row: ItemEmbedding, item: Item, vector: list[float]) -> None:
    row.vector = vector
    row.dims = len(vector)
    row.content_hash = content_hash(item.content)
    row.created_at = utcnow()


async def retrieve(db: AsyncSession, access: Access, query: str, embedder=None) -> Retrieval:
    """The household records most relevant to this message, best first."""
    result = Retrieval()
    items = await household_items(db, access)
    result.scanned = len(items)
    if not items:
        return result
    by_id = {i.id: i for i in items}
    by_keyword = [(by_id[w.id], score) for w, score in keyword_rank(query, [_Words(i.id, i.words) for i in items])]
    by_vector: list[tuple[Item, float]] = []
    if embedder is not None:
        try:
            async with db.begin_nested():  # a failed vector query must not spoil the turn's transaction
                by_vector = await _vector_rank(db, query, items, embedder, result)
        except Exception as exc:  # noqa: BLE001 — retrieval carries on with keywords
            logger.warning("vector retrieval failed, keywords only: %s", type(exc).__name__)
            result.vector_error, result.ranking, result.embedded = type(exc).__name__, "keywords", 0
            by_vector = []
    result.keyword_hits, result.vector_hits = len(by_keyword), len(by_vector)
    used = 0
    for item in fuse(by_keyword, by_vector):
        if len(result.items) >= LIMIT:
            break
        if used + len(item.content) > BUDGET_CHARS:
            continue
        result.items.append(item)
        used += len(item.content)
    return result
