"""SPIDY learns (ADR 0049): `/households/{household_id}/insights`.

GET finds patterns in the caller's own records (only with their `learning`
consent) and lists open suggestions. Accepting one is the person's tap: it
saves the proposed task as any app write would, L1 with a 24-hour undo for
a private task, L2 for one the household sees. Dismissing one ("Not now")
is remembered. Nothing is paid, sent or submitted.
"""

import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.deps import get_current_user
from app.compliance.service import uae_today
from app.core.problems import ProblemException
from app.core.time import utcnow
from app.db.models.compliance import FamilyGroup
from app.db.models.device import Device
from app.db.models.household import Insight, Task
from app.db.models.user import User
from app.db.session import get_db
from app.household import insights as learn
from app.household import service as hs
from app.household.access import access_of, need
from app.household.router import H, _same_owner, _task_out
from app.security.signing import verify_device_signature

router = APIRouter(tags=["insights"])


async def _learning_on(db: AsyncSession, user: User) -> bool:
    row = await hs.consent_state(db, user.id, "learning")
    return bool(row and row.granted)


@router.get(H + "/insights")
async def list_insights(
    household: FamilyGroup = Depends(need("tasks.write")), user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    if not await _learning_on(db, user):
        await learn.clear_open(db, household.id, user.id)
        await db.commit()
        return {"enabled": False, "items": []}
    rows = await learn.refresh(db, household.id, access_of(db), uae_today())
    out = [learn.insight_out(r) for r in rows]
    await db.commit()
    return {"enabled": True, "items": out}


async def _open_insight(db: AsyncSession, household: FamilyGroup, user: User, insight_id: uuid.UUID) -> Insight:
    row = await db.get(Insight, insight_id)
    if row is None or row.tenant_id != household.id or row.user_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Suggestion not found")
    if row.status != "open":
        raise ProblemException(409, "This suggestion was already answered", code="insight_decided")
    return row


@router.post(H + "/insights/{insight_id}/accept", status_code=201)
async def accept_insight(
    insight_id: uuid.UUID, household: FamilyGroup = Depends(need("tasks.write")),
    user: User = Depends(get_current_user), device: Device = Depends(verify_device_signature),
    db: AsyncSession = Depends(get_db),
) -> dict:
    _same_owner(device, user)
    if not await _learning_on(db, user):
        raise ProblemException(409, "Turn on 'SPIDY learns' in Privacy first", code="learning_off")
    row = await _open_insight(db, household, user, insight_id)
    task = learn.proposed_task(row, household.id, user.id)
    member = await hs.member_in(db, household.id, task.assignee_member_id)
    duplicate = await db.scalar(select(Task.id).where(
        Task.tenant_id == household.id, Task.deleted_at.is_(None), Task.status == "open", Task.title == task.title).limit(1))
    if duplicate is not None:
        raise ProblemException(409, "A task with this title is already open", code="task_exists")
    db.add(task)
    await db.flush()
    row.status, row.decided_at, row.task_id = "accepted", utcnow(), task.id
    level = 2 if task.visibility == "household" else 1
    hs.log(db, user.id, "doer", "saved", f"Accepted SPIDY's suggestion: added the {task.kind} '{task.title}'",
           {"task_id": str(task.id), "insight_id": str(row.id), "insight_kind": row.kind, "level": level,
            "undo_collection": "tasks", "undo_id": str(task.id)})
    await db.commit()
    return {"insight": learn.insight_out(row), "task": _task_out(task, {member.id: member} if member else {}),
            "level": level}


@router.post(H + "/insights/{insight_id}/dismiss")
async def dismiss_insight(
    insight_id: uuid.UUID, household: FamilyGroup = Depends(need("tasks.write")),
    user: User = Depends(get_current_user), device: Device = Depends(verify_device_signature),
    db: AsyncSession = Depends(get_db),
) -> dict:
    _same_owner(device, user)
    row = await _open_insight(db, household, user, insight_id)
    row.status, row.decided_at = "dismissed", utcnow()
    hs.log(db, user.id, "planner", "learned", "Noted 'not now' for a SPIDY suggestion",
           {"insight_id": str(row.id), "insight_kind": row.kind})
    await db.commit()
    return {"insight": learn.insight_out(row)}
