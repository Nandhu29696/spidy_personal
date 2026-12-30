"""Household document data access, demo seeding, renewal-pack building and
execution, plus the agent trace recorder."""

import hashlib
import json
import time
import uuid
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.compliance.ics import build_calendar
from app.compliance.names import same_in_other_script
from app.compliance.planner import SEVERITY_RANK, DocInput, MemberPlan, PlanStep, SponsorInfo, plan_for_person
from app.compliance.rules import DOC_LABELS
from app.db.models.compliance import AgentEvent, FamilyGroup, FamilyMember, Document
from app.core.time import as_aware_utc
from app.db.models.delivery import Delivery
from app.db.models.household import Task
from app.db.models.pending_action import PendingAction
from app.db.models.reminder import Reminder
from app.household.alarms import create_reminder_task
from app.db.membership import first_household, owner_membership
from app.db.tenancy import set_context
from app.core.outbox import ensure_household_schedules
from app.household.sensitive import set_document_number

# Dates are UAE dates (UTC+4, no daylight saving) — a fixed offset,
# so no tz database is needed on Windows hosts.
UAE_TZ = timezone(timedelta(hours=4), name="GST")


def uae_today() -> date:
    return datetime.now(UAE_TZ).date()


def uae_now_words(now: datetime | None = None) -> str:
    """Today for the model: weekday, date, time and the dates of the coming week. Given only a date, it
    turned "on Saturday" into a Saturday of another year (29 Dec 2026)."""
    now = (now or datetime.now(UAE_TZ)).astimezone(UAE_TZ)
    week = ", ".join(f"{day:%A} {day.date().isoformat()}" for day in (now + timedelta(days=n) for n in range(1, 8)))
    return f"{now:%A} {now.date().isoformat()} and the time is {now:%H:%M} (UTC+4). The coming days are {week}"


def payload_hash(tool_id: str, args: dict) -> str:
    canonical = json.dumps({"tool_id": tool_id, "args": args}, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


# --------------------------------------------------------------------------- trace


class Trace:
    """Records one agent run as ordered, user-visible steps (AgentEvent rows).
    Rows are added to the session; the caller's commit persists them."""

    def __init__(self, db: AsyncSession, user_id: uuid.UUID, run_id: uuid.UUID | None = None) -> None:
        self._db = db
        self._user_id = user_id
        self.run_id = run_id or uuid.uuid4()
        self.steps: list[AgentEvent] = []
        self._started = time.perf_counter()

    def add(self, agent: str, kind: str, title: str, detail: dict | None = None, duration_ms: int | None = None) -> AgentEvent:
        event = AgentEvent(
            user_id=self._user_id,
            run_id=self.run_id,
            seq=len(self.steps) + 1,
            agent=agent,
            kind=kind,
            title=title[:300],
            detail=detail or {},
            duration_ms=duration_ms,
        )
        self._db.add(event)
        self.steps.append(event)
        return event

    def elapsed_ms(self) -> int:
        return int((time.perf_counter() - self._started) * 1000)


# --------------------------------------------------------------------------- records


async def get_company(db: AsyncSession, user_id: uuid.UUID) -> FamilyGroup | None:
    """The user's household: the first one they are admitted to (ADR 0022)."""
    return await first_household(db, user_id)


async def list_employees_with_docs(
    db: AsyncSession, company_id: uuid.UUID
) -> list[tuple[FamilyMember, list[Document]]]:
    employees = (
        await db.scalars(select(FamilyMember).where(FamilyMember.tenant_id == company_id).order_by(FamilyMember.full_name))
    ).all()
    if not employees:
        return []
    docs = (
        await db.scalars(
            select(Document).where(
                Document.member_id.in_([e.id for e in employees]), Document.deleted_at.is_(None)
            )
        )
    ).all()
    by_employee: dict[uuid.UUID, list[Document]] = {e.id: [] for e in employees}
    for doc in docs:
        by_employee[doc.member_id].append(doc)
    return [(e, by_employee[e.id]) for e in employees]


def _latest_inputs(docs: list[Document]) -> list[DocInput]:
    # If a type was recorded twice (e.g. a newer scan), the latest expiry wins.
    latest: dict[str, Document] = {}
    for d in docs:
        if d.doc_type not in latest or d.expiry_date > latest[d.doc_type].expiry_date:
            latest[d.doc_type] = d
    return [DocInput(doc_type=d.doc_type, expiry_date=d.expiry_date) for d in latest.values()]


def household_plans(rows: list[tuple[FamilyMember, list[Document]]], today: date) -> list[tuple[FamilyMember, MemberPlan]]:
    """Plans for a family: sponsors first, then each dependant planned
    against their sponsor's residence visa."""
    by_id = {e.id: (e, docs) for e, docs in rows}
    sponsor_ids = {e.sponsor_id for e, _ in rows if e.sponsor_id}
    own_plans = {e.id: plan_for_person(e.full_name, _latest_inputs(d), today, is_sponsor=e.id in sponsor_ids) for e, d in rows}
    result = []
    for e, docs in rows:
        sponsor = by_id.get(e.sponsor_id) if e.sponsor_id else None
        if sponsor is None:
            result.append((e, own_plans[e.id]))
            continue
        sponsor_plan = own_plans[sponsor[0].id]
        visa = next((d for d in sponsor_plan.documents if d.doc_type == "residence_visa"), None)
        start = next((s.start_by for s in sponsor_plan.steps if s.doc_type == "residence_visa"), None)
        info = SponsorInfo(name=sponsor[0].full_name.split()[0], visa=visa,
                           visa_start=date.fromisoformat(start) if start else None)
        result.append((e, plan_for_person(e.full_name, _latest_inputs(docs), today, sponsor=info, is_sponsor=e.id in sponsor_ids)))
    return result


def renewal_order(plans: list[tuple[FamilyMember, MemberPlan]]) -> list[list[tuple[MemberPlan, PlanStep]]]:
    """The whole family's renewals in the order they can be done, as Home shows
    them ("SPIDY caught this", app/src/home/chain.ts): the first group can start
    now, and each later group waits for something in an earlier one."""
    steps = {(m.id, s.doc_type): (m, plan, s) for m, plan in plans for s in plan.steps}
    stages: dict[tuple, int] = {}

    def stage(key: tuple) -> int:
        if key not in stages:
            stages[key] = 0  # the planner makes no cycles; this stops one anyway
            member, _, step = steps[key]
            waits = [(member.sponsor_id, "residence_visa") if w.startswith("sponsor:") else (member.id, w) for w in step.after]
            stages[key] = max((stage(w) + 1 for w in waits if w in steps and w != key), default=0)
        return stages[key]

    groups: dict[int, list[tuple[MemberPlan, PlanStep]]] = {}
    for key, (_, plan, step) in steps.items():
        groups.setdefault(stage(key), []).append((plan, step))
    return [groups[n] for n in sorted(groups)]


async def company_plans(db: AsyncSession, user_id: uuid.UUID, today: date) -> tuple[FamilyGroup | None, list[tuple[FamilyMember, MemberPlan]]]:
    company = await get_company(db, user_id)
    if company is None:
        return None, []
    return company, await plans_for(db, company, today)


async def plans_for(db: AsyncSession, company: FamilyGroup, today: date) -> list[tuple[FamilyMember, MemberPlan]]:
    """Every member's plan in one household, most severe first."""
    rows = await list_employees_with_docs(db, company.id)
    plans = household_plans(rows, today)
    plans.sort(key=lambda p: -SEVERITY_RANK[p[1].severity])
    return plans


def _normalise(text: str) -> str:
    return " ".join(text.lower().replace(".", " ").split())


async def find_employee(db: AsyncSession, user_id: uuid.UUID, name_or_id: str) -> tuple[FamilyMember | None, list[FamilyMember]]:
    """Returns (match, candidates). match is None when nothing or several match."""
    company = await get_company(db, user_id)
    if company is None or not name_or_id:
        return None, []
    employees = (await db.scalars(select(FamilyMember).where(FamilyMember.tenant_id == company.id))).all()
    try:
        wanted_id = uuid.UUID(name_or_id)
        exact = [e for e in employees if e.id == wanted_id]
        return (exact[0] if exact else None), exact
    except ValueError:
        pass
    query = _normalise(name_or_id)
    if query in ("me", "my", "myself", "mine", "i"):
        own = [e for e in employees if e.relationship == "self"]
        return (own[0] if len(own) == 1 else None), own
    exact = [e for e in employees if _normalise(e.full_name) == query]
    if len(exact) == 1:
        return exact[0], exact
    # Every word the user said must be in the name: "Lina" finds Lina Haddad, but
    # "Zed Haddad" must not match the whole family through the shared surname.
    tokens = set(query.split())
    partial = [e for e in employees if tokens <= set(_normalise(e.full_name).split())]
    # آدم for Adam: the same name in the other alphabet.
    partial = partial or [e for e in employees if same_in_other_script(query, e.full_name)]
    if len(partial) == 1:
        return partial[0], partial
    return None, partial


# --------------------------------------------------------------------------- demo seed

def brief_sentence(company, plans) -> tuple[str, list[dict]]:
    """Today's brief as one sentence, and the alerts behind it, most urgent first.
    Shared by the Home brief (GET /compliance/briefing) and the daily summary
    notification (worker expiry_scan), so both say the same thing."""
    alerts = []
    for employee, plan in plans:
        for doc in plan.documents:
            if doc.status in ("expired", "urgent"):
                alerts.append({"member": plan.name, "member_id": str(employee.id), "document": doc.label,
                               "doc_type": doc.doc_type, "days_left": doc.days_left, "status": doc.status})
    alerts.sort(key=lambda a: a["days_left"])
    upcoming = sum(1 for _, plan in plans for doc in plan.documents if doc.status == "due")
    if company is None:
        sentence = "No household is set up yet, so there is nothing to check."
    elif not alerts:
        sentence = (
            f"Nothing is urgent today. {upcoming} renewal{'s are' if upcoming != 1 else ' is'} coming up; SPIDY is watching."
            if upcoming else "Everything is on track. Nothing needs your attention today."
        )
    else:
        first = alerts[0]
        when = (f"expired {-first['days_left']} days ago" if first["days_left"] < 0
                else f"expires in {first['days_left']} days")
        sentence = (f"{len(alerts)} item{'s' if len(alerts) != 1 else ''} need{'s' if len(alerts) == 1 else ''} "
                    f"attention. Most urgent: {first['member']}'s {first['document']} {when}.")
        if upcoming:
            sentence += f" {upcoming} more {'are' if upcoming != 1 else 'is'} coming up."
    return sentence, alerts


SYNTHETIC_HOUSEHOLD = "The Haddad family (synthetic demo)"

# A calm family with one story worth catching (arranged for judges, 13 Dec
# 2026): most documents are fine, but the son's passport has expired, his
# visa is due, and his visa waits for both that passport and his father's
# visa, which in turn needs the father's health insurance renewed first.
# Lina's visa was issued later and has months left. 6 of 16 documents need
# action. All names and numbers are invented.
_SYNTHETIC_FAMILY = (
    ("Omar Haddad", "self", None, {
        "passport": 1460, "health_insurance": 12, "residence_visa": 26, "emirates_id": 26,
        "vehicle_insurance": 240, "vehicle_registration": 250, "driving_licence": 900, "tenancy_contract": 200,
    }),
    ("Lina Haddad", "spouse", "Omar Haddad", {"passport": 1200, "health_insurance": 200, "residence_visa": 300, "emirates_id": 300}),
    ("Adam Haddad", "child", "Omar Haddad", {"passport": -3, "health_insurance": 200, "residence_visa": 30, "emirates_id": 30}),
)
_RELATION_LABEL = {"self": "You (visa sponsor)", "spouse": "Spouse", "child": "Son", "parent": "Parent"}


def demo_number(name: str, doc_type: str) -> str:
    """An invented document number: its own for every document, the same in every demo family."""
    digits = int(hashlib.sha256(f"{name}:{doc_type}".encode()).hexdigest(), 16) % 900_000 + 100_000
    return f"DEMO-{doc_type[:2].upper()}-{digits}"


async def _seed_household(db: AsyncSession, user_id: uuid.UUID, today: date) -> FamilyGroup:
    home = FamilyGroup(owner_user_id=user_id, name=SYNTHETIC_HOUSEHOLD, emirate="Dubai", synthetic=True)
    db.add(home)
    await db.flush()
    await set_context(db, user_id, home.id)  # the new household is now this session's RLS tenant
    await ensure_household_schedules(db, home.id, user_id)  # daily expiry scan (ADR 0012)
    ids: dict[str, uuid.UUID] = {}
    for name, relation, sponsor, offsets in _SYNTHETIC_FAMILY:
        member = FamilyMember(
            tenant_id=home.id, full_name=name, role=_RELATION_LABEL.get(relation), relationship=relation,
            sponsor_id=ids.get(sponsor) if sponsor else None,
        )
        db.add(member)
        await db.flush()
        ids[name] = member.id
        for doc_type, offset in offsets.items():
            doc = Document(tenant_id=home.id, member_id=member.id, doc_type=doc_type,
                           expiry_date=today + timedelta(days=offset), source="synthetic")
            await set_document_number(db, doc, home.id, demo_number(name, doc_type))
            db.add(doc)
    db.add(owner_membership(home, member_id=ids.get(_SYNTHETIC_FAMILY[0][0])))  # the owner is the "self" member
    await db.commit()
    return home


async def seed_demo(db: AsyncSession, user_id: uuid.UUID, today: date) -> tuple[FamilyGroup, bool]:
    """Idempotent: returns (household, created). Never touches a real household.
    Seeds the synthetic demo family."""
    existing = await get_company(db, user_id)
    if existing is not None:
        return existing, False
    return await _seed_household(db, user_id, today), True


# --------------------------------------------------------------------------- renewal pack


def _and(names: list[str]) -> str:
    return names[0] if len(names) < 2 else f"{', '.join(names[:-1])} and {names[-1]}"


def _draft_text(first_name: str, plan: MemberPlan, reader: str | None = None) -> str:
    """The message in a pack, from the same steps and waits as Home's order: what can start now, then
    what each later renewal waits for. `reader` is the parent it is written to, for a child's renewals."""
    whose = f"{first_name}'s" if reader else "your"
    ready = [DOC_LABELS[s.doc_type] for s in plan.steps if not s.after]
    lines = [f"{whose} {_and(ready)} renewal{'s' if len(ready) > 1 else ''} can start now."] if ready else []
    for step in (s for s in plan.steps if s.after):
        waits = [f"{w.split(':', 1)[1]}'s residence visa" if w.startswith("sponsor:") else f"{whose} {DOC_LABELS[w]}"
                 for w in step.after]
        lines.append(f"{'Your' if lines and not reader else whose} {DOC_LABELS[step.doc_type]} comes after {_and(waits)}.")
    return (f"Hi {reader or first_name}, {' '.join(lines)} Please keep a recent photo and {whose} current documents ready. "
            "SPIDY has put the dates in our calendar.")


def is_minor(member: FamilyMember, today: date) -> bool:
    """A child of the family, unless the record's birth date says they are 18 or older."""
    if member.relationship != "child":
        return False
    born = member.birth_date
    return born is None or today.year - born.year - ((today.month, today.day) < (born.month, born.day)) < 18


def parent_to_write_to(family: list[FamilyMember]) -> FamilyMember | None:
    """Who a child's message goes to: the owner's spouse, since the owner is the one sending it; else the owner."""
    return next((m for wanted in ("spouse", "self") for m in family if m.relationship == wanted), None)


def build_renewal_pack(employee: FamilyMember, plan: MemberPlan, company_name: str,
                       parent: FamilyMember | None = None) -> dict | None:
    """The exact payload the owner approves. Execution performs exactly this
    and nothing else (its hash is bound to the approval)."""
    if not plan.steps:
        return None
    first_name = employee.full_name.split()[0]
    reminders = [
        {
            "title": f"{step.action} for {employee.full_name}",
            "due_at": f"{step.start_by}T09:00:00+04:00",
        }
        for step in plan.steps
    ]
    events = [
        {
            "date": step.start_by,
            "summary": f"SPIDY: {step.action} – {employee.full_name}",
            "description": f"{step.reason} Verify current requirements: {', '.join(step.verify_at)}",
        }
        for step in plan.steps
    ]
    # Your own renewals: reminders and calendar only, no message.
    # A child's message is written to a parent, never to the child.
    to = parent.full_name if parent else employee.full_name
    draft = None if employee.relationship == "self" else _draft_text(first_name, plan, to.split()[0] if parent else None)
    return {
        "member_id": str(employee.id),
        "member": employee.full_name,
        "renewals": [DOC_LABELS[step.doc_type] for step in plan.steps],
        "reminders": reminders,
        "calendar_events": events,
        "draft_message": {"to": to, "text": draft, "channel": "share_sheet"} if draft else None,
    }


def pack_summary(pack: dict) -> str:
    n = len(pack["reminders"])
    items = f"{n} reminder{'s' if n != 1 else ''}"
    if pack.get("renewals"):  # the renewals on the card, in its order
        items = f"{_and(pack['renewals'])}{', in that order' if n > 1 else ''}, with {items}"
    draft = pack.get("draft_message")
    items += f", a calendar file and a draft message to {draft['to'].split()[0]}" if draft else " and a calendar file"
    email, google = pack.get("email_to"), pack.get("calendar_to")
    if email:  # ADR 0054: the person's own verified address, named in what they approve
        items += f", the checklist emailed to you at {email['masked']}"
    if google:  # and their own connected Google Calendar
        items += f", the dates added to your Google Calendar ({google['account']})"
    safety = ("Nothing is paid or submitted, and nothing goes to anyone else." if email or google
              else "Nothing is sent or paid.")
    return f"I've prepared a renewal pack for {pack['member']}: {items}. {safety} Approve it on this device?"


async def pack_reminders(db: AsyncSession, user_id: uuid.UUID, pack: dict) -> list[Reminder | None]:
    """For each reminder of a pack, the one already saved for the same document, person and date, or None. Two dates
    that have both come are the same: "start now" is dated today, whenever the pack is made."""
    titles = [item["title"] for item in pack["reminders"]]
    rows = (await db.scalars(select(Reminder).where(
        Reminder.user_id == user_id, Reminder.title.in_(titles), Reminder.status.in_(("active", "done")))
        .order_by(Reminder.created_at.desc()))).all()
    today = uae_today()

    def day(when: datetime) -> date:
        return max(as_aware_utc(when).astimezone(UAE_TZ).date(), today)

    # An open one before a finished one, else the newest.
    rows = sorted(rows, key=lambda r: r.status != "active")
    return [next((r for r in rows if r.title == item["title"]
                  and day(r.due_at) == day(datetime.fromisoformat(item["due_at"]))), None) for item in pack["reminders"]]


async def already_prepared(db: AsyncSession, user_id: uuid.UUID, pack: dict) -> bool:
    """This pack was approved before and nothing has changed: every reminder in it is saved, and one is still open."""
    saved = await pack_reminders(db, user_id, pack)
    return bool(saved) and all(saved) and any(r.status == "active" for r in saved)


async def sending_changed(db: AsyncSession, user_id: uuid.UUID, pack: dict) -> bool:
    """Whether the pack would be sent somewhere else than when it was last approved (the person's own e-mail or Google
    Calendar), or did not arrive there: then it is worth approving again, though its reminders are saved."""
    rows = (await db.scalars(select(PendingAction).where(
        PendingAction.user_id == user_id, PendingAction.tool_id == "prepare_renewal_pack",
        PendingAction.status == "executed").order_by(PendingAction.created_at.desc()))).all()
    last = next((a for a in rows if a.args.get("member_id") == pack["member_id"]), None)
    if last is None:
        return False
    if any(last.args.get(k) != pack.get(k) for k in ("email_to", "calendar_to")):
        return True
    return await db.scalar(select(Delivery.id).where(
        Delivery.action_id == last.id, Delivery.status == "failed").limit(1)) is not None


async def execute_pack(db: AsyncSession, user_id: uuid.UUID, pack: dict) -> dict:
    created: list[str] = []
    if pack.get("member_id"):  # two approvals at the same moment take turns, so the second finds the first's reminders
        await db.scalar(select(FamilyMember.id).where(FamilyMember.id == uuid.UUID(pack["member_id"])).with_for_update())
    saved = await pack_reminders(db, user_id, pack)
    for item, old in zip(pack["reminders"], saved, strict=True):
        due_at = datetime.fromisoformat(item["due_at"]).astimezone(timezone.utc)
        if old is not None and old.status == "active":  # never a second open reminder; its date is the approved one
            old.due_at = due_at
            if old.task_id is not None and (task := await db.get(Task, old.task_id)) is not None:
                task.due_at = due_at
            created.append(str(old.id))
            continue
        # ADR 0008: each pack reminder is a task in Plan with this row as its alarm.
        reminder = await create_reminder_task(db, user_id, item["title"], due_at)
        created.append(str(reminder.id))
    calendar = build_calendar(
        [(date.fromisoformat(e["date"]), e["summary"], e["description"]) for e in pack["calendar_events"]]
    )
    await db.commit()
    return {
        "reminder_ids": created,
        "calendar_ics": calendar,
        "draft_message": pack.get("draft_message"),
        **({"email_to": pack["email_to"]["masked"]} if pack.get("email_to") else {}),
        **({"calendar_to": pack["calendar_to"]["account"]} if pack.get("calendar_to") else {}),
    }
