"""Household records for Phase 2 (P2, P3, P4, P5, P6): shared helpers used by
the household API and by the agent tools, so both follow the same rules.

Synthetic data only until the Phase 1 gate (ADR 0007).
"""

import re
import uuid
from datetime import date, datetime, time, timedelta
from decimal import Decimal, InvalidOperation

from fastapi import HTTPException, status
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.compliance.rules import DOC_LABELS, RULES
from app.compliance.service import UAE_TZ, Trace, get_company, list_employees_with_docs
from app.core.time import as_aware_utc, utcnow
from app.db.models.compliance import Conversation, ConversationMessage, Document, FamilyGroup, FamilyMember
from app.db.models.household import (
    Budget,
    CalendarEvent,
    Consent,
    Expense,
    MemoryRecord,
    ShoppingList,
    ShoppingListItem,
    Task,
)
from app.household.sensitive import document_number, member_phone
from app.db.membership import Access
from app.household.visibility import document_members, visible_events, visible_tasks
from app.db.models.reminder import Reminder

RELATIONSHIPS = ("self", "spouse", "child", "parent", "domestic_worker", "other")
EXPENSE_CATEGORIES = (
    "groceries", "dining", "transport", "fuel", "utilities", "rent", "school", "health", "shopping",
    "subscriptions", "travel", "household", "other",
)
UNDO_WINDOW = timedelta(hours=24)
EXPORT_WINDOW = timedelta(minutes=15)

# --------------------------------------------------------------------------- guards

_CARD_RE = re.compile(r"(?:\d[ -]?){13,19}")


def _luhn_ok(digits: str) -> bool:
    total, parity = 0, len(digits) % 2
    for i, ch in enumerate(digits):
        d = int(ch)
        if i % 2 == parity:
            d *= 2
            if d > 9:
                d -= 9
        total += d
    return total % 10 == 0


def contains_card_number(text: str | None) -> bool:
    """True when the text holds something shaped like a payment card number
    (13-19 digits passing the Luhn check). SPIDY never stores card numbers."""
    if not text:
        return False
    for match in _CARD_RE.finditer(text):
        digits = re.sub(r"\D", "", match.group())
        if 13 <= len(digits) <= 19 and _luhn_ok(digits):
            return True
    return False


def mask_card_numbers(text: str) -> str:
    """Replace anything shaped like a card number with 'card ending NNNN', so the
    full number is never stored, logged or sent to the model."""

    def _mask(match: re.Match) -> str:
        digits = re.sub(r"\D", "", match.group())
        if 13 <= len(digits) <= 19 and _luhn_ok(digits):
            tail = " " if match.group().endswith((" ", "-")) else ""
            return f"[card ending {digits[-4:]}]{tail}"
        return match.group()

    return _CARD_RE.sub(_mask, text)


def reject_card_numbers(*texts: str | None) -> None:
    if any(contains_card_number(t) for t in texts):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            "That looks like a card number. SPIDY never stores card numbers; use a label such as 'Visa ending 1234'.",
        )


def parse_amount(value) -> Decimal:
    try:
        amount = Decimal(str(value)).quantize(Decimal("0.01"))
    except (InvalidOperation, ValueError):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "amount must be a number")
    if amount <= 0 or amount > Decimal("10000000"):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "amount must be more than 0")
    return amount


def money(value: Decimal | None) -> float | None:
    return None if value is None else float(value)


def month_bounds(period: str) -> tuple[date, date]:
    """'2026-12' -> (2026-12-01, 2027-01-01)."""
    try:
        year, month = (int(p) for p in period.split("-"))
        start = date(year, month, 1)
    except (ValueError, TypeError):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "month must be YYYY-MM")
    end = date(year + (month == 12), month % 12 + 1, 1)
    return start, end


def previous_period(period: str) -> str:
    start, _ = month_bounds(period)
    prev = start - timedelta(days=1)
    return f"{prev.year:04d}-{prev.month:02d}"


def uae_now() -> datetime:
    return datetime.now(UAE_TZ)


def log(db: AsyncSession, user_id: uuid.UUID, agent: str, kind: str, title: str, detail: dict | None = None) -> None:
    """Every household write is logged in the activity trace (L1: 'Logged')."""
    Trace(db, user_id).add(agent, kind, title, detail or {})


# --------------------------------------------------------------------------- lookups


async def household_for(db: AsyncSession, user_id: uuid.UUID) -> FamilyGroup | None:
    return await get_company(db, user_id)


async def members(db: AsyncSession, household_id: uuid.UUID) -> list[FamilyMember]:
    return list((await db.scalars(
        select(FamilyMember).where(FamilyMember.tenant_id == household_id).order_by(FamilyMember.full_name)
    )).all())


async def member_in(db: AsyncSession, household_id: uuid.UUID, member_id: uuid.UUID | None) -> FamilyMember | None:
    if member_id is None:
        return None
    member = await db.get(FamilyMember, member_id)
    if member is None or member.tenant_id != household_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Family member not found")
    return member


async def consent_state(db: AsyncSession, user_id: uuid.UUID, purpose: str) -> Consent | None:
    """The latest consent row for a purpose, or None if never asked."""
    return await db.scalar(
        select(Consent).where(Consent.user_id == user_id, Consent.purpose == purpose)
        .order_by(Consent.created_at.desc(), Consent.id.desc()).limit(1)
    )


async def memory_consent(db: AsyncSession, user_id: uuid.UUID) -> Consent | None:
    row = await consent_state(db, user_id, "memory_long_term")
    return row if row is not None and row.granted else None


async def active_memories(db: AsyncSession, household_id: uuid.UUID, user_id: uuid.UUID, limit: int = 50) -> list[MemoryRecord]:
    return list((await db.scalars(
        select(MemoryRecord).where(
            MemoryRecord.tenant_id == household_id,
            MemoryRecord.owner_user_id == user_id,
            MemoryRecord.deleted_at.is_(None),
        ).order_by(MemoryRecord.created_at.desc()).limit(limit)
    )).all())


async def default_shopping_list(db: AsyncSession, household: FamilyGroup, user_id: uuid.UUID) -> ShoppingList:
    found = await db.scalar(
        select(ShoppingList).where(ShoppingList.tenant_id == household.id, ShoppingList.deleted_at.is_(None))
        .order_by(ShoppingList.created_at).limit(1)
    )
    if found is None:
        found = ShoppingList(tenant_id=household.id, owner_user_id=user_id, name="Family groceries", visibility="household")
        db.add(found)
        await db.flush()
    return found


# --------------------------------------------------------------------------- documents (P4)


def document_status(doc_type: str, days_left: int) -> str:
    rule = RULES.get(doc_type)
    if days_left < 0:
        return "expired"
    if rule and days_left <= rule.urgent_days:
        return "urgent"
    if rule and days_left <= rule.lead_days:
        return "due"
    return "ok"


def document_out(doc: Document, member: FamilyMember, today: date) -> dict:
    days_left = (doc.expiry_date - today).days
    return {
        "id": str(doc.id),
        "member_id": str(member.id),
        "member": member.full_name,
        "doc_type": doc.doc_type,
        "label": DOC_LABELS.get(doc.doc_type, doc.doc_type),
        # Lists show the last 4 characters only (DC2); the full number is shown on the detail view.
        "number_last4": doc.number_last4,
        "issue_date": doc.issue_date.isoformat() if doc.issue_date else None,
        "expiry_date": doc.expiry_date.isoformat(),
        "days_left": days_left,
        "status": document_status(doc.doc_type, days_left),
        "source": doc.source,
        "updated_at": doc.updated_at.isoformat() if doc.updated_at else None,
    }


# --------------------------------------------------------------------------- finance (P5)


def _monthly_equivalent(task: Task) -> Decimal:
    amount = task.amount or Decimal("0")
    factor = {"monthly": Decimal(1), "yearly": Decimal(1) / Decimal(12), "weekly": Decimal(52) / Decimal(12),
              "daily": Decimal(365) / Decimal(12)}.get(task.recurrence, Decimal(1))
    return (amount * factor).quantize(Decimal("0.01"))


async def finance_summary(db: AsyncSession, household: FamilyGroup, user_id: uuid.UUID, period: str) -> dict:
    """Monthly summary (workflow 5): totals by category, change against last
    month, largest items, budgets and subscriptions. Aggregates only."""
    start, end = month_bounds(period)
    prev_start, prev_end = month_bounds(previous_period(period))
    # A private expense never appears in another member's summary.
    visible = or_(Expense.visibility == "household", Expense.owner_user_id == user_id)

    async def totals(a: date, b: date) -> dict[str, Decimal]:
        rows = (await db.execute(
            select(Expense.category, func.sum(Expense.amount)).where(
                Expense.tenant_id == household.id, Expense.deleted_at.is_(None), visible,
                Expense.spent_on >= a, Expense.spent_on < b,
            ).group_by(Expense.category)
        )).all()
        return {cat: Decimal(str(total)) for cat, total in rows}

    now, before = await totals(start, end), await totals(prev_start, prev_end)
    total, prev_total = sum(now.values(), Decimal(0)), sum(before.values(), Decimal(0))
    largest = (await db.scalars(
        select(Expense).where(
            Expense.tenant_id == household.id, Expense.deleted_at.is_(None), visible,
            Expense.spent_on >= start, Expense.spent_on < end,
        ).order_by(Expense.amount.desc()).limit(3)
    )).all()
    budgets = (await db.scalars(
        select(Budget).where(Budget.tenant_id == household.id, Budget.owner_user_id == user_id, Budget.period == period)
        .order_by(Budget.category)
    )).all()
    subs = (await db.scalars(
        select(Task).where(
            Task.tenant_id == household.id, Task.deleted_at.is_(None), Task.kind == "subscription",
            Task.status == "open",
        )
    )).all()

    def change(cat_now: Decimal, cat_before: Decimal) -> float | None:
        return None if not cat_before else round(float((cat_now - cat_before) / cat_before * 100), 1)

    categories = sorted(set(now) | set(before), key=lambda c: -(now.get(c) or 0))
    return {
        "period": period,
        "currency": "AED",
        "total": money(total),
        "previous_total": money(prev_total),
        "change_pct": change(total, prev_total),
        "by_category": [
            {"category": c, "total": money(now.get(c, Decimal(0))), "previous": money(before.get(c, Decimal(0))),
             "change_pct": change(now.get(c, Decimal(0)), before.get(c, Decimal(0)))}
            for c in categories
        ],
        "largest": [
            {"id": str(e.id), "amount": money(e.amount), "category": e.category, "merchant": e.merchant,
             "spent_on": e.spent_on.isoformat()} for e in largest
        ],
        "budgets": [
            {"id": str(b.id), "category": b.category, "limit": money(b.limit_amount),
             "spent": money(now.get(b.category, Decimal(0))),
             "remaining": money(b.limit_amount - now.get(b.category, Decimal(0))),
             "used_pct": round(float(now.get(b.category, Decimal(0)) / b.limit_amount * 100), 1),
             "status": ("over" if now.get(b.category, Decimal(0)) > b.limit_amount
                        else "near" if now.get(b.category, Decimal(0)) >= b.limit_amount * Decimal("0.8") else "ok")}
            for b in budgets
        ],
        "subscriptions": {
            "count": len(subs),
            "monthly_total": money(sum((_monthly_equivalent(t) for t in subs), Decimal(0))),
        },
    }


# --------------------------------------------------------------------------- calendar (P3, P6)


def _at(value: datetime | date) -> str:
    """Dates as they are; times in UAE time, with the offset."""
    if isinstance(value, datetime):
        return as_aware_utc(value).astimezone(UAE_TZ).isoformat()
    return value.isoformat()


async def calendar_view(db: AsyncSession, household: FamilyGroup, user_id: uuid.UUID, start: date, end: date,
                        access: Access | None = None) -> list[dict]:
    """The family calendar: SPIDY events, dated tasks, birthdays and document
    expiry dates between start and end (inclusive), in time order. With an
    `access` that is not the owner's, only shared and own events and tasks,
    and only the expiry dates of documents it may read (ADR 0023)."""
    start_dt = as_aware_utc(datetime.combine(start, time.min, UAE_TZ))
    end_dt = as_aware_utc(datetime.combine(end + timedelta(days=1), time.min, UAE_TZ))
    people = {m.id: m for m in await members(db, household.id)}
    items: list[dict] = []

    events = (await db.scalars(
        select(CalendarEvent).where(
            CalendarEvent.tenant_id == household.id, CalendarEvent.deleted_at.is_(None),
            CalendarEvent.starts_at >= start_dt, CalendarEvent.starts_at < end_dt,
            *([visible_events(access)] if access is not None else []),
        )
    )).all()
    for e in events:
        names = [people[uuid.UUID(m)].full_name for m in e.member_ids if uuid.UUID(m) in people]
        items.append({"type": "event", "id": str(e.id), "title": e.title, "at": _at(e.starts_at),
                      "ends_at": _at(e.ends_at) if e.ends_at else None, "location": e.location,
                      "members": names, "visibility": e.visibility})

    tasks = (await db.scalars(
        select(Task).where(
            Task.tenant_id == household.id, Task.deleted_at.is_(None), Task.status == "open",
            Task.due_at.is_not(None), Task.due_at >= start_dt, Task.due_at < end_dt,
            *([visible_tasks(access)] if access is not None else []),
        )
    )).all()
    for t in tasks:
        who = people.get(t.assignee_member_id)
        items.append({"type": t.kind if t.kind in ("bill", "subscription", "birthday", "school", "chore") else "task",
                      "id": str(t.id), "title": t.title, "at": _at(t.due_at),
                      "members": [who.full_name] if who else [], "visibility": t.visibility,
                      "amount": money(t.amount)})

    for m in people.values():
        if m.birth_date is None:
            continue
        for year in {start.year, end.year}:
            try:
                day = m.birth_date.replace(year=year)
            except ValueError:  # 29 Feb
                day = date(year, 3, 1)
            if start <= day <= end:
                items.append({"type": "birthday", "id": f"birthday:{m.id}:{year}", "title": f"{m.full_name}'s birthday",
                              "at": day.isoformat(), "members": [m.full_name], "age": year - m.birth_date.year,
                              "visibility": "household"})

    whose = document_members(access) if access is not None else True
    for member, docs in await list_employees_with_docs(db, household.id):
        if whose is not True and member.id != whose:
            continue
        for d in docs:
            if start <= d.expiry_date <= end:
                items.append({"type": "renewal", "id": str(d.id),
                              "title": f"{member.full_name}'s {DOC_LABELS.get(d.doc_type, d.doc_type)} expires",
                              "at": d.expiry_date.isoformat(), "members": [member.full_name], "doc_type": d.doc_type,
                              "visibility": "household"})
    items.sort(key=lambda i: i["at"][:10] + ("T" + i["at"][11:] if len(i["at"]) > 10 else "T00"))
    return items


# --------------------------------------------------------------------------- export (privacy)


def _row(obj, fields: list[str]) -> dict:
    out = {}
    for f in fields:
        v = getattr(obj, f)
        if isinstance(v, (datetime, date)):
            v = v.isoformat()
        elif isinstance(v, Decimal):
            v = float(v)
        elif isinstance(v, uuid.UUID):
            v = str(v)
        out[f] = v
    return out


async def build_export(db: AsyncSession, user_id: uuid.UUID) -> dict:
    """Everything SPIDY holds for this person and their household, as JSON."""
    household = await household_for(db, user_id)
    data: dict = {"format": "spidy-export/1", "generated_at": utcnow().isoformat(), "household": None}
    data["consents"] = [_row(c, ["purpose", "version", "granted", "created_at"]) for c in (await db.scalars(
        select(Consent).where(Consent.user_id == user_id).order_by(Consent.created_at))).all()]
    data["reminders"] = [_row(r, ["id", "title", "due_at", "recurrence", "status", "created_at"]) for r in (await db.scalars(
        select(Reminder).where(Reminder.user_id == user_id))).all()]
    turns = (await db.scalars(select(ConversationMessage).where(ConversationMessage.user_id == user_id)
                              .order_by(ConversationMessage.created_at))).all()
    data["conversations"] = [
        {**_row(c, ["id", "title", "channel", "created_at", "last_message_at"]),
         "messages": [_row(m, ["role", "text", "created_at"]) for m in turns if m.conversation_id == c.id]}
        for c in (await db.scalars(select(Conversation).where(Conversation.user_id == user_id)
                                   .order_by(Conversation.created_at))).all()
    ]
    data["voice"] = await _voice_export(db, user_id)
    if household is None:
        return data
    hid = household.id
    data["household"] = _row(household, ["id", "name", "emirate", "synthetic", "created_at"])
    rows = await list_employees_with_docs(db, hid)
    # DC2 values are decrypted only into the export the owner approved (ADR 0010).
    data["members"] = [
        {**_row(m, ["id", "full_name", "relationship", "nationality", "birth_date", "is_emergency_contact"]),
         "phone": await member_phone(db, m),
         "sponsor_id": str(m.sponsor_id) if m.sponsor_id else None,
         "documents": [{**_row(d, ["id", "doc_type", "issue_date", "expiry_date", "source"]),
                        "number": await document_number(db, d, hid)} for d in docs]}
        for m, docs in rows
    ]

    async def all_of(model, *extra):
        return (await db.scalars(select(model).where(model.tenant_id == hid, model.deleted_at.is_(None), *extra))).all()

    data["tasks"] = [_row(t, ["id", "kind", "title", "notes", "due_at", "recurrence", "amount", "status", "visibility"])
                     for t in await all_of(Task)]
    data["calendar_events"] = [_row(e, ["id", "title", "starts_at", "ends_at", "location", "visibility"])
                               for e in await all_of(CalendarEvent)]
    lists = await all_of(ShoppingList)
    items = await all_of(ShoppingListItem)
    data["shopping_lists"] = [
        {**_row(sl, ["id", "name", "visibility"]),
         "items": [_row(i, ["title", "quantity", "done"]) for i in items if i.list_id == sl.id]} for sl in lists
    ]
    data["expenses"] = [_row(e, ["id", "amount", "currency", "category", "merchant", "spent_on", "payment_method_label",
                                 "recurring"]) for e in await all_of(Expense)]
    data["budgets"] = [_row(b, ["period", "category", "limit_amount", "currency"]) for b in (await db.scalars(
        select(Budget).where(Budget.tenant_id == hid))).all()]
    data["memories"] = [_row(m, ["id", "kind", "content", "source", "visibility", "created_at"])
                        for m in await all_of(MemoryRecord, MemoryRecord.owner_user_id == user_id)]
    return data


async def _voice_export(db: AsyncSession, user_id: uuid.UUID) -> dict:
    """Voice consent records, profiles and the metadata of their takes with each quality verdict
    (ADR 0041, ADR 0042). The audio itself stays encrypted in the voice store."""
    from app.db.models.voice import VoiceConsentRecord, VoiceProfile, VoiceQualityReport, VoiceRecording

    consents = (await db.scalars(select(VoiceConsentRecord).where(VoiceConsentRecord.user_id == user_id)
                                 .order_by(VoiceConsentRecord.created_at))).all()
    profiles = (await db.scalars(select(VoiceProfile).where(VoiceProfile.user_id == user_id)
                                 .order_by(VoiceProfile.created_at))).all()
    takes = (await db.execute(
        select(VoiceRecording, VoiceQualityReport.verdict, VoiceQualityReport.reasons)
        .outerjoin(VoiceQualityReport, VoiceQualityReport.recording_id == VoiceRecording.id)
        .where(VoiceRecording.user_id == user_id).order_by(VoiceRecording.created_at))).all()
    return {
        "consents": [{**_row(c, ["purpose", "granted", "statement_version", "statement_sha256", "typed_name",
                                 "created_at"]), "spoken_clip_kept": c.spoken_object_key is not None} for c in consents],
        "profiles": [_row(p, ["id", "name", "state", "languages", "provider", "tier", "created_at", "deleted_at"])
                     for p in profiles],
        "recordings": [{**_row(r, ["profile_id", "script_line_id", "duration_ms", "status", "created_at", "deleted_at"]),
                        "verdict": verdict, "reasons": [x for x in (reasons or "").split(",") if x],
                        "audio_kept": r.object_key is not None} for r, verdict, reasons in takes],
    }


# --------------------------------------------------------------------------- synthetic seed (Phase 2 extras)

_BIRTHDAYS = {"Omar Haddad": (1984, -40), "Lina Haddad": (1988, 120), "Adam Haddad": (2015, 6)}


# UAE public holidays with a fixed date (the Eid and other Islamic holidays move every year).
_FIXED_HOLIDAYS = {(1, 1), (12, 2), (12, 3)}


def school_day(today: date, days: int) -> date:
    """The first Monday to Thursday from `days` ahead that is not a fixed public holiday: the demo's
    school events never land on 1 January, a weekend or the short Friday."""
    day = today + timedelta(days=days)
    while day.weekday() > 3 or (day.month, day.day) in _FIXED_HOLIDAYS:
        day += timedelta(days=1)
    return day


DEWA_BILL = "Electricity and water bill (pay in the DEWA app)"


def _learning_history(hid: uuid.UUID, user_id: uuid.UUID, at) -> list[Task]:
    """Synthetic past, for "SPIDY learns" (ADR 0049): a toll top-up paid by
    hand three months running, an electricity bill paid late twice in three,
    and last year's residence visa renewal, which took 19 days."""

    def done(kind: str, title: str, due: int | None, paid: int, created: int | None = None, **kw) -> Task:
        return Task(tenant_id=hid, created_by=user_id, kind=kind, title=title, status="done",
                    due_at=at(due) if due is not None else None, done_at=at(paid, 18),
                    created_at=at(created if created is not None else min(paid, due if due is not None else paid) - 7),
                    source="synthetic", **kw)

    return [
        *(done("bill", "Top up Salik (road tolls)", None, day, amount=Decimal("100.00")) for day in (-90, -61, -30)),
        done("bill", DEWA_BILL, -86, -83, amount=Decimal("610.00")),
        done("bill", DEWA_BILL, -56, -52, amount=Decimal("625.00")),
        done("bill", DEWA_BILL, -25, -26, amount=Decimal("640.00")),
        done("task", "Renew Omar Haddad's residence visa", None, -381, created=-400, priority=1),
    ]


async def seed_personal_extras(db: AsyncSession, household: FamilyGroup, user_id: uuid.UUID, today: date) -> bool:
    """Adds synthetic tasks, lists, money and events to the synthetic demo
    household, once. Never touches a household that is not synthetic."""
    if not household.synthetic:
        return False
    already = await db.scalar(select(Task.id).where(Task.tenant_id == household.id).limit(1))
    if already is not None:
        return False
    people = {m.full_name: m for m in await members(db, household.id)}

    def at(days: int, hour: int = 9) -> datetime:
        return datetime.combine(today + timedelta(days=days), time(hour), UAE_TZ)

    for name, (year, offset) in _BIRTHDAYS.items():
        if name in people and people[name].birth_date is None:
            day = today + timedelta(days=offset)
            try:
                people[name].birth_date = day.replace(year=year)
            except ValueError:
                people[name].birth_date = date(year, 3, 1)
    swimming, meeting = ((school_day(today, n) - today).days for n in (2, 3))
    adam, lina = people.get("Adam Haddad"), people.get("Lina Haddad")
    hid = household.id

    def task(kind: str, title: str, days: int | None, **kw) -> Task:
        return Task(tenant_id=hid, created_by=user_id, kind=kind, title=title,
                    due_at=at(days) if days is not None else None, source="synthetic", **kw)

    db.add_all([
        task("bill", DEWA_BILL, 5, amount=Decimal("640.00"), recurrence="monthly"),
        task("bill", "Rent cheque 2 of 4", 24, amount=Decimal("21250.00"), visibility="household"),
        task("subscription", "Video streaming subscription", 12, amount=Decimal("55.00"), recurrence="monthly"),
        task("subscription", "Mobile plan", 18, amount=Decimal("199.00"), recurrence="monthly"),
        task("chore", "Water the balcony plants", 1, recurrence="weekly", visibility="household",
             assignee_member_id=adam.id if adam else None),
        task("school", "Adam: swimming class (bring the towel)", swimming, recurrence="weekly", visibility="household",
             assignee_member_id=adam.id if adam else None),
        task("task", "Book a passport photo for Adam", 0, priority=1),
        task("note", "Ask the landlord about the AC service before summer", None),
    ])
    db.add_all(_learning_history(hid, user_id, at))
    groceries = ShoppingList(tenant_id=hid, owner_user_id=user_id, name="Family groceries", visibility="household")
    db.add(groceries)
    await db.flush()
    for title, qty in (("Milk", "2 L"), ("Eggs", "12"), ("Arabic bread", "1 bag"), ("Dates", "500 g")):
        db.add(ShoppingListItem(tenant_id=hid, list_id=groceries.id, title=title, quantity=qty, added_by=user_id))

    this_month = today.replace(day=1)
    last_month = (this_month - timedelta(days=1)).replace(day=1)
    spends = [
        (this_month, 0, "groceries", "Supermarket", "412.50"), (this_month, 2, "fuel", "Petrol station", "185.00"),
        (this_month, 3, "dining", "Family dinner", "260.00"), (this_month, 5, "groceries", "Supermarket", "1380.00"),
        (this_month, 6, "school", "School trip fee", "150.00"), (this_month, 7, "utilities", "Electricity and water", "640.00"),
        (this_month, 8, "groceries", "Supermarket", "495.00"),
        (last_month, 1, "groceries", "Supermarket", "1520.00"), (last_month, 4, "fuel", "Petrol station", "390.00"),
        (last_month, 9, "dining", "Family dinner", "540.00"), (last_month, 12, "utilities", "Electricity and water", "610.00"),
        (last_month, 20, "health", "Pharmacy", "95.00"),
    ]
    for month_start, offset, category, merchant, amount in spends:
        day = min(month_start + timedelta(days=offset), today) if month_start == this_month else month_start + timedelta(days=offset)
        db.add(Expense(tenant_id=hid, owner_user_id=user_id, amount=Decimal(amount), category=category,
                       merchant=merchant, spent_on=day, source="synthetic"))
    period = f"{today.year:04d}-{today.month:02d}"
    for category, limit in (("groceries", "2500"), ("dining", "800"), ("fuel", "600")):
        db.add(Budget(tenant_id=hid, owner_user_id=user_id, period=period, category=category, limit_amount=Decimal(limit)))
    db.add_all([
        CalendarEvent(tenant_id=hid, owner_user_id=user_id, title="Parent-teacher meeting", starts_at=at(meeting, 16),
                      ends_at=at(meeting, 17), location="School", visibility="household", source="synthetic",
                      member_ids=[str(m.id) for m in (adam, lina) if m]),
        CalendarEvent(tenant_id=hid, owner_user_id=user_id, title="Dentist check-up", starts_at=at(9, 11),
                      location="Clinic", visibility="private", source="synthetic",
                      member_ids=[str(lina.id)] if lina else []),
    ])
    await db.commit()
    return True
