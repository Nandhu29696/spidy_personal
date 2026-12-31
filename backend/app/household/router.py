"""Household API (Phase 2): `/api/v1/households/{household_id}/...` for the
household's records and `/api/v1/me/...` for the signed-in person (ADR 0006).

Reads need a bearer token. Writes also need the device-signed headers
(§10.6). In the app, a write that touches other family members (L2) is sent
only after the user's one-tap confirm; L3 actions (deleting a document,
forgetting all memories, exporting data) never run here: they create a
PendingAction that the owner approves through POST /actions/{id}/authorize.
Synthetic data only until the Phase 1 gate (ADR 0007).
"""

import uuid
from datetime import date, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent.router import get_tool_registry
from app.agent.service import create_proposal
from app.auth.deps import get_current_user
from app.compliance.service import UAE_TZ, Trace, uae_today
from app.core.outbox import emit
from app.core.problems import ProblemException
from app.core.time import as_aware_utc, utcnow
from app.core.words import count
from app.db.membership import Access, first_household_id
from app.db.models.membership import Membership, Permission, Role, RolePermission
from app.providers.gateway import allowance
from app.db.tenancy import set_context, set_user_context
from app.household.access import access_of, need
from app.household.visibility import document_members, owns, visible_events, visible_lists, visible_tasks
from app.db.models.compliance import FamilyGroup, FamilyMember, Document
from app.db.models.device import Device
from app.db.models.household import (
    CONSENT_PURPOSES,
    RECURRENCES,
    TASK_KINDS,
    Budget,
    CalendarEvent,
    Consent,
    Expense,
    MemoryRecord,
    ShoppingList,
    ShoppingListItem,
    Task,
)
from app.db.models.pending_action import PendingAction
from app.db.models.reminder import Reminder
from app.db.models.user import User
from app.db.session import get_db
from app.household import service as hs
from app.household.memory_filter import MESSAGES, refused_kind
from app.household.ai_consent import PURPOSE as AI_PURPOSE
from app.household.ai_consent import ai_allowed
from app.household.alarms import follow_alarm, sync_alarms
from app.household.sensitive import document_number, member_phone, set_document_number, set_member_phone
from app.schemas.agent import PendingActionOut
from app.security.signing import verify_device_signature
from app.tools import ToolContext, ToolRegistry

router = APIRouter(tags=["household"])
H = "/households/{household_id}"


# --------------------------------------------------------------------------- dependencies


# Routes that act on the whole household (the aliases: overview, plans,
# briefings, document reading, the agent) stay with the owner (ADR 0023).
owned_household = need("household.all_records")


@router.get("/households")
async def my_households(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)) -> list[dict]:
    """The households this account can open (§14.10; ADR 0028): one entry per
    active membership, with the role. `primary` marks the account's own
    household, the one the routes with no household in the path act on
    (ADR 0022); the app opens it first. `permissions` are the role's, so the
    app shows only what the role allows (ADR 0033). Each name is read with
    that household in scope (RLS), then the user's own scope returns."""
    rows = (await db.execute(
        select(Membership.tenant_id, Membership.member_id, Role.code, Role.id).join(Role, Role.id == Membership.role_id)
        .where(Membership.user_id == user.id, Membership.status == "active"))).all()
    grants: dict[uuid.UUID, list[str]] = {}
    for role_uuid, code in (await db.execute(
            select(RolePermission.role_id, Permission.code).join(Permission, Permission.id == RolePermission.permission_id)
            .where(RolePermission.role_id.in_({r.id for r in rows})))).all():
        grants.setdefault(role_uuid, []).append(code)
    primary = await first_household_id(db, user.id)
    out = []
    try:
        for tenant_id, member_id, role, role_uuid in rows:
            await set_context(db, user.id, tenant_id)
            household = await db.get(FamilyGroup, tenant_id)
            if household is None:
                continue
            out.append({"id": str(household.id), "name": household.name, "emirate": household.emirate,
                        "synthetic": household.synthetic, "role": role,
                        "member_id": str(member_id) if member_id else None, "primary": household.id == primary,
                        "permissions": sorted(grants.get(role_uuid, []))})
    finally:
        await set_user_context(db, user.id)
    out.sort(key=lambda h: (not h["primary"], h["name"].lower()))
    return out


def _only_mine(access: Access, item) -> None:
    if not owns(access, item):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "You can change only your own records in this household")


def _same_owner(device: Device, user: User) -> None:
    if device.user_id != user.id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Device does not belong to the authenticated account")


async def _propose(tool_id: str, args: dict, user: User, device: Device, db: AsyncSession, tools: ToolRegistry,
                   conflicts: frozenset[str] = frozenset()) -> PendingActionOut:
    """Creates the PendingAction for an app-only L3 or L4 action. Nothing runs yet.
    A refusal whose code is in `conflicts` is a 409 with its message; others are 404."""
    spec = tools.get(tool_id)
    trace = Trace(db, user.id)
    trace.add("listener", "heard", f"App asked for {tool_id.replace('_', ' ')}", {"via": "app"})
    pending, _, error = await create_proposal(spec, tool_id, args, ToolContext(user_id=user.id, device_id=device.id), db, trace)
    await db.commit()
    if error is not None and error.get("error") in conflicts:
        raise ProblemException(409, error.get("message") or error["error"], code=error["error"])
    if error is not None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, error.get("error", "not_found"))
    await db.refresh(pending)
    return PendingActionOut.model_validate(pending)


def _when(value: datetime | None) -> str | None:
    return as_aware_utc(value).astimezone(UAE_TZ).isoformat() if value else None


async def _get_owned(db: AsyncSession, model, item_id: uuid.UUID, household: FamilyGroup):
    item = await db.get(model, item_id)
    if item is None or item.tenant_id != household.id or getattr(item, "deleted_at", None) is not None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found")
    return item


async def _get_visible(db: AsyncSession, model, item_id: uuid.UUID, household: FamilyGroup, visible):
    """As `_get_owned`, but a record the caller's role may not see is 404 (ADR 0023)."""
    item = await db.scalar(select(model).where(model.id == item_id, model.tenant_id == household.id,
                                               model.deleted_at.is_(None), visible))
    if item is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found")
    return item


# --------------------------------------------------------------------------- members (P6)


async def _member_out(db: AsyncSession, m: FamilyMember) -> dict:
    return {"id": str(m.id), "full_name": m.full_name, "relationship": m.relationship, "role": m.role,
            "nationality": m.nationality, "sponsor_id": str(m.sponsor_id) if m.sponsor_id else None,
            "birth_date": m.birth_date.isoformat() if m.birth_date else None, "phone": await member_phone(db, m),
            "is_emergency_contact": m.is_emergency_contact}


class MemberIn(BaseModel):
    full_name: str = Field(min_length=1, max_length=200)
    relationship: str = Field(pattern="^(self|spouse|child|parent|domestic_worker|other)$")
    sponsor_id: uuid.UUID | None = None
    nationality: str | None = Field(default=None, max_length=100)
    birth_date: date | None = None
    phone: str | None = Field(default=None, max_length=32, pattern=r"^\+?[0-9 ()-]{6,32}$")
    is_emergency_contact: bool = False


class MemberPatch(BaseModel):
    full_name: str | None = Field(default=None, min_length=1, max_length=200)
    relationship: str | None = Field(default=None, pattern="^(self|spouse|child|parent|domestic_worker|other)$")
    sponsor_id: uuid.UUID | None = None
    nationality: str | None = Field(default=None, max_length=100)
    birth_date: date | None = None
    phone: str | None = Field(default=None, max_length=32, pattern=r"^\+?[0-9 ()-]{6,32}$")
    is_emergency_contact: bool | None = None


@router.get(H + "/usage")
async def household_usage(
    household: FamilyGroup = Depends(owned_household),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """This month's AI use against the allowance (§14.10 Billing; §21.3; ADR 0030):
    AI actions (agent turns and document reads), tokens, model cost in USD
    and the limits. Owner only, like the rest of the plan and billing."""
    return (await allowance(db, user.id, household.id)).as_dict()


@router.get(H + "/members")
async def list_members(household: FamilyGroup = Depends(need("members.read")), db: AsyncSession = Depends(get_db)) -> list[dict]:
    return [await _member_out(db, m) for m in await hs.members(db, household.id)]


@router.post(H + "/members", status_code=201)
async def add_member(
    payload: MemberIn, household: FamilyGroup = Depends(need("members.manage")), user: User = Depends(get_current_user),
    device: Device = Depends(verify_device_signature), db: AsyncSession = Depends(get_db),
) -> dict:
    """L2: adds someone to the family (confirmed in the app before sending)."""
    _same_owner(device, user)
    await hs.member_in(db, household.id, payload.sponsor_id)
    if payload.relationship == "self" and any(m.relationship == "self" for m in await hs.members(db, household.id)):
        raise HTTPException(status.HTTP_409_CONFLICT, "The household already has a 'self' member")
    member = FamilyMember(tenant_id=household.id, full_name=" ".join(payload.full_name.split()),
                      relationship=payload.relationship, sponsor_id=payload.sponsor_id, nationality=payload.nationality,
                      birth_date=payload.birth_date, is_emergency_contact=payload.is_emergency_contact)
    db.add(member)
    await db.flush()
    await set_member_phone(db, member, payload.phone)  # DC2: stored encrypted (ADR 0010)
    hs.log(db, user.id, "doer", "saved", f"Added {member.full_name} to the family (confirmed in the app)",
           {"member_id": str(member.id), "relationship": member.relationship, "level": 2})
    await db.commit()
    return await _member_out(db, member)


@router.delete(H + "/members/{member_id}", status_code=202, response_model=PendingActionOut)
async def remove_member(
    member_id: uuid.UUID, household: FamilyGroup = Depends(need("members.manage")), user: User = Depends(get_current_user),
    device: Device = Depends(verify_device_signature), db: AsyncSession = Depends(get_db),
    tools: ToolRegistry = Depends(get_tool_registry),
) -> PendingActionOut:
    """L4 (PM-15; ADR 0032): never removes here. Returns the PendingAction the
    owner approves on a signed device with a passkey step-up."""
    _same_owner(device, user)
    return await _propose("member_remove", {"household_id": str(household.id), "member_id": str(member_id)},
                          user, device, db, tools, conflicts=frozenset({"cannot_remove_yourself", "cannot_remove_owner"}))


@router.patch(H + "/members/{member_id}")
async def edit_member(
    member_id: uuid.UUID, payload: MemberPatch, household: FamilyGroup = Depends(need("members.manage")),
    user: User = Depends(get_current_user), device: Device = Depends(verify_device_signature),
    db: AsyncSession = Depends(get_db),
) -> dict:
    _same_owner(device, user)
    member = await hs.member_in(db, household.id, member_id)
    changes = payload.model_dump(exclude_unset=True)
    if "sponsor_id" in changes:
        if changes["sponsor_id"] == member.id:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "A person cannot sponsor themselves")
        await hs.member_in(db, household.id, changes["sponsor_id"])
    if "phone" in changes:
        await set_member_phone(db, member, changes.pop("phone"))
    for key, value in changes.items():
        setattr(member, key, " ".join(value.split()) if key == "full_name" else value)
    hs.log(db, user.id, "doer", "saved", f"Updated {member.full_name}'s details (confirmed in the app)",
           {"member_id": str(member.id), "fields": sorted(changes), "level": 2})
    await db.commit()
    return await _member_out(db, member)


# --------------------------------------------------------------------------- document vault (P4)


class DocumentPatch(BaseModel):
    number: str | None = Field(default=None, max_length=64)
    issue_date: date | None = None
    expiry_date: date | None = None


@router.get(H + "/documents")
async def list_documents(
    member_id: uuid.UUID | None = None,
    doc_type: str | None = None,
    status_filter: str | None = Query(default=None, alias="status", pattern="^(expired|urgent|due|ok)$"),
    q: str | None = Query(default=None, max_length=100),
    household: FamilyGroup = Depends(need("documents.read_all", "documents.read_own")),
    db: AsyncSession = Depends(get_db),
) -> list[dict]:
    """The vault: every document record, filtered and searched. Numbers are
    masked to the last 4 characters here."""
    today = uae_today()
    people = {m.id: m for m in await hs.members(db, household.id)}
    whose = document_members(access_of(db))  # everyone's, one member's, or none (ADR 0023)
    if whose is False:
        return []
    query = select(Document).where(
        Document.member_id.in_(list(people) or [uuid.uuid4()]), Document.deleted_at.is_(None))
    if whose is not True:
        query = query.where(Document.member_id == whose)
    if member_id is not None:
        query = query.where(Document.member_id == member_id)
    if doc_type is not None:
        query = query.where(Document.doc_type == doc_type)
    docs = [hs.document_out(d, people[d.member_id], today)
            for d in (await db.scalars(query.order_by(Document.expiry_date))).all()]
    if status_filter:
        docs = [d for d in docs if d["status"] == status_filter]
    if q:
        words = q.lower().split()
        docs = [d for d in docs if all(w in f"{d['member']} {d['label']} {d['doc_type']}".lower() for w in words)]
    return docs


async def _owned_document(db: AsyncSession, household: FamilyGroup, document_id: uuid.UUID) -> tuple[Document, FamilyMember]:
    doc = await db.get(Document, document_id)
    member = await db.get(FamilyMember, doc.member_id) if doc else None
    if doc is None or doc.deleted_at is not None or member is None or member.tenant_id != household.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Document not found")
    return doc, member


@router.get(H + "/documents/{document_id}")
async def get_document(
    document_id: uuid.UUID, household: FamilyGroup = Depends(need("documents.read_all", "documents.read_own")), db: AsyncSession = Depends(get_db),
) -> dict:
    doc, member = await _owned_document(db, household, document_id)
    whose = document_members(access_of(db))
    if whose is False or (whose is not True and doc.member_id != whose):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Document not found")
    return {**hs.document_out(doc, member, uae_today()), "number": await document_number(db, doc, household.id)}


@router.patch(H + "/documents/{document_id}")
async def edit_document(
    document_id: uuid.UUID, payload: DocumentPatch, household: FamilyGroup = Depends(need("documents.manage")),
    user: User = Depends(get_current_user), device: Device = Depends(verify_device_signature),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """L2: corrects a record's fields (confirmed in the app before sending)."""
    _same_owner(device, user)
    doc, member = await _owned_document(db, household, document_id)
    changes = payload.model_dump(exclude_unset=True)
    if changes.get("expiry_date") is None and "expiry_date" in changes:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "expiry_date cannot be empty")
    issue = changes.get("issue_date", doc.issue_date)
    expiry = changes.get("expiry_date", doc.expiry_date)
    if issue is not None and expiry <= issue:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "expiry_date must be after issue_date")
    if "number" in changes:
        await set_document_number(db, doc, household.id, changes.pop("number"))
    for key, value in changes.items():
        setattr(doc, key, value)
    doc.updated_at = utcnow()
    emit(db, tenant_id=household.id, user_id=user.id, aggregate="document", aggregate_id=doc.id,
         type="document.saved", payload={"doc_type": doc.doc_type, "fields": sorted(changes)})  # outbox (ADR 0012)
    hs.log(db, user.id, "reader", "saved",
           f"Corrected {member.full_name}'s {doc.doc_type.replace('_', ' ')} (confirmed in the app)",
           {"document_id": str(doc.id), "fields": sorted(changes), "level": 2})
    await db.commit()
    return {**hs.document_out(doc, member, uae_today()), "number": await document_number(db, doc, household.id)}


@router.delete(H + "/documents/{document_id}", status_code=202, response_model=PendingActionOut)
async def delete_document(
    document_id: uuid.UUID, household: FamilyGroup = Depends(need("documents.manage")), user: User = Depends(get_current_user),
    device: Device = Depends(verify_device_signature), db: AsyncSession = Depends(get_db),
    tools: ToolRegistry = Depends(get_tool_registry),
) -> PendingActionOut:
    """L3: never deletes here. Returns the PendingAction the owner approves."""
    _same_owner(device, user)
    await _owned_document(db, household, document_id)
    return await _propose("document_delete", {"document_id": str(document_id)}, user, device, db, tools)


# --------------------------------------------------------------------------- tasks (P3, P6)


def _task_out(t: Task, people: dict) -> dict:
    who = people.get(t.assignee_member_id)
    return {"id": str(t.id), "kind": t.kind, "title": t.title, "notes": t.notes, "due_at": _when(t.due_at),
            "recurrence": t.recurrence, "amount": hs.money(t.amount), "status": t.status, "priority": t.priority,
            "visibility": t.visibility, "member_id": str(t.assignee_member_id) if t.assignee_member_id else None,
            "member": who.full_name if who else None, "source": t.source, "created_at": _when(t.created_at)}


class TaskIn(BaseModel):
    title: str = Field(min_length=1, max_length=300)
    kind: str = Field(default="task", pattern="^(" + "|".join(TASK_KINDS) + ")$")
    notes: str | None = Field(default=None, max_length=2000)
    due_at: datetime | None = None
    recurrence: str = Field(default="none", pattern="^(" + "|".join(RECURRENCES) + ")$")
    amount: float | None = None
    member_id: uuid.UUID | None = None
    visibility: str = Field(default="private", pattern="^(private|household)$")
    priority: int = Field(default=0, ge=0, le=2)


class TaskPatch(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=300)
    notes: str | None = Field(default=None, max_length=2000)
    due_at: datetime | None = None
    status: str | None = Field(default=None, pattern="^(open|done|cancelled)$")
    member_id: uuid.UUID | None = None
    visibility: str | None = Field(default=None, pattern="^(private|household)$")
    amount: float | None = None
    priority: int | None = Field(default=None, ge=0, le=2)


@router.get(H + "/tasks")
async def list_tasks(
    kind: str | None = None, status_filter: str = Query(default="open", alias="status"),
    member_id: uuid.UUID | None = None, household: FamilyGroup = Depends(need("tasks.read", "tasks.assigned")),
    db: AsyncSession = Depends(get_db),
) -> list[dict]:
    query = select(Task).where(Task.tenant_id == household.id, Task.deleted_at.is_(None), visible_tasks(access_of(db)))
    if status_filter != "all":
        query = query.where(Task.status == status_filter)
    if kind:
        query = query.where(Task.kind.in_(kind.split(",")))
    if member_id:
        query = query.where(Task.assignee_member_id == member_id)
    people = {m.id: m for m in await hs.members(db, household.id)}
    rows = (await db.scalars(query.order_by(Task.due_at.is_(None), Task.due_at, Task.created_at.desc()))).all()
    return [_task_out(t, people) for t in rows]


def _aware(value: datetime | None) -> datetime | None:
    return value if value is None or value.tzinfo else value.replace(tzinfo=UAE_TZ)


@router.post(H + "/tasks", status_code=201)
async def add_task(
    payload: TaskIn, household: FamilyGroup = Depends(need("tasks.write")), user: User = Depends(get_current_user),
    device: Device = Depends(verify_device_signature), db: AsyncSession = Depends(get_db),
) -> dict:
    _same_owner(device, user)
    hs.reject_card_numbers(payload.title, payload.notes)
    member = await hs.member_in(db, household.id, payload.member_id)
    task = Task(tenant_id=household.id, created_by=user.id, kind=payload.kind, title=" ".join(payload.title.split()),
                notes=payload.notes, due_at=_aware(payload.due_at), recurrence=payload.recurrence,
                amount=hs.parse_amount(payload.amount) if payload.amount is not None else None,
                assignee_member_id=member.id if member else None, priority=payload.priority,
                visibility="household" if member is not None and member.relationship != "self" else payload.visibility)
    db.add(task)
    await db.flush()
    level = 2 if task.visibility == "household" else 1
    hs.log(db, user.id, "doer", "saved", f"Added the {task.kind} '{task.title}' in the app",
           {"task_id": str(task.id), "level": level, "undo_collection": "tasks", "undo_id": str(task.id)})
    await db.commit()
    return _task_out(task, {member.id: member} if member else {})


@router.patch(H + "/tasks/{task_id}")
async def edit_task(
    task_id: uuid.UUID, payload: TaskPatch, household: FamilyGroup = Depends(need("tasks.write", "tasks.assigned")),
    user: User = Depends(get_current_user), device: Device = Depends(verify_device_signature),
    db: AsyncSession = Depends(get_db),
) -> dict:
    _same_owner(device, user)
    task = await _get_visible(db, Task, task_id, household, visible_tasks(access_of(db)))
    changes = payload.model_dump(exclude_unset=True)
    access = access_of(db)
    ticks_own_chore = (access.can("tasks.assigned") and set(changes) <= {"status"}
                       and access.member_id is not None and task.assignee_member_id == access.member_id)
    if not ticks_own_chore:
        if not access.can("tasks.write"):
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Your role in this household lets you tick your chores only")
        _only_mine(access, task)
    hs.reject_card_numbers(changes.get("title"), changes.get("notes"))
    if "member_id" in changes:
        await hs.member_in(db, household.id, changes["member_id"])
        task.assignee_member_id = changes.pop("member_id")
    if "amount" in changes:
        value = changes.pop("amount")
        task.amount = hs.parse_amount(value) if value is not None else None
    if "due_at" in changes:
        task.due_at = _aware(changes.pop("due_at"))
    if "status" in changes:
        task.done_at = utcnow() if changes["status"] == "done" else None
    for key, value in changes.items():
        setattr(task, key, value)
    task.updated_at = utcnow()
    await sync_alarms(db, task)
    hs.log(db, user.id, "doer", "saved", f"Updated '{task.title}' in the app", {"task_id": str(task.id)})
    await db.commit()
    people = {m.id: m for m in await hs.members(db, household.id)}
    return _task_out(task, people)


@router.delete(H + "/tasks/{task_id}")
async def delete_task(
    task_id: uuid.UUID, household: FamilyGroup = Depends(need("tasks.write")), user: User = Depends(get_current_user),
    device: Device = Depends(verify_device_signature), db: AsyncSession = Depends(get_db),
) -> dict:
    _same_owner(device, user)
    task = await _get_visible(db, Task, task_id, household, visible_tasks(access_of(db)))
    _only_mine(access_of(db), task)
    task.deleted_at = utcnow()
    await sync_alarms(db, task)
    hs.log(db, user.id, "doer", "deleted", f"Removed '{task.title}' in the app (undo for 24 hours)",
           {"task_id": str(task.id), "undo_collection": "tasks", "undo_id": str(task.id)})
    await db.commit()
    return {"deleted": True, "undo": {"collection": "tasks", "id": str(task.id), "action": "deleted"}}


# --------------------------------------------------------------------------- shopping (P3, P6)


class ShoppingListIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    visibility: str = Field(default="household", pattern="^(private|household)$")


class ItemIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    quantity: str | None = Field(default=None, max_length=40)


class ItemsIn(BaseModel):
    items: list[ItemIn] = Field(min_length=1, max_length=30)


class ItemPatch(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    quantity: str | None = Field(default=None, max_length=40)
    done: bool | None = None


def _item_out(i: ShoppingListItem) -> dict:
    return {"id": str(i.id), "title": i.title, "quantity": i.quantity, "done": i.done}


@router.get(H + "/shopping-lists")
async def list_shopping(household: FamilyGroup = Depends(need("shopping.read")), db: AsyncSession = Depends(get_db)) -> list[dict]:
    lists = (await db.scalars(select(ShoppingList).where(
        ShoppingList.tenant_id == household.id, ShoppingList.deleted_at.is_(None), visible_lists(access_of(db)))
        .order_by(ShoppingList.created_at))).all()
    items = (await db.scalars(select(ShoppingListItem).where(
        ShoppingListItem.tenant_id == household.id, ShoppingListItem.deleted_at.is_(None))
        .order_by(ShoppingListItem.done, ShoppingListItem.created_at))).all()
    return [{"id": str(sl.id), "name": sl.name, "visibility": sl.visibility,
             "items": [_item_out(i) for i in items if i.list_id == sl.id]} for sl in lists]


@router.post(H + "/shopping-lists", status_code=201)
async def add_shopping_list(
    payload: ShoppingListIn, household: FamilyGroup = Depends(need("shopping.write")), user: User = Depends(get_current_user),
    device: Device = Depends(verify_device_signature), db: AsyncSession = Depends(get_db),
) -> dict:
    _same_owner(device, user)
    sl = ShoppingList(tenant_id=household.id, owner_user_id=user.id, name=" ".join(payload.name.split()),
                      visibility=payload.visibility)
    db.add(sl)
    await db.flush()
    hs.log(db, user.id, "doer", "saved", f"Created the list '{sl.name}' in the app", {"list_id": str(sl.id)})
    await db.commit()
    return {"id": str(sl.id), "name": sl.name, "visibility": sl.visibility, "items": []}


@router.post(H + "/shopping-lists/{list_id}/items", status_code=201)
async def add_items(
    list_id: uuid.UUID, payload: ItemsIn, household: FamilyGroup = Depends(need("shopping.write")),
    user: User = Depends(get_current_user), device: Device = Depends(verify_device_signature),
    db: AsyncSession = Depends(get_db),
) -> list[dict]:
    _same_owner(device, user)
    sl = await _get_visible(db, ShoppingList, list_id, household, visible_lists(access_of(db)))
    rows = [ShoppingListItem(tenant_id=household.id, list_id=sl.id, title=" ".join(i.title.split()),
                             quantity=i.quantity, added_by=user.id) for i in payload.items]
    db.add_all(rows)
    await db.flush()
    hs.log(db, user.id, "doer", "saved", f"Added {count(len(rows), 'item')} to '{sl.name}' in the app",
           {"list_id": str(sl.id), "level": 2 if sl.visibility == "household" or len(rows) > 5 else 1})
    await db.commit()
    return [_item_out(i) for i in rows]


@router.patch(H + "/shopping-items/{item_id}")
async def edit_item(
    item_id: uuid.UUID, payload: ItemPatch, household: FamilyGroup = Depends(need("shopping.write", "shopping.tick")),
    user: User = Depends(get_current_user), device: Device = Depends(verify_device_signature),
    db: AsyncSession = Depends(get_db),
) -> dict:
    _same_owner(device, user)
    item = await _get_owned(db, ShoppingListItem, item_id, household)
    await _get_visible(db, ShoppingList, item.list_id, household, visible_lists(access_of(db)))
    changes = payload.model_dump(exclude_unset=True)
    if not access_of(db).can("shopping.write") and not set(changes) <= {"done"}:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Your role in this household lets you tick items only")
    for key, value in changes.items():
        setattr(item, key, value)
    await db.commit()
    return _item_out(item)


@router.delete(H + "/shopping-items/{item_id}")
async def delete_item(
    item_id: uuid.UUID, household: FamilyGroup = Depends(need("shopping.write")), user: User = Depends(get_current_user),
    device: Device = Depends(verify_device_signature), db: AsyncSession = Depends(get_db),
) -> dict:
    _same_owner(device, user)
    item = await _get_owned(db, ShoppingListItem, item_id, household)
    sl = await _get_visible(db, ShoppingList, item.list_id, household, visible_lists(access_of(db)))
    if not owns(access_of(db), sl):
        _only_mine(access_of(db), item)
    item.deleted_at = utcnow()
    await db.commit()
    return {"deleted": True, "undo": {"collection": "shopping_items", "id": str(item.id), "action": "deleted"}}


# --------------------------------------------------------------------------- calendar (P3, P6)


class EventIn(BaseModel):
    title: str = Field(min_length=1, max_length=300)
    starts_at: datetime
    ends_at: datetime | None = None
    location: str | None = Field(default=None, max_length=300)
    member_ids: list[uuid.UUID] = Field(default_factory=list, max_length=8)
    visibility: str = Field(default="private", pattern="^(private|household)$")


@router.get(H + "/calendar")
async def calendar(
    start: date | None = Query(default=None, alias="from"), end: date | None = Query(default=None, alias="to"),
    household: FamilyGroup = Depends(need("calendar.read")), user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    start = start or uae_today()
    end = end or start + timedelta(days=30)
    if end < start or (end - start).days > 366:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Choose a range of up to one year")
    return {"from": start.isoformat(), "to": end.isoformat(),
            "items": await hs.calendar_view(db, household, user.id, start, end, access=access_of(db))}


@router.post(H + "/calendar/events", status_code=201)
async def add_event(
    payload: EventIn, household: FamilyGroup = Depends(need("calendar.write")), user: User = Depends(get_current_user),
    device: Device = Depends(verify_device_signature), db: AsyncSession = Depends(get_db),
) -> dict:
    _same_owner(device, user)
    starts, ends = _aware(payload.starts_at), _aware(payload.ends_at)
    if ends is not None and ends <= starts:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "ends_at must be after starts_at")
    for mid in payload.member_ids:
        await hs.member_in(db, household.id, mid)
    event = CalendarEvent(tenant_id=household.id, owner_user_id=user.id, title=" ".join(payload.title.split()),
                          starts_at=starts, ends_at=ends, location=payload.location,
                          member_ids=[str(m) for m in payload.member_ids],
                          visibility="household" if payload.member_ids else payload.visibility)
    db.add(event)
    await db.flush()
    hs.log(db, user.id, "doer", "saved", f"Added '{event.title}' to the calendar in the app",
           {"event_id": str(event.id), "level": 2 if event.visibility == "household" else 1,
            "undo_collection": "events", "undo_id": str(event.id)})
    await db.commit()
    return {"id": str(event.id), "title": event.title, "starts_at": _when(event.starts_at), "visibility": event.visibility}


@router.delete(H + "/calendar/events/{event_id}")
async def delete_event(
    event_id: uuid.UUID, household: FamilyGroup = Depends(need("calendar.write")), user: User = Depends(get_current_user),
    device: Device = Depends(verify_device_signature), db: AsyncSession = Depends(get_db),
) -> dict:
    _same_owner(device, user)
    event = await _get_visible(db, CalendarEvent, event_id, household, visible_events(access_of(db)))
    _only_mine(access_of(db), event)
    event.deleted_at = utcnow()
    hs.log(db, user.id, "doer", "deleted", f"Removed '{event.title}' from the calendar in the app (undo for 24 hours)",
           {"event_id": str(event.id)})
    await db.commit()
    return {"deleted": True, "undo": {"collection": "events", "id": str(event.id), "action": "deleted"}}


# --------------------------------------------------------------------------- finance (P5)


class ExpenseIn(BaseModel):
    amount: float
    category: str = Field(pattern="^(" + "|".join(hs.EXPENSE_CATEGORIES) + ")$")
    merchant: str | None = Field(default=None, max_length=120)
    spent_on: date | None = None
    payment_method_label: str | None = Field(default=None, max_length=60)
    recurring: bool = False
    visibility: str = Field(default="household", pattern="^(private|household)$")


class BudgetIn(BaseModel):
    period: str = Field(pattern=r"^\d{4}-\d{2}$")
    category: str = Field(pattern="^(" + "|".join(hs.EXPENSE_CATEGORIES) + ")$")
    limit_amount: float


def _expense_out(e: Expense) -> dict:
    return {"id": str(e.id), "amount": hs.money(e.amount), "currency": e.currency, "category": e.category,
            "merchant": e.merchant, "spent_on": e.spent_on.isoformat(), "payment_method_label": e.payment_method_label,
            "recurring": e.recurring, "visibility": e.visibility, "source": e.source}


def _this_month() -> str:
    today = uae_today()
    return f"{today.year:04d}-{today.month:02d}"


@router.get(H + "/expenses")
async def list_expenses(
    month: str | None = Query(default=None, pattern=r"^\d{4}-\d{2}$"), household: FamilyGroup = Depends(need("finance.read")),
    user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db),
) -> list[dict]:
    start, end = hs.month_bounds(month or _this_month())
    rows = (await db.scalars(select(Expense).where(
        Expense.tenant_id == household.id, Expense.deleted_at.is_(None),
        or_(Expense.visibility == "household", Expense.owner_user_id == user.id),
        Expense.spent_on >= start, Expense.spent_on < end).order_by(Expense.spent_on.desc(), Expense.created_at.desc()))).all()
    return [_expense_out(e) for e in rows]


@router.post(H + "/expenses", status_code=201)
async def add_expense(
    payload: ExpenseIn, household: FamilyGroup = Depends(need("finance.write")), user: User = Depends(get_current_user),
    device: Device = Depends(verify_device_signature), db: AsyncSession = Depends(get_db),
) -> dict:
    _same_owner(device, user)
    hs.reject_card_numbers(payload.merchant, payload.payment_method_label)
    spent_on = payload.spent_on or uae_today()
    if spent_on > uae_today():
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "spent_on cannot be in the future")
    expense = Expense(tenant_id=household.id, owner_user_id=user.id, amount=hs.parse_amount(payload.amount),
                      category=payload.category, merchant=payload.merchant, spent_on=spent_on,
                      payment_method_label=payload.payment_method_label, recurring=payload.recurring,
                      visibility=payload.visibility)
    db.add(expense)
    await db.flush()
    hs.log(db, user.id, "doer", "saved", f"Recorded AED {expense.amount} for {expense.category} in the app",
           {"expense_id": str(expense.id), "undo_collection": "expenses", "undo_id": str(expense.id)})
    await db.commit()
    return _expense_out(expense)


@router.delete(H + "/expenses/{expense_id}")
async def delete_expense(
    expense_id: uuid.UUID, household: FamilyGroup = Depends(need("finance.write")), user: User = Depends(get_current_user),
    device: Device = Depends(verify_device_signature), db: AsyncSession = Depends(get_db),
) -> dict:
    _same_owner(device, user)
    expense = await _get_owned(db, Expense, expense_id, household)
    if expense.visibility != "household" and not owns(access_of(db), expense):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found")
    _only_mine(access_of(db), expense)
    expense.deleted_at = utcnow()
    await db.commit()
    return {"deleted": True, "undo": {"collection": "expenses", "id": str(expense.id), "action": "deleted"}}


@router.get(H + "/finance/summary")
async def finance_summary(
    month: str | None = Query(default=None, pattern=r"^\d{4}-\d{2}$"), household: FamilyGroup = Depends(need("finance.read")),
    user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db),
) -> dict:
    return await hs.finance_summary(db, household, user.id, month or _this_month())


@router.put(H + "/budgets")
async def set_budget(
    payload: BudgetIn, household: FamilyGroup = Depends(need("finance.write")), user: User = Depends(get_current_user),
    device: Device = Depends(verify_device_signature), db: AsyncSession = Depends(get_db),
) -> dict:
    _same_owner(device, user)
    hs.month_bounds(payload.period)
    limit = hs.parse_amount(payload.limit_amount)
    budget = await db.scalar(select(Budget).where(
        Budget.tenant_id == household.id, Budget.owner_user_id == user.id, Budget.period == payload.period,
        Budget.category == payload.category))
    if budget is None:
        budget = Budget(tenant_id=household.id, owner_user_id=user.id, period=payload.period,
                        category=payload.category, limit_amount=limit)
        db.add(budget)
    else:
        budget.limit_amount = limit
    hs.log(db, user.id, "doer", "saved", f"Set the {payload.category} budget for {payload.period} to AED {limit}", {})
    await db.commit()
    return {"id": str(budget.id), "period": budget.period, "category": budget.category, "limit": hs.money(budget.limit_amount)}


# --------------------------------------------------------------------------- memory (P2)


class MemoryIn(BaseModel):
    content: str = Field(min_length=1, max_length=500)
    kind: str = Field(default="fact", pattern="^(preference|fact|routine)$")
    subject_member_id: uuid.UUID | None = None
    visibility: str = Field(default="private", pattern="^(private|household)$")


class MemoryPatch(BaseModel):
    content: str | None = Field(default=None, min_length=1, max_length=500)
    kind: str | None = Field(default=None, pattern="^(preference|fact|routine)$")
    visibility: str | None = Field(default=None, pattern="^(private|household)$")


def _memory_out(m: MemoryRecord) -> dict:
    return {"id": str(m.id), "kind": m.kind, "content": m.content, "source": m.source, "visibility": m.visibility,
            "subject_member_id": str(m.subject_member_id) if m.subject_member_id else None,
            "created_at": _when(m.created_at), "updated_at": _when(m.updated_at), "last_used_at": _when(m.last_used_at)}


@router.get(H + "/memories")
async def list_memories(
    household: FamilyGroup = Depends(need("memory.own")), user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db),
) -> dict:
    consent = await hs.consent_state(db, user.id, "memory_long_term")
    records = await hs.active_memories(db, household.id, user.id, limit=500)
    return {"enabled": bool(consent and consent.granted), "items": [_memory_out(m) for m in records]}


@router.post(H + "/memories", status_code=201)
async def add_memory(
    payload: MemoryIn, household: FamilyGroup = Depends(need("memory.own")), user: User = Depends(get_current_user),
    device: Device = Depends(verify_device_signature), db: AsyncSession = Depends(get_db),
) -> dict:
    _same_owner(device, user)
    consent = await hs.memory_consent(db, user.id)
    if consent is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Turn on long-term memory first")
    _refuse_sensitive(payload.content)
    await hs.member_in(db, household.id, payload.subject_member_id)
    record = MemoryRecord(tenant_id=household.id, owner_user_id=user.id, kind=payload.kind,
                          content=" ".join(payload.content.split()), subject_member_id=payload.subject_member_id,
                          visibility=payload.visibility, source="user_stated", consent_id=consent.id)
    db.add(record)
    await db.flush()
    hs.log(db, user.id, "memory", "saved", "Saved a memory in the app",
           {"memory_id": str(record.id), "undo_collection": "memories", "undo_id": str(record.id)})
    await db.commit()
    return _memory_out(record)


def _refuse_sensitive(content: str | None) -> None:
    """Card, bank, ID and passport numbers, passwords and health details never go into memory (ADR 0060)."""
    refused = refused_kind(content)
    if refused:
        raise ProblemException(422, MESSAGES[refused], code="sensitive_refused")


async def _own_memory(db: AsyncSession, household: FamilyGroup, user: User, memory_id: uuid.UUID) -> MemoryRecord:
    record = await _get_owned(db, MemoryRecord, memory_id, household)
    if record.owner_user_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found")
    return record


@router.patch(H + "/memories/{memory_id}")
async def edit_memory(
    memory_id: uuid.UUID, payload: MemoryPatch, household: FamilyGroup = Depends(need("memory.own")),
    user: User = Depends(get_current_user), device: Device = Depends(verify_device_signature),
    db: AsyncSession = Depends(get_db),
) -> dict:
    _same_owner(device, user)
    record = await _own_memory(db, household, user, memory_id)
    changes = payload.model_dump(exclude_unset=True)
    _refuse_sensitive(changes.get("content"))
    for key, value in changes.items():
        setattr(record, key, " ".join(value.split()) if key == "content" else value)
    record.updated_at = utcnow()
    hs.log(db, user.id, "memory", "saved", "Edited a memory in the app", {"memory_id": str(record.id)})
    await db.commit()
    return _memory_out(record)


@router.delete(H + "/memories/{memory_id}")
async def delete_memory(
    memory_id: uuid.UUID, household: FamilyGroup = Depends(need("memory.own")), user: User = Depends(get_current_user),
    device: Device = Depends(verify_device_signature), db: AsyncSession = Depends(get_db),
) -> dict:
    _same_owner(device, user)
    record = await _own_memory(db, household, user, memory_id)
    record.deleted_at = utcnow()
    hs.log(db, user.id, "memory", "deleted", "Deleted a memory in the app (undo for 24 hours)", {"memory_id": str(record.id)})
    await db.commit()
    return {"deleted": True, "undo": {"collection": "memories", "id": str(record.id), "action": "deleted"}}


@router.post(H + "/memories/forget-all", status_code=202, response_model=PendingActionOut)
async def forget_all(
    household: FamilyGroup = Depends(need("actions.approve")), user: User = Depends(get_current_user),
    device: Device = Depends(verify_device_signature), db: AsyncSession = Depends(get_db),
    tools: ToolRegistry = Depends(get_tool_registry),
) -> PendingActionOut:
    """L3, app only: returns the PendingAction; nothing is deleted yet."""
    _same_owner(device, user)
    return await _propose("memory_forget_all", {}, user, device, db, tools)


# --------------------------------------------------------------------------- undo (L1, 24 hours)

_UNDOABLE = {"tasks": Task, "events": CalendarEvent, "shopping_items": ShoppingListItem, "expenses": Expense,
             "memories": MemoryRecord}
_UNDO_PERMISSION = {"tasks": "tasks.write", "events": "calendar.write", "shopping_items": "shopping.write",
                    "expenses": "finance.write", "memories": "memory.own"}


class UndoIn(BaseModel):
    collection: str = Field(pattern="^(" + "|".join(_UNDOABLE) + ")$")
    id: uuid.UUID
    action: str = Field(pattern="^(created|deleted)$")


@router.post(H + "/undo")
async def undo(
    payload: UndoIn, household: FamilyGroup = Depends(need("tasks.write", "calendar.write", "shopping.write", "finance.write", "memory.own")), user: User = Depends(get_current_user),
    device: Device = Depends(verify_device_signature), db: AsyncSession = Depends(get_db),
) -> dict:
    """Reverses one L1 create or delete within 24 hours."""
    _same_owner(device, user)
    model = _UNDOABLE[payload.collection]
    item = await db.get(model, payload.id)
    if item is None or item.tenant_id != household.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found")
    access = access_of(db)
    if not access.can(_UNDO_PERMISSION[payload.collection]) or not owns(access, item):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found")
    now = utcnow()
    if payload.action == "created":
        if item.deleted_at is not None or now - as_aware_utc(item.created_at) > hs.UNDO_WINDOW:
            raise HTTPException(status.HTTP_410_GONE, "This can no longer be undone")
        item.deleted_at = now
    else:
        if item.deleted_at is None or now - as_aware_utc(item.deleted_at) > hs.UNDO_WINDOW:
            raise HTTPException(status.HTTP_410_GONE, "This can no longer be undone")
        item.deleted_at = None
    if isinstance(item, Task):
        await sync_alarms(db, item)
    hs.log(db, user.id, "doer", "undone", f"Undid a {payload.action[:-1]} in {payload.collection.replace('_', ' ')}",
           {"collection": payload.collection, "id": str(payload.id)})
    await db.commit()
    return {"undone": True, "collection": payload.collection, "id": str(payload.id)}


# --------------------------------------------------------------------------- me: consents, reminders, export


class ConsentIn(BaseModel):
    granted: bool


@router.get("/me/consents")
async def my_consents(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)) -> list[dict]:
    out = []
    for purpose in CONSENT_PURPOSES:
        row = await hs.consent_state(db, user.id, purpose)
        # The AI switch shows what actually happens, also when the person was never asked (audit F4).
        granted = await ai_allowed(db, user.id) if purpose == AI_PURPOSE else bool(row and row.granted)
        out.append({"purpose": purpose, "granted": granted, "version": row.version if row else None,
                    "changed_at": _when(row.created_at) if row else None})
    return out


@router.put("/me/consents/{purpose}")
async def set_consent(
    purpose: str, payload: ConsentIn, user: User = Depends(get_current_user),
    device: Device = Depends(verify_device_signature), db: AsyncSession = Depends(get_db),
) -> dict:
    _same_owner(device, user)
    if purpose not in CONSENT_PURPOSES:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Unknown consent purpose")
    row = Consent(user_id=user.id, purpose=purpose, granted=payload.granted)
    db.add(row)
    Trace(db, user.id).add("guardian", "consent", f"{'Granted' if payload.granted else 'Withdrew'} consent: {purpose}",
                           {"purpose": purpose, "granted": payload.granted})
    await db.commit()
    return {"purpose": purpose, "granted": row.granted, "version": row.version, "changed_at": _when(row.created_at)}


def _reminder_out(r: Reminder) -> dict:
    return {"id": str(r.id), "title": r.title, "due_at": _when(r.due_at), "recurrence": r.recurrence, "status": r.status,
            "task_id": str(r.task_id) if r.task_id else None}


class ReminderPatch(BaseModel):
    status: str | None = Field(default=None, pattern="^(active|done)$")
    snooze_minutes: int | None = Field(default=None, ge=5, le=60 * 24 * 14)


@router.get("/me/reminders")
async def my_reminders(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)) -> list[dict]:
    rows = (await db.scalars(select(Reminder).where(Reminder.user_id == user.id, Reminder.status != "deleted")
                             .order_by(Reminder.due_at))).all()
    return [_reminder_out(r) for r in rows]


@router.patch("/me/reminders/{reminder_id}")
async def edit_reminder(
    reminder_id: uuid.UUID, payload: ReminderPatch, user: User = Depends(get_current_user),
    device: Device = Depends(verify_device_signature), db: AsyncSession = Depends(get_db),
) -> dict:
    _same_owner(device, user)
    reminder = await db.get(Reminder, reminder_id)
    if reminder is None or reminder.user_id != user.id or reminder.status == "deleted":
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Reminder not found")
    if payload.status:
        reminder.status = payload.status
        await follow_alarm(db, reminder)  # the task in Plan follows (ADR 0008)
    if payload.snooze_minutes:
        reminder.due_at = max(as_aware_utc(reminder.due_at), utcnow()) + timedelta(minutes=payload.snooze_minutes)
    await db.commit()
    return _reminder_out(reminder)


@router.post("/me/export", status_code=202, response_model=PendingActionOut)
async def request_export(
    user: User = Depends(get_current_user), device: Device = Depends(verify_device_signature),
    db: AsyncSession = Depends(get_db), tools: ToolRegistry = Depends(get_tool_registry),
) -> PendingActionOut:
    """Export is L4 (§10.5; ADR 0017): approved on a signed device with a
    passkey step-up first. The file is then fetched with GET below."""
    _same_owner(device, user)
    return await _propose("data_export", {}, user, device, db, tools)


@router.post("/me/delete", status_code=202, response_model=PendingActionOut)
async def request_account_deletion(
    user: User = Depends(get_current_user), device: Device = Depends(verify_device_signature),
    db: AsyncSession = Depends(get_db), tools: ToolRegistry = Depends(get_tool_registry),
) -> PendingActionOut:
    """L4 (PM-19, §10.9; ADR 0032): approved on a signed device with a passkey
    step-up. The account is closed at once and erased 30 days later."""
    _same_owner(device, user)
    return await _propose("account_delete", {}, user, device, db, tools)


@router.get("/me/export/{action_id}")
async def download_export(
    action_id: uuid.UUID, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db),
) -> dict:
    action = await db.get(PendingAction, action_id)
    if (action is None or action.user_id != user.id or action.tool_id != "data_export" or action.status != "executed"
            or action.executed_at is None or utcnow() - as_aware_utc(action.executed_at) > hs.EXPORT_WINDOW):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No export is ready; request a new one")
    Trace(db, user.id).add("guardian", "exported", "Owner downloaded their data export", {"action_id": str(action.id)})
    data = await hs.build_export(db, user.id)
    await db.commit()
    return data
