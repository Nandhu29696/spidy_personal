"""Phase 2 household tools: P3 daily life (tasks, lists, calendar), P5
finance, P2 memory, plus the app-only L3 tools behind the document vault and
privacy screens.

Levels (§10): L0 reads run at once; L1 own, reversible writes run at once and
can be undone for 24 hours; L2 writes that touch other family members (a
shared list, a task for someone else) and L3 actions become a PendingAction
first. Every write tool's handler accepts either the model's raw args (L1) or
the payload its `prepare` built and the owner approved (L2/L3, marked by
`context.approved`), and checks the household again either way.
"""

import uuid
from datetime import date, datetime, time, timedelta
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.compliance.rules import DOC_LABELS
from app.compliance.service import UAE_TZ, find_employee, uae_today
from app.core.time import as_aware_utc, utcnow
from app.core.words import count
from app.db.models.compliance import FamilyGroup, FamilyMember, Document
from app.db.models.user import User
from app.db.models.household import (
    RECURRENCES,
    TASK_KINDS,
    CalendarEvent,
    Expense,
    MemoryRecord,
    ShoppingList,
    ShoppingListItem,
    Task,
)
from app.db.membership import access_for
from app.db.tenancy import set_context
from app.household import invites
from app.household import memberships
from app.household import removal
from app.household import service as hs
from app.household.memory_filter import MESSAGES, refused_kind
from app.household.alarms import sync_alarms
from app.tools.base import Proposal, SimpleToolSpec, ToolContext, ToolResult

_SELF_WORDS = {"me", "my", "myself", "mine", "i", "self"}
_MAX_ITEMS = 20


def _fail(error: str, hint: str, **extra) -> ToolResult:
    return ToolResult(ok=False, data={"error": error, **extra}, spoken_hint=hint)


def _undo(collection: str, item_id: uuid.UUID) -> dict:
    # Scalars (not a nested dict) so the activity trace keeps them.
    return {"undo_collection": collection, "undo_id": str(item_id)}


async def _household(db: AsyncSession, context: ToolContext) -> FamilyGroup | None:
    return await hs.household_for(db, context.user_id)


def _parse_when(raw: str | None, *, default_hour: int = 9) -> datetime | None:
    """'2026-12-14' -> 09:00 UAE that day; an ISO date-time keeps its time
    (no offset means UAE time)."""
    if not raw:
        return None
    raw = str(raw).strip()
    try:
        if len(raw) == 10:
            return datetime.combine(date.fromisoformat(raw), time(default_hour), UAE_TZ)
        value = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        return value if value.tzinfo else value.replace(tzinfo=UAE_TZ)
    except ValueError:
        raise ValueError("invalid_date")


async def _member(db: AsyncSession, context: ToolContext, name: str | None) -> tuple[FamilyMember | None, dict | None]:
    """Resolves a family member name. Returns (member, error)."""
    if not name or not str(name).strip():
        return None, None
    member, candidates = await find_employee(db, context.user_id, str(name).strip())
    if member is not None:
        return member, None
    if candidates:
        return None, {"error": "ambiguous_member", "candidates": [c.full_name for c in candidates]}
    return None, {"error": "member_not_found", "name": str(name)[:80]}


def _is_other_member(name) -> bool:
    return bool(name) and str(name).strip().lower() not in _SELF_WORDS


def _iso(value: datetime | None) -> str | None:
    return as_aware_utc(value).astimezone(UAE_TZ).isoformat() if value else None


# --------------------------------------------------------------------------- tasks (P3, P6)


async def _task_payload(args: dict, context: ToolContext, db: AsyncSession) -> tuple[dict | None, dict | None]:
    household = await _household(db, context)
    if household is None:
        return None, {"error": "no_household"}
    title = " ".join(str(args.get("title") or "").split())[:300]
    if not title:
        return None, {"error": "missing_title"}
    kind = args.get("kind") or "task"
    if kind not in TASK_KINDS:
        kind = "task"
    recurrence = args.get("recurrence") or ("yearly" if kind == "birthday" else "none")
    if recurrence not in RECURRENCES:
        recurrence = "none"
    try:
        due = _parse_when(args.get("due"))
    except ValueError:
        return None, {"error": "invalid_date"}
    if due is not None and due.date() < uae_today() and recurrence == "none":
        return None, {"error": "date_in_past"}
    member, error = await _member(db, context, args.get("member"))
    if error:
        return None, error
    amount = None
    if args.get("amount") not in (None, ""):
        try:
            amount = str(hs.parse_amount(args["amount"]))
        except HTTPException:
            return None, {"error": "invalid_amount"}
    if hs.contains_card_number(title) or hs.contains_card_number(args.get("notes")):
        return None, {"error": "card_number_refused"}
    shared = bool(args.get("shared")) or (member is not None and member.relationship != "self")
    return {
        "household_id": str(household.id),
        "title": title,
        "kind": kind,
        "due_at": due.isoformat() if due else None,
        "recurrence": recurrence,
        "member_id": str(member.id) if member else None,
        "member": member.full_name if member else None,
        "visibility": "household" if shared else "private",
        "amount": amount,
        "notes": (str(args.get("notes"))[:2000] if args.get("notes") else None),
    }, None


async def _prepare_task(args: dict, context: ToolContext, db: AsyncSession) -> Proposal:
    payload, error = await _task_payload(args, context, db)
    if error:
        return Proposal(args=None, error=error)
    who = f" for {payload['member'].split()[0]}" if payload["member"] else ""
    when = f", due {payload['due_at'][:10]}" if payload["due_at"] else ""
    return Proposal(args=payload, summary=f"Add the {payload['kind']} '{payload['title']}'{who}{when}? "
                                          "It will be shared with the family.")


async def _task_create(args: dict, context: ToolContext, db: AsyncSession) -> ToolResult:
    # Approved (L2) calls run the exact payload the owner confirmed; direct
    # (L1) calls build it from the model's args, never trusting ids in them.
    payload, error = (args, None) if context.approved else await _task_payload(args, context, db)
    if error:
        return ToolResult(ok=False, data=error, spoken_hint="I couldn't add that.")
    household = await _household(db, context)
    if household is None or str(household.id) != payload["household_id"]:
        return _fail("no_household", "There's no household set up.")
    task = Task(
        tenant_id=household.id, created_by=context.user_id, kind=payload["kind"], title=payload["title"],
        notes=payload.get("notes"), due_at=datetime.fromisoformat(payload["due_at"]) if payload["due_at"] else None,
        recurrence=payload["recurrence"], visibility=payload["visibility"], source="agent",
        assignee_member_id=uuid.UUID(payload["member_id"]) if payload["member_id"] else None,
        amount=Decimal(payload["amount"]) if payload.get("amount") else None,
    )
    db.add(task)
    await db.commit()
    return ToolResult(
        ok=True,
        data={"task_id": str(task.id), "title": task.title, "kind": task.kind, "due_at": payload["due_at"],
              "member": payload["member"], "visibility": task.visibility, **_undo("tasks", task.id)},
        spoken_hint=f"Added: {task.title}.",
    )


def _task_level(args: dict) -> int:
    return 2 if args.get("shared") or _is_other_member(args.get("member")) else 1


TASK_CREATE_TOOL = SimpleToolSpec(
    tool_id="task_create",
    description=(
        "Add a task, note, chore, bill reminder, subscription, birthday, routine or school item for the family. "
        "SPIDY only reminds; it never pays bills. Assigning it to another family member or sharing it needs the "
        "user's one-tap confirm."
    ),
    input_schema={
        "type": "object",
        "properties": {
            "title": {"type": "string"},
            "kind": {"type": "string", "enum": list(TASK_KINDS)},
            "due": {"type": "string", "description": "YYYY-MM-DD or ISO 8601 date-time (UAE time)"},
            "member": {"type": "string", "description": "Family member it is for; omit for the user"},
            "shared": {"type": "boolean", "description": "Visible to the whole family"},
            "recurrence": {"type": "string", "enum": list(RECURRENCES)},
            "amount": {"type": "number", "description": "AED, for bills and subscriptions"},
            "notes": {"type": "string"},
        },
        "required": ["title"],
    },
    risk_level=1,
    handler=_task_create,
    agent="doer",
    prepare=_prepare_task,
    level_for=_task_level,
    approval_ttl_seconds=600,
)


async def _task_list(args: dict, context: ToolContext, db: AsyncSession) -> ToolResult:
    household = await _household(db, context)
    if household is None:
        return _fail("no_household", "There's no household set up.")
    query = select(Task).where(Task.tenant_id == household.id, Task.deleted_at.is_(None),
                               Task.status == (args.get("status") or "open"))
    if args.get("kind") in TASK_KINDS:
        query = query.where(Task.kind == args["kind"])
    if args.get("member"):
        member, error = await _member(db, context, args["member"])
        if error:
            return ToolResult(ok=False, data=error, spoken_hint="I couldn't find that person.")
        query = query.where(Task.assignee_member_id == member.id)
    rows = (await db.scalars(query.order_by(Task.due_at.is_(None), Task.due_at, Task.created_at).limit(20))).all()
    people = {m.id: m.full_name for m in await hs.members(db, household.id)}
    items = [{"title": t.title, "kind": t.kind, "due_at": _iso(t.due_at), "member": people.get(t.assignee_member_id),
              "amount": hs.money(t.amount), "recurrence": t.recurrence} for t in rows]
    return ToolResult(ok=True, data={"count": len(items), "items": items}, spoken_hint=f"{count(len(items), 'open item')}.")


TASK_LIST_TOOL = SimpleToolSpec(
    tool_id="task_list",
    description="List the family's open tasks, notes, chores, bills, subscriptions, birthdays and school items.",
    input_schema={
        "type": "object",
        "properties": {
            "kind": {"type": "string", "enum": list(TASK_KINDS)},
            "member": {"type": "string"},
            "status": {"type": "string", "enum": ["open", "done"]},
        },
    },
    risk_level=0,
    handler=_task_list,
    agent="planner",
)


async def _task_complete(args: dict, context: ToolContext, db: AsyncSession) -> ToolResult:
    household = await _household(db, context)
    if household is None:
        return _fail("no_household", "There's no household set up.")
    wanted = " ".join(str(args.get("title") or "").lower().split())
    if not wanted:
        return _fail("missing_title", "Which one?")
    rows = (await db.scalars(select(Task).where(
        Task.tenant_id == household.id, Task.deleted_at.is_(None), Task.status == "open"))).all()
    matches = [t for t in rows if wanted in t.title.lower()]
    if len(matches) != 1:
        return _fail("not_found" if not matches else "ambiguous", "I couldn't tell which item you mean.",
                     candidates=[t.title for t in matches][:5])
    task = matches[0]
    task.status, task.done_at, task.updated_at = "done", utcnow(), utcnow()
    await sync_alarms(db, task)
    await db.commit()
    return ToolResult(ok=True, data={"task_id": str(task.id), "title": task.title, "status": "done"},
                      spoken_hint=f"Marked done: {task.title}.")


TASK_COMPLETE_TOOL = SimpleToolSpec(
    tool_id="task_complete",
    description="Mark one open task, chore or bill reminder as done, found by (part of) its title.",
    input_schema={"type": "object", "properties": {"title": {"type": "string"}}, "required": ["title"]},
    risk_level=1,
    handler=_task_complete,
    agent="doer",
)


# --------------------------------------------------------------------------- shopping (P3, P6)


def _clean_items(raw) -> list[dict]:
    items = []
    for entry in (raw or [])[:_MAX_ITEMS]:
        if isinstance(entry, dict):
            title, qty = entry.get("title"), entry.get("quantity")
        else:
            title, qty = entry, None
        title = " ".join(str(title or "").split())[:200]
        if title:
            items.append({"title": title, "quantity": (str(qty)[:40] if qty else None)})
    return items


async def _shopping_payload(args: dict, context: ToolContext, db: AsyncSession) -> tuple[dict | None, dict | None]:
    household = await _household(db, context)
    if household is None:
        return None, {"error": "no_household"}
    items = _clean_items(args.get("items"))
    if not items:
        return None, {"error": "no_items"}
    shopping_list = await hs.default_shopping_list(db, household, context.user_id)
    await db.commit()
    return {"household_id": str(household.id), "list_id": str(shopping_list.id), "list": shopping_list.name,
            "items": items}, None


async def _prepare_shopping(args: dict, context: ToolContext, db: AsyncSession) -> Proposal:
    payload, error = await _shopping_payload(args, context, db)
    if error:
        return Proposal(args=None, error=error)
    names = ", ".join(i["title"] for i in payload["items"][:6]) + ("…" if len(payload["items"]) > 6 else "")
    return Proposal(args=payload, summary=f"Add {names} to the shared '{payload['list']}' list? Everyone in the family sees it.")


async def _shopping_add(args: dict, context: ToolContext, db: AsyncSession) -> ToolResult:
    # Approved (L2) calls run the exact payload the owner confirmed; direct
    # (L1) calls build it from the model's args, never trusting ids in them.
    payload, error = (args, None) if context.approved else await _shopping_payload(args, context, db)
    if error:
        return ToolResult(ok=False, data=error, spoken_hint="I couldn't add that.")
    household = await _household(db, context)
    shopping_list = await db.get(ShoppingList, uuid.UUID(payload["list_id"]))
    if household is None or shopping_list is None or shopping_list.tenant_id != household.id:
        return _fail("list_not_found", "I couldn't find that list.")
    for item in payload["items"]:
        db.add(ShoppingListItem(tenant_id=household.id, list_id=shopping_list.id, title=item["title"],
                                quantity=item["quantity"], added_by=context.user_id))
    await db.commit()
    return ToolResult(ok=True, data={"list": shopping_list.name, "added": len(payload["items"])},
                      spoken_hint=f"Added {count(len(payload['items']), 'item')} to {shopping_list.name}.")


SHOPPING_ADD_TOOL = SimpleToolSpec(
    tool_id="shopping_add",
    description="Add items to the family's shared shopping list. The user confirms with one tap because the list is shared.",
    input_schema={
        "type": "object",
        "properties": {"items": {"type": "array", "items": {"type": "string"}, "description": "Up to 20 items"}},
        "required": ["items"],
    },
    risk_level=2,
    handler=_shopping_add,
    agent="doer",
    prepare=_prepare_shopping,
    approval_ttl_seconds=600,
)


async def _shopping_list(args: dict, context: ToolContext, db: AsyncSession) -> ToolResult:
    household = await _household(db, context)
    if household is None:
        return _fail("no_household", "There's no household set up.")
    lists = (await db.scalars(select(ShoppingList).where(
        ShoppingList.tenant_id == household.id, ShoppingList.deleted_at.is_(None)))).all()
    items = (await db.scalars(select(ShoppingListItem).where(
        ShoppingListItem.tenant_id == household.id, ShoppingListItem.deleted_at.is_(None),
        ShoppingListItem.done.is_(False)).order_by(ShoppingListItem.created_at))).all()
    data = [{"list": sl.name, "items": [i.title + (f" ({i.quantity})" if i.quantity else "")
                                        for i in items if i.list_id == sl.id]} for sl in lists]
    return ToolResult(ok=True, data={"lists": data}, spoken_hint="Here's the list.")


SHOPPING_LIST_TOOL = SimpleToolSpec(
    tool_id="shopping_list",
    description="Read what is still to buy on the family's shopping lists.",
    input_schema={"type": "object", "properties": {}},
    risk_level=0,
    handler=_shopping_list,
    agent="planner",
)


# --------------------------------------------------------------------------- calendar (P3, P6)


async def _event_payload(args: dict, context: ToolContext, db: AsyncSession) -> tuple[dict | None, dict | None]:
    household = await _household(db, context)
    if household is None:
        return None, {"error": "no_household"}
    title = " ".join(str(args.get("title") or "").split())[:300]
    if not title:
        return None, {"error": "missing_title"}
    try:
        starts = _parse_when(args.get("start"))
        ends = _parse_when(args.get("end"))
    except ValueError:
        return None, {"error": "invalid_date"}
    if starts is None:
        return None, {"error": "missing_start"}
    if starts.date() < uae_today():
        return None, {"error": "date_in_past"}
    if ends is not None and ends <= starts:
        return None, {"error": "end_before_start"}
    member_ids, names = [], []
    for name in (args.get("members") or [])[:8]:
        member, error = await _member(db, context, name)
        if error:
            return None, error
        if member is not None and str(member.id) not in member_ids:
            member_ids.append(str(member.id))
            names.append(member.full_name)
    shared = bool(args.get("shared")) or any(_is_other_member(n) for n in (args.get("members") or []))
    return {"household_id": str(household.id), "title": title, "starts_at": starts.isoformat(),
            "ends_at": ends.isoformat() if ends else None, "location": (str(args["location"])[:300] if args.get("location") else None),
            "member_ids": member_ids, "members": names, "visibility": "household" if shared else "private"}, None


async def _prepare_event(args: dict, context: ToolContext, db: AsyncSession) -> Proposal:
    payload, error = await _event_payload(args, context, db)
    if error:
        return Proposal(args=None, error=error)
    who = f" for {', '.join(n.split()[0] for n in payload['members'])}" if payload["members"] else ""
    return Proposal(args=payload, summary=f"Add '{payload['title']}'{who} on {payload['starts_at'][:16].replace('T', ' at ')} "
                                          "to the family calendar?")


async def _calendar_add(args: dict, context: ToolContext, db: AsyncSession) -> ToolResult:
    # Approved (L2) calls run the exact payload the owner confirmed; direct
    # (L1) calls build it from the model's args, never trusting ids in them.
    payload, error = (args, None) if context.approved else await _event_payload(args, context, db)
    if error:
        return ToolResult(ok=False, data=error, spoken_hint="I couldn't add that event.")
    household = await _household(db, context)
    if household is None or str(household.id) != payload["household_id"]:
        return _fail("no_household", "There's no household set up.")
    event = CalendarEvent(
        tenant_id=household.id, owner_user_id=context.user_id, title=payload["title"],
        starts_at=datetime.fromisoformat(payload["starts_at"]),
        ends_at=datetime.fromisoformat(payload["ends_at"]) if payload["ends_at"] else None,
        location=payload["location"], member_ids=payload["member_ids"], visibility=payload["visibility"], source="agent",
    )
    db.add(event)
    await db.commit()
    return ToolResult(ok=True, data={"event_id": str(event.id), "title": event.title, "starts_at": payload["starts_at"],
                                     "visibility": event.visibility, **_undo("events", event.id)},
                      spoken_hint=f"Added to the calendar: {event.title}.")


CALENDAR_ADD_TOOL = SimpleToolSpec(
    tool_id="calendar_add",
    description=(
        "Add an event to SPIDY's own family calendar (not Google or Outlook). Adding it for other family members "
        "needs the user's one-tap confirm."
    ),
    input_schema={
        "type": "object",
        "properties": {
            "title": {"type": "string"},
            "start": {"type": "string", "description": "ISO 8601 date-time in UAE time"},
            "end": {"type": "string"},
            "location": {"type": "string"},
            "members": {"type": "array", "items": {"type": "string"}},
            "shared": {"type": "boolean"},
        },
        "required": ["title", "start"],
    },
    risk_level=1,
    handler=_calendar_add,
    agent="doer",
    prepare=_prepare_event,
    level_for=lambda a: 2 if a.get("shared") or any(_is_other_member(n) for n in (a.get("members") or [])) else 1,
    approval_ttl_seconds=600,
)


async def _calendar_list(args: dict, context: ToolContext, db: AsyncSession) -> ToolResult:
    household = await _household(db, context)
    if household is None:
        return _fail("no_household", "There's no household set up.")
    try:
        days = max(1, min(int(args.get("days") or 7), 60))
    except (TypeError, ValueError):
        days = 7
    today = uae_today()
    access = await access_for(db, context.user_id, household.id)  # as Plan shows it to this person
    items = await hs.calendar_view(db, household, context.user_id, today, today + timedelta(days=days), access=access)
    return ToolResult(ok=True, data={"from": today.isoformat(), "to": (today + timedelta(days=days)).isoformat(), "days": days, "total": len(items), "items": [
        {k: v for k, v in i.items() if k in ("type", "title", "at", "members", "location", "amount")} for i in items[:30]
    ]}, spoken_hint=f"{count(len(items), 'item')} coming up.")


CALENDAR_LIST_TOOL = SimpleToolSpec(
    tool_id="calendar_list",
    description="What is coming up for the family: events, dated tasks, bills, birthdays and document expiry dates.",
    input_schema={"type": "object", "properties": {"days": {"type": "integer", "description": "1-60, default 7"}}},
    risk_level=0,
    handler=_calendar_list,
    agent="planner",
)


# --------------------------------------------------------------------------- finance (P5)


async def _expense_add(args: dict, context: ToolContext, db: AsyncSession) -> ToolResult:
    household = await _household(db, context)
    if household is None:
        return _fail("no_household", "There's no household set up.")
    try:
        amount = hs.parse_amount(args.get("amount"))
    except HTTPException:
        return _fail("invalid_amount", "I need an amount above zero.")
    category = str(args.get("category") or "other").lower()
    if category not in hs.EXPENSE_CATEGORIES:
        category = "other"
    merchant = (" ".join(str(args.get("merchant") or "").split())[:120]) or None
    if hs.contains_card_number(merchant):
        return _fail("card_number_refused", "I never store card numbers.")
    try:
        spent_on = date.fromisoformat(str(args["date"])[:10]) if args.get("date") else uae_today()
    except ValueError:
        return _fail("invalid_date", "I couldn't understand that date.")
    if spent_on > uae_today():
        return _fail("date_in_future", "That date is in the future.")
    expense = Expense(tenant_id=household.id, owner_user_id=context.user_id, amount=amount, category=category,
                      merchant=merchant, spent_on=spent_on, visibility="private", source="agent")
    db.add(expense)
    await db.commit()
    return ToolResult(ok=True, data={"expense_id": str(expense.id), "amount": float(amount), "currency": "AED",
                                     "category": category, "spent_on": spent_on.isoformat(), **_undo("expenses", expense.id)},
                      spoken_hint=f"Recorded AED {amount} for {category}.")


EXPENSE_ADD_TOOL = SimpleToolSpec(
    tool_id="expense_add",
    description="Record money the user already spent (AED). This only records it; SPIDY never pays or moves money.",
    input_schema={
        "type": "object",
        "properties": {
            "amount": {"type": "number"},
            "category": {"type": "string", "enum": list(hs.EXPENSE_CATEGORIES)},
            "merchant": {"type": "string"},
            "date": {"type": "string", "description": "YYYY-MM-DD, default today"},
        },
        "required": ["amount", "category"],
    },
    risk_level=1,
    handler=_expense_add,
    agent="doer",
)


async def _finance_summary(args: dict, context: ToolContext, db: AsyncSession) -> ToolResult:
    household = await _household(db, context)
    if household is None:
        return _fail("no_household", "There's no household set up.")
    today = uae_today()
    period = str(args.get("month") or f"{today.year:04d}-{today.month:02d}")[:7]
    try:
        summary = await hs.finance_summary(db, household, context.user_id, period)
    except HTTPException:
        return _fail("invalid_month", "I need a month like 2026-12.")
    # DC4: only aggregates go to the model. No merchant-level lines.
    summary["largest"] = [{"amount": x["amount"], "category": x["category"]} for x in summary["largest"]]
    return ToolResult(ok=True, data=summary, spoken_hint=f"AED {summary['total']} spent in {period}.")


FINANCE_SUMMARY_TOOL = SimpleToolSpec(
    tool_id="finance_summary",
    description="The month's spending by category, change against last month, budgets and subscriptions (aggregates only).",
    input_schema={"type": "object", "properties": {"month": {"type": "string", "description": "YYYY-MM, default this month"}}},
    risk_level=0,
    handler=_finance_summary,
    agent="planner",
)


# --------------------------------------------------------------------------- memory (P2)


async def _memory_save(args: dict, context: ToolContext, db: AsyncSession) -> ToolResult:
    household = await _household(db, context)
    if household is None:
        return _fail("no_household", "There's no household set up.")
    consent = await hs.memory_consent(db, context.user_id)
    if consent is None:
        return _fail("memory_off", "Long-term memory is off.",
                     message="Long-term memory is off. The user can turn it on in Memory and privacy.")
    content = " ".join(str(args.get("content") or "").split())[:500]
    if not content:
        return _fail("missing_content", "What should I remember?")
    refused = refused_kind(content)  # checked in code, not left to the model (ADR 0060)
    if refused:
        return ToolResult(ok=False, data={"error": "sensitive_refused", "kind": refused, "say": MESSAGES[refused]},
                          spoken_hint=MESSAGES[refused])
    member, error = await _member(db, context, args.get("about"))
    if error and error["error"] != "member_not_found":
        return ToolResult(ok=False, data=error, spoken_hint="Who is that about?")
    kind = args.get("kind") if args.get("kind") in ("preference", "fact", "routine") else "fact"
    record = MemoryRecord(tenant_id=household.id, owner_user_id=context.user_id, kind=kind, content=content,
                          subject_member_id=member.id if member else None, source="user_stated", consent_id=consent.id)
    db.add(record)
    await db.commit()
    return ToolResult(ok=True, data={"memory_id": str(record.id), "content": content, "kind": kind,
                                     **_undo("memories", record.id)}, spoken_hint="I'll remember that.")


MEMORY_SAVE_TOOL = SimpleToolSpec(
    tool_id="memory_save",
    description=(
        "Remember a fact or preference the user explicitly asked SPIDY to remember (for example 'remember that "
        "Adam's school ends at 14:30'). Works only if the user turned long-term memory on."
    ),
    input_schema={
        "type": "object",
        "properties": {
            "content": {"type": "string"},
            "kind": {"type": "string", "enum": ["preference", "fact", "routine"]},
            "about": {"type": "string", "description": "Family member it is about, if any"},
        },
        "required": ["content"],
    },
    risk_level=1,
    handler=_memory_save,
    agent="memory",
)


# --------------------------------------------------------------------------- app-only L3 tools


async def _prepare_document_delete(args: dict, context: ToolContext, db: AsyncSession) -> Proposal:
    try:
        doc = await db.get(Document, uuid.UUID(str(args.get("document_id"))))
    except ValueError:
        doc = None
    household = await _household(db, context)
    member = await db.get(FamilyMember, doc.member_id) if doc else None
    if doc is None or doc.deleted_at is not None or household is None or member is None or member.tenant_id != household.id:
        return Proposal(args=None, error={"error": "document_not_found"})
    label = DOC_LABELS.get(doc.doc_type, doc.doc_type)
    return Proposal(
        args={"document_id": str(doc.id), "member_id": str(member.id), "member": member.full_name,
              "doc_type": doc.doc_type, "expiry_date": doc.expiry_date.isoformat()},
        summary=(f"Delete the record of {member.full_name}'s {label} (expires {doc.expiry_date.isoformat()})? "
                 "This removes it from SPIDY only; the real document is not affected."),
    )


async def _document_delete(args: dict, context: ToolContext, db: AsyncSession) -> ToolResult:
    household = await _household(db, context)
    doc = await db.get(Document, uuid.UUID(args["document_id"]))
    member = await db.get(FamilyMember, doc.member_id) if doc else None
    if doc is None or doc.deleted_at is not None or household is None or member is None or member.tenant_id != household.id:
        return _fail("document_not_found", "That document record is already gone.")
    doc.deleted_at = utcnow()
    await db.commit()
    return ToolResult(ok=True, data={"document_id": args["document_id"], "deleted": True},
                      spoken_hint=f"Deleted the record of {args['member']}'s {DOC_LABELS.get(args['doc_type'], args['doc_type'])}.")


DOCUMENT_DELETE_TOOL = SimpleToolSpec(
    tool_id="document_delete",
    description="Delete one document record (app only).",
    input_schema={"type": "object", "properties": {"document_id": {"type": "string"}}, "required": ["document_id"]},
    risk_level=3,
    handler=_document_delete,
    agent="doer",
    prepare=_prepare_document_delete,
    approval_ttl_seconds=300,
    exposed_to_model=False,
)


async def _prepare_forget_all(args: dict, context: ToolContext, db: AsyncSession) -> Proposal:
    household = await _household(db, context)
    if household is None:
        return Proposal(args=None, error={"error": "no_household"})
    count = len(await hs.active_memories(db, household.id, context.user_id, limit=10_000))
    return Proposal(args={"household_id": str(household.id), "scope": "all_memories", "count": count},
                    summary=f"Forget all {count} things SPIDY remembers for you? This cannot be undone.")


async def _forget_all(args: dict, context: ToolContext, db: AsyncSession) -> ToolResult:
    household = await _household(db, context)
    if household is None or str(household.id) != args["household_id"]:
        return _fail("no_household", "There's no household set up.")
    result = await db.execute(delete(MemoryRecord).where(
        MemoryRecord.tenant_id == household.id, MemoryRecord.owner_user_id == context.user_id))
    await db.commit()
    return ToolResult(ok=True, data={"forgotten": result.rowcount or 0}, spoken_hint="Done. SPIDY has forgotten everything it remembered.")


MEMORY_FORGET_ALL_TOOL = SimpleToolSpec(
    tool_id="memory_forget_all",
    description="Delete every long-term memory (app only).",
    input_schema={"type": "object", "properties": {}},
    risk_level=3,
    handler=_forget_all,
    agent="memory",
    prepare=_prepare_forget_all,
    approval_ttl_seconds=300,
    exposed_to_model=False,
)


async def _prepare_export(args: dict, context: ToolContext, db: AsyncSession) -> Proposal:
    return Proposal(args={"user_id": str(context.user_id), "scope": "all", "format": "json"},
                    summary="Export all of your SPIDY data as a JSON file? The download link works for 15 minutes.")


async def _export(args: dict, context: ToolContext, db: AsyncSession) -> ToolResult:
    if args.get("user_id") != str(context.user_id):
        return _fail("forbidden", "That export belongs to another account.")
    return ToolResult(ok=True, data={"export_ready": True, "expires_in_minutes": int(hs.EXPORT_WINDOW.total_seconds() // 60)},
                      spoken_hint="Your export is ready to download.")


DATA_EXPORT_TOOL = SimpleToolSpec(
    tool_id="data_export",
    description="Export all of the user's data (app only).",
    input_schema={"type": "object", "properties": {}},
    # L4 (§10.5): a device-signed approval plus a passkey step-up bound to
    # this action (ADR 0016, ADR 0017).
    risk_level=4,
    handler=_export,
    agent="guardian",
    prepare=_prepare_export,
    approval_ttl_seconds=300,
    exposed_to_model=False,
)

async def _invite_scope(args: dict, context: ToolContext, db: AsyncSession) -> uuid.UUID | None:
    """The household in the args, put in scope, if this user may invite into it."""
    try:
        household_id = uuid.UUID(str(args.get("household_id")))
    except ValueError:
        return None
    access = await access_for(db, context.user_id, household_id)
    if access is None or not access.can("household.invite"):
        return None
    await set_context(db, context.user_id, household_id)
    return household_id


def _member_arg(args: dict) -> uuid.UUID | None:
    return uuid.UUID(str(args["member_id"])) if args.get("member_id") else None


async def _prepare_invite(args: dict, context: ToolContext, db: AsyncSession) -> Proposal:
    household_id = await _invite_scope(args, context, db)
    if household_id is None:
        return Proposal(args=None, error={"error": "no_household"})
    role = args.get("role")
    try:
        member = await invites.check_offer(db, household_id, role, _member_arg(args))
    except invites.InviteError as e:
        return Proposal(args=None, error={"error": e.code, "message": e.message})
    household = await db.get(FamilyGroup, household_id)
    return Proposal(args={"household_id": str(household_id), "role": role, "member_id": str(member.id) if member else None},
                    summary=invites.describe(role, member, household))


async def _invite(args: dict, context: ToolContext, db: AsyncSession) -> ToolResult:
    household_id = await _invite_scope(args, context, db)
    if household_id is None:
        return _fail("no_household", "You can no longer invite into that household.")
    try:
        invitation = await invites.create(db, household_id=household_id, role=args["role"],
                                          member_id=_member_arg(args), invited_by=context.user_id)
    except invites.InviteError as e:
        return _fail(e.code, e.message)
    data = {"invitation_id": str(invitation.id), "role": args["role"],
            "expires_at": as_aware_utc(invitation.expires_at).isoformat()}
    await db.commit()
    return ToolResult(ok=True, data=data,
                      spoken_hint="The invitation is ready. Copy its link in More, under Who can open this household: it works once, for 7 days.")


HOUSEHOLD_INVITE_TOOL = SimpleToolSpec(
    tool_id="household_invite",
    description="Invite another account into the household (app only).",
    input_schema={"type": "object", "properties": {"household_id": {"type": "string"}, "role": {"type": "string"},
                                                   "member_id": {"type": "string"}},
                  "required": ["household_id", "role"]},
    # L4 (§5.13.1, PM-13): it exposes official-document data, so the owner
    # approves it on a signed device with a passkey step-up (ADR 0024).
    risk_level=4,
    handler=_invite,
    agent="guardian",
    prepare=_prepare_invite,
    approval_ttl_seconds=300,
    exposed_to_model=False,
)

# --------------------------------------------------------------------------- L4: remove a member, delete the account


def _plural(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


async def _members_scope(args: dict, context: ToolContext, db: AsyncSession) -> uuid.UUID | None:
    """The household in the args, put in scope, if this user may manage its members."""
    try:
        household_id = uuid.UUID(str(args.get("household_id")))
    except ValueError:
        return None
    access = await access_for(db, context.user_id, household_id)
    if access is None or not access.can("members.manage"):
        return None
    await set_context(db, context.user_id, household_id)
    return household_id


async def _prepare_member_remove(args: dict, context: ToolContext, db: AsyncSession) -> Proposal:
    household_id = await _members_scope(args, context, db)
    if household_id is None:
        return Proposal(args=None, error={"error": "no_household"})
    try:
        plan = await removal.plan_member_removal(db, household_id, uuid.UUID(str(args.get("member_id"))), context.user_id)
    except ValueError:
        return Proposal(args=None, error={"error": "member_not_found"})
    except removal.RemovalError as e:
        return Proposal(args=None, error={"error": e.code, "message": e.message})
    name = plan.member.full_name
    access = (f" {_plural(plan.linked_accounts, 'account', 'accounts')} that {'is' if plan.linked_accounts == 1 else 'are'} "
              f"{name} will lose access to the household." if plan.linked_accounts else "")
    return Proposal(
        args={"household_id": str(household_id), "member_id": str(plan.member.id), "member": name,
              "documents": plan.documents},
        summary=(f"Remove {name} and {_plural(plan.documents, 'document record', 'document records')} from the household?"
                 f"{access} This cannot be undone. Export your data first if you want a copy."),
    )


async def _member_remove(args: dict, context: ToolContext, db: AsyncSession) -> ToolResult:
    household_id = await _members_scope(args, context, db)
    if household_id is None:
        return _fail("no_household", "You can no longer manage that household's members.")
    try:
        data = await removal.remove_member(db, household_id, uuid.UUID(args["member_id"]), context.user_id, utcnow())
    except removal.RemovalError as e:
        return _fail(e.code, e.message)
    await db.commit()
    return ToolResult(ok=True, data=data, spoken_hint=f"Removed {args['member']} and their document records.")


MEMBER_REMOVE_TOOL = SimpleToolSpec(
    tool_id="member_remove",
    description="Remove a family member and their documents (app only).",
    input_schema={"type": "object", "properties": {"household_id": {"type": "string"}, "member_id": {"type": "string"}},
                  "required": ["household_id", "member_id"]},
    # L4 (§5.13.1 PM-15): removes official-document data for good, so the
    # owner approves it on a signed device with a passkey step-up (ADR 0032).
    risk_level=4,
    handler=_member_remove,
    agent="guardian",
    prepare=_prepare_member_remove,
    approval_ttl_seconds=300,
    exposed_to_model=False,
)


async def _access_scope(args: dict, context: ToolContext, db: AsyncSession) -> uuid.UUID | None:
    """The household in the args, put in scope, if this user may change roles in it."""
    try:
        household_id = uuid.UUID(str(args.get("household_id")))
    except ValueError:
        return None
    access = await access_for(db, context.user_id, household_id)
    if access is None or not access.can("roles.manage"):
        return None
    await set_context(db, context.user_id, household_id)
    return household_id


def _access_args(args: dict) -> tuple[uuid.UUID, str | None]:
    return uuid.UUID(str(args.get("membership_id"))), args.get("role") or None


async def _prepare_access(args: dict, context: ToolContext, db: AsyncSession) -> Proposal:
    household_id = await _access_scope(args, context, db)
    if household_id is None:
        return Proposal(args=None, error={"error": "no_household"})
    try:
        membership_id, role = _access_args(args)
        plan = await memberships.plan_change(db, household_id, membership_id, role, context.user_id)
    except ValueError:
        return Proposal(args=None, error={"error": "membership_not_found"})
    except memberships.AccessError as e:
        return Proposal(args=None, error={"error": e.code, "message": e.message})
    return Proposal(args={"household_id": str(household_id), "membership_id": str(membership_id), "role": role,
                          "from": plan.old, "who": plan.who},
                    summary=memberships.describe(plan))


async def _access(args: dict, context: ToolContext, db: AsyncSession) -> ToolResult:
    household_id = await _access_scope(args, context, db)
    if household_id is None:
        return _fail("no_household", "You can no longer change who can open that household.")
    membership_id, role = _access_args(args)
    try:
        data = await memberships.apply_change(db, household_id, membership_id, role, context.user_id, utcnow())
    except memberships.AccessError as e:
        return _fail(e.code, e.message)
    await db.commit()
    hint = (f"{args['who'][:1].upper()}{args['who'][1:]} can no longer open the household." if role is None
            else f"{args['who'][:1].upper()}{args['who'][1:]} is now {'an' if role == 'adult' else 'a'} {role}.")
    return ToolResult(ok=True, data=data, spoken_hint=hint)


HOUSEHOLD_ACCESS_TOOL = SimpleToolSpec(
    tool_id="household_access",
    description="Change an invited account's role in the household, or end its access (app only).",
    input_schema={"type": "object", "properties": {"household_id": {"type": "string"}, "membership_id": {"type": "string"},
                                                   "role": {"type": ["string", "null"]}},
                  "required": ["household_id", "membership_id"]},
    # L4 (§5.13.1 PM-13 "change roles"): who sees official-document data, so
    # the owner approves it on a signed device with a passkey step-up (ADR 0033).
    risk_level=4,
    handler=_access,
    agent="guardian",
    prepare=_prepare_access,
    approval_ttl_seconds=300,
    exposed_to_model=False,
)


async def _prepare_account_delete(args: dict, context: ToolContext, db: AsyncSession) -> Proposal:
    plan = await removal.plan_account_deletion(db, context.user_id)
    when = removal.erase_on(utcnow())
    parts = [f"Delete your SPIDY account? You are signed out on every device at once and cannot sign in again. "
             f"Everything is erased for good on {when.day} {when:%B %Y}."]
    if plan.owned:
        parts.append(f"The {'household' if len(plan.owned) == 1 else 'households'} you own "
                     f"{'is' if len(plan.owned) == 1 else 'are'} deleted with it"
                     + (f", and {_plural(plan.others_shut_out, 'other account loses', 'other accounts lose')} access now."
                        if plan.others_shut_out else "."))
    if plan.joined:
        parts.append(f"You leave {_plural(len(plan.joined), 'household', 'households')} you were invited into.")
    parts.append("Export your data first if you want a copy.")
    return Proposal(args={"user_id": str(context.user_id), "erase_on": when.isoformat(),
                          "households_owned": len(plan.owned), "accounts_shut_out": plan.others_shut_out},
                    summary=" ".join(parts))


async def _account_delete(args: dict, context: ToolContext, db: AsyncSession) -> ToolResult:
    if args.get("user_id") != str(context.user_id):
        return _fail("forbidden", "That request belongs to another account.")
    user = await db.get(User, context.user_id)
    if user is None or user.status != "active":
        return _fail("not_active", "This account is already closed.")
    data = await removal.close_account(db, user, utcnow())
    await db.commit()
    when = date.fromisoformat(data["erase_on"])
    return ToolResult(ok=True, data=data,
                      spoken_hint=f"Your account is closed. Everything is erased on {when.day} {when:%B %Y}.")


ACCOUNT_DELETE_TOOL = SimpleToolSpec(
    tool_id="account_delete",
    description="Delete the user's account (app only).",
    input_schema={"type": "object", "properties": {}},
    # L4 (§5.13.1 PM-19, §10.9): approved on a signed device with a passkey
    # step-up; closed at once, erased 30 days later (ADR 0032).
    risk_level=4,
    handler=_account_delete,
    agent="guardian",
    prepare=_prepare_account_delete,
    approval_ttl_seconds=300,
    exposed_to_model=False,
)

AGENT_TOOLS = (
    TASK_CREATE_TOOL, TASK_LIST_TOOL, TASK_COMPLETE_TOOL, SHOPPING_ADD_TOOL, SHOPPING_LIST_TOOL,
    CALENDAR_ADD_TOOL, CALENDAR_LIST_TOOL, EXPENSE_ADD_TOOL, FINANCE_SUMMARY_TOOL, MEMORY_SAVE_TOOL,
)
APP_ONLY_TOOLS = (DOCUMENT_DELETE_TOOL, MEMORY_FORGET_ALL_TOOL, DATA_EXPORT_TOOL, HOUSEHOLD_INVITE_TOOL,
                  MEMBER_REMOVE_TOOL, ACCOUNT_DELETE_TOOL, HOUSEHOLD_ACCESS_TOOL)
