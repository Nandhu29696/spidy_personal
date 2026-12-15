"""SPIDY learns (ADR 0049): patterns found in a person's own household
records, offered as suggestions they accept or dismiss.

Three patterns, each a fixed rule in code. No model call is made, and no
record leaves the database:

- repeating_bill: the same bill done by hand 3 times about a month apart,
  with no repeating reminder for it → offer a monthly reminder.
- late_payment: a bill paid after its due date in 2 of its last 3 times
  → offer a "pay early" reminder before the next one is due.
- renewal_lead: a past renewal task took N days from start to done, and
  documents of that type expire soon with no task for them → offer to start
  N + 14 days before the earliest expiry.

Learning from "not now": a dismissed suggestion is never offered again, and
after 2 dismissals of one kind SPIDY asks for more evidence before offering
that kind (4 repeats instead of 3; late 3 times out of 3; 2 past renewals).

Runs only while the person's `learning` consent is granted. It reads only
the tasks and documents that person may see (ADR 0033).
"""

import uuid
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.compliance.service import UAE_TZ
from app.core.time import as_aware_utc
from app.db.membership import Access
from app.db.models.compliance import Document, FamilyMember
from app.db.models.household import INSIGHT_KINDS, Insight, Task
from app.household.visibility import document_members, visible_tasks

BILL_KINDS = ("bill", "subscription")
MONTH_GAP = (25, 35)  # days between two hand-made payments that count as "monthly"
EARLY_DAYS = 3  # a "pay early" reminder comes at least this many days before the due date
LOOKAHEAD_DAYS = 120  # documents expiring within this many days are checked for renewal
BUFFER_DAYS = 14  # added to the learned lead time
STRICT_AFTER = 2  # dismissals of one kind before SPIDY asks for more evidence
RENEWABLE = {"residence_visa": "residence visa", "emirates_id": "Emirates ID", "passport": "passport"}


@dataclass
class Candidate:
    kind: str
    key: str
    params: dict
    proposal: dict


def _day(value: datetime) -> date:
    return as_aware_utc(value).astimezone(UAE_TZ).date()


def _norm(title: str) -> str:
    return " ".join(title.lower().split())


def _key(kind: str, *parts: str) -> str:
    return ":".join((kind, *parts))[:200]


def repeating_bills(tasks: list[Task], today: date, strict: bool) -> list[Candidate]:
    need = 4 if strict else 3
    covered = {_norm(t.title) for t in tasks if t.status == "open" or (t.recurrence != "none" and t.status != "cancelled")}
    groups: dict[str, list[Task]] = defaultdict(list)
    for t in tasks:
        if t.kind in BILL_KINDS and t.status == "done" and t.done_at is not None:
            groups[_norm(t.title)].append(t)
    found = []
    for title, items in groups.items():
        if title in covered or len(items) < need:
            continue
        items.sort(key=lambda t: _day(t.done_at))
        days = [_day(t.done_at) for t in items][-need:]
        gaps = [(b - a).days for a, b in zip(days, days[1:])]
        if not all(MONTH_GAP[0] <= g <= MONTH_GAP[1] for g in gaps):
            continue
        every = round(sum(gaps) / len(gaps))
        nxt = max(days[-1] + timedelta(days=every), today)
        last = items[-1]
        found.append(Candidate(
            "repeating_bill", _key("repeating_bill", title),
            {"title": last.title, "dates": [d.isoformat() for d in days], "every_days": every, "next": nxt.isoformat(),
             "needed": need},
            {"kind": last.kind, "title": last.title, "due": nxt.isoformat(), "recurrence": "monthly",
             "amount": str(last.amount) if last.amount is not None else None, "visibility": last.visibility,
             "member_id": str(last.assignee_member_id) if last.assignee_member_id else None, "priority": 0}))
    return found


def late_payments(tasks: list[Task], today: date, strict: bool) -> list[Candidate]:
    need = 3 if strict else 2
    open_titles = {_norm(t.title) for t in tasks if t.status == "open"}
    groups: dict[str, list[Task]] = defaultdict(list)
    for t in tasks:
        if t.kind in BILL_KINDS and t.status == "done" and t.due_at is not None and t.done_at is not None:
            groups[_norm(t.title)].append(t)
    found = []
    for title, items in groups.items():
        last3 = sorted(items, key=lambda t: _day(t.due_at))[-3:]
        if len(last3) < 3:
            continue
        late = [(_day(t.done_at) - _day(t.due_at)).days for t in last3]
        late_ones = [d for d in late if d > 0]
        if len(late_ones) < need:
            continue
        upcoming = sorted((t for t in tasks if t.status == "open" and t.due_at is not None
                           and _norm(t.title) == title and _day(t.due_at) >= today), key=lambda t: t.due_at)
        if not upcoming:
            continue
        nxt = upcoming[0]
        early_title = f"Pay early: {nxt.title}"[:300]
        if _norm(early_title) in open_titles:
            continue
        avg_late = -(-sum(late_ones) // len(late_ones))  # rounded up
        due = _day(nxt.due_at)
        remind = max(due - timedelta(days=max(EARLY_DAYS, avg_late)), today)
        found.append(Candidate(
            "late_payment", _key("late_payment", title, due.isoformat()),
            {"title": nxt.title, "late": len(late_ones), "of": 3, "avg_days_late": avg_late,
             "paid": [{"due": _day(t.due_at).isoformat(), "paid": _day(t.done_at).isoformat()} for t in last3],
             "due": due.isoformat(), "remind": remind.isoformat(), "needed": need},
            {"kind": "task", "title": early_title, "due": remind.isoformat(), "recurrence": "none",
             "amount": None, "visibility": nxt.visibility,
             "member_id": str(nxt.assignee_member_id) if nxt.assignee_member_id else None, "priority": 1}))
    return found


def renewal_leads(tasks: list[Task], docs: list[Document], people: dict[uuid.UUID, FamilyMember], today: date,
                  strict: bool) -> list[Candidate]:
    need = 2 if strict else 1
    found = []
    for doc_type, label in RENEWABLE.items():
        word = label.lower()
        past = [t for t in tasks if t.status == "done" and t.done_at is not None
                and "renew" in _norm(t.title) and word in _norm(t.title)]
        leads = [(_day(t.done_at) - _day(t.created_at)).days for t in past]
        leads = [n for n in leads if n > 0]
        if len(leads) < need:
            continue
        lead = max(leads)
        open_titles = [_norm(t.title) for t in tasks if t.status == "open" and word in _norm(t.title)]
        due_docs = []
        for d in docs:
            member = people.get(d.member_id)
            if (d.doc_type != doc_type or member is None or d.expiry_date is None
                    or not today <= d.expiry_date <= today + timedelta(days=LOOKAHEAD_DAYS)):
                continue
            first = member.full_name.split()[0].lower()
            if any(first in title for title in open_titles):
                continue  # a task for this person's renewal already exists
            due_docs.append((d.expiry_date, member))
        if not due_docs:
            continue
        due_docs.sort(key=lambda x: (x[0], x[1].full_name))
        earliest = due_docs[0][0]
        ideal = earliest - timedelta(days=lead + BUFFER_DAYS)
        start = max(ideal, today)
        names = [m.full_name for _, m in due_docs]
        if len(names) == 1:
            title = f"Start {names[0]}'s {label} renewal"
        else:
            title = f"Start the {label} renewals: {', '.join(n.split()[0] for n in names)}"
        evidence = max(past, key=lambda t: t.done_at)
        found.append(Candidate(
            "renewal_lead", _key("renewal_lead", doc_type, earliest.isoformat()),
            {"doc_type": doc_type, "lead_days": lead, "buffer_days": BUFFER_DAYS, "past_title": evidence.title,
             "past_started": _day(evidence.created_at).isoformat(), "past_done": _day(evidence.done_at).isoformat(),
             "members": names, "earliest_expiry": earliest.isoformat(), "start": start.isoformat(),
             "late_by": max(0, (today - ideal).days), "needed": need},
            {"kind": "task", "title": title[:300], "due": start.isoformat(), "recurrence": "none", "amount": None,
             "visibility": "household", "member_id": str(due_docs[0][1].id) if len(names) == 1 else None,
             "priority": 1, "notes": f"Suggested by SPIDY: the last {label} renewal took {lead} days."}))
    return found


async def _records(db: AsyncSession, household_id: uuid.UUID, access: Access):
    tasks = list((await db.scalars(select(Task).where(
        Task.tenant_id == household_id, Task.deleted_at.is_(None), visible_tasks(access)))).all())
    whose = document_members(access)
    docs: list[Document] = []
    if whose is not False:
        query = select(Document).where(Document.tenant_id == household_id, Document.deleted_at.is_(None))
        if whose is not True:
            query = query.where(Document.member_id == whose)
        docs = list((await db.scalars(query)).all())
    people = {m.id: m for m in (await db.scalars(select(FamilyMember).where(FamilyMember.tenant_id == household_id))).all()}
    return tasks, docs, people


async def _found(db: AsyncSession, household_id: uuid.UUID, access: Access, today: date,
                 rows: list[Insight]) -> list[Candidate]:
    dismissed = Counter(r.kind for r in rows if r.status == "dismissed")
    strict = {k: dismissed[k] >= STRICT_AFTER for k in INSIGHT_KINDS}
    tasks, docs, people = await _records(db, household_id, access)
    found = [*repeating_bills(tasks, today, strict["repeating_bill"]),
             *late_payments(tasks, today, strict["late_payment"]),
             *renewal_leads(tasks, docs, people, today, strict["renewal_lead"])]
    for c in found:
        c.params = {**c.params, "strict": strict[c.kind], "dismissed_before": dismissed[c.kind]}
    return found


async def preview(db: AsyncSession, household_id: uuid.UUID, access: Access, today: date) -> list[Candidate]:
    """What `refresh` would offer, without writing anything (for read-only callers such as MCP)."""
    rows = list((await db.scalars(select(Insight).where(
        Insight.tenant_id == household_id, Insight.user_id == access.user_id))).all())
    decided = {r.key for r in rows if r.status != "open"}
    return [c for c in await _found(db, household_id, access, today, rows) if c.key not in decided]


async def refresh(db: AsyncSession, household_id: uuid.UUID, access: Access, today: date) -> list[Insight]:
    """Finds what is there to notice now and returns the open suggestions.
    Open ones whose pattern is gone (the person made the task themselves)
    are removed; decided ones are kept, so they are never offered again."""
    user_id = access.user_id
    rows = list((await db.scalars(select(Insight).where(
        Insight.tenant_id == household_id, Insight.user_id == user_id))).all())
    by_key = {r.key: r for r in rows}
    seen = set()
    for c in await _found(db, household_id, access, today, rows):
        seen.add(c.key)
        params = c.params
        row = by_key.get(c.key)
        if row is None:
            row = Insight(tenant_id=household_id, user_id=user_id, kind=c.kind, key=c.key, params=params,
                          proposal=c.proposal, status="open")
            db.add(row)
            rows.append(row)
        elif row.status == "open":
            row.params, row.proposal = params, c.proposal
    for r in rows:
        if r.status == "open" and r.key not in seen:
            await db.delete(r)
    await db.flush()
    return sorted((r for r in rows if r.status == "open" and r.key in seen), key=lambda r: (r.kind, r.key))


async def clear_open(db: AsyncSession, household_id: uuid.UUID, user_id: uuid.UUID) -> None:
    """With learning switched off, nothing waits to be shown."""
    for r in (await db.scalars(select(Insight).where(
            Insight.tenant_id == household_id, Insight.user_id == user_id, Insight.status == "open"))).all():
        await db.delete(r)


def proposed_task(insight: Insight, household_id: uuid.UUID, user_id: uuid.UUID) -> Task:
    p = insight.proposal
    return Task(
        tenant_id=household_id, created_by=user_id, kind=p["kind"], title=p["title"], notes=p.get("notes"),
        due_at=datetime.combine(date.fromisoformat(p["due"]), time(9), UAE_TZ), recurrence=p.get("recurrence", "none"),
        amount=Decimal(p["amount"]) if p.get("amount") else None,
        assignee_member_id=uuid.UUID(p["member_id"]) if p.get("member_id") else None,
        priority=int(p.get("priority", 0)), visibility=p.get("visibility", "private"), source="agent",
    )


def insight_out(r: Insight) -> dict:
    return {"id": str(r.id), "kind": r.kind, "status": r.status, "params": r.params, "proposal": r.proposal,
            "task_id": str(r.task_id) if r.task_id else None}
