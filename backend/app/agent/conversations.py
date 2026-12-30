"""Stored conversations (blueprint §12.4 `ai.conversations`, §14.10; ADR 0034).

A conversation is one chat thread. It is private to the account that held it
(RLS `user_id = app_current_user()`), and sits in the household it was held
in, or in none for an account with no household yet. The agent's short-term
memory is the last turns of the same thread, so a new chat starts clean.

Routes:
- `GET /me/conversations`, `GET /me/conversations/{id}/messages`,
  `DELETE /me/conversations/{id}`: the caller's own threads, any household.
- `GET /households/{hid}/conversations`, `.../{id}/messages`, `DELETE
  .../{id}` (§14.10): the same, limited to that household. Chat is the
  owner's, so these need `household.all_records`, as the agent alias does.

Editing a question (`POST .../{id}/rewind`, signed, L1) forgets the thread
from that question on, so the edited question is asked again in its place and
SPIDY's memory of the thread no longer holds the old turns.

Deleting a thread is L1: it removes the thread and its turns at once, with
an inline confirm in the app and no undo (ADR 0034 records the deviation
from "L1 = undo window"). It does not touch memories saved with memory_save,
the activity trace or approvals.
"""

import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, Query, Response
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent import arabic
from app.auth.deps import get_current_user
from app.core.problems import ProblemException
from app.compliance.service import UAE_TZ
from app.core.time import as_aware_utc, is_past, utcnow
from app.db.membership import first_household_id
from app.db.models.compliance import Conversation, ConversationMessage, FamilyGroup
from app.db.models.device import Device
from app.db.models.pending_action import PendingAction
from app.db.models.user import User
from app.db.session import get_db
from app.household.access import need
from app.household.service import mask_card_numbers
from app.security.signing import verify_device_signature

TITLE_MAX = 60
LIST_LIMIT = 50
MESSAGES_LIMIT = 200

router = APIRouter(tags=["conversations"])
owned_household = need("household.all_records")  # as in app.household.router


def title_from(text: str | None) -> str:
    """The thread's title: its first message, card numbers masked, on one line, cut at 60."""
    words = " ".join(mask_card_numbers(text or "").split())
    if not words:
        return "Chat"
    return words if len(words) <= TITLE_MAX else words[: TITLE_MAX - 1].rstrip() + "…"


def _not_found() -> ProblemException:
    return ProblemException(404, "Conversation not found", code="conversation_not_found")


async def _own(db: AsyncSession, user_id: uuid.UUID, conversation_id: uuid.UUID,
               tenant_id: uuid.UUID | None = None, *, in_household: bool = False) -> Conversation:
    row = await db.get(Conversation, conversation_id)
    if row is None or row.user_id != user_id or (in_household and row.tenant_id != tenant_id):
        raise _not_found()
    return row


async def open_conversation(db: AsyncSession, user_id: uuid.UUID, first_text: str, *,
                            conversation_id: uuid.UUID | None = None, new: bool = False) -> Conversation:
    """The thread a turn goes to: the one named (it must be the caller's), a
    new one when asked, else the caller's latest in their household, else a
    new one. Old clients name none and so keep one running thread."""
    if conversation_id is not None:
        return await _own(db, user_id, conversation_id)
    tenant_id = await first_household_id(db, user_id)
    if not new:
        latest = await db.scalar(
            select(Conversation)
            .where(Conversation.user_id == user_id,
                   Conversation.tenant_id == tenant_id if tenant_id else Conversation.tenant_id.is_(None))
            .order_by(Conversation.last_message_at.desc()).limit(1)
        )
        if latest is not None:
            return latest
    row = Conversation(tenant_id=tenant_id, user_id=user_id, channel="app", title=title_from(first_text))
    db.add(row)
    await db.flush()
    return row


def _iso(value: datetime | None) -> str | None:
    """UAE time, as the household routes give it, so the app's dates are Dubai days."""
    return as_aware_utc(value).astimezone(UAE_TZ).isoformat() if value else None


async def _list(db: AsyncSession, user_id: uuid.UUID, limit: int, tenant_id: uuid.UUID | None = None,
                *, in_household: bool = False) -> list[dict]:
    counts = (
        select(ConversationMessage.conversation_id, func.count().label("n"))
        .where(ConversationMessage.user_id == user_id).group_by(ConversationMessage.conversation_id).subquery()
    )
    query = (
        select(Conversation, counts.c.n).outerjoin(counts, counts.c.conversation_id == Conversation.id)
        .where(Conversation.user_id == user_id)
    )
    if in_household:
        query = query.where(Conversation.tenant_id == tenant_id)
    rows = (await db.execute(query.order_by(Conversation.last_message_at.desc()).limit(limit))).all()
    return [
        {"id": str(c.id), "title": c.title, "channel": c.channel, "household_id": str(c.tenant_id) if c.tenant_id else None,
         "created_at": _iso(c.created_at), "last_message_at": _iso(c.last_message_at), "messages": n or 0,
         "call_seconds": c.call_seconds}
        for c, n in rows
    ]


async def _approvals(db: AsyncSession, user_id: uuid.UUID, turns) -> dict[str, dict]:
    """The approvals these replies asked for, each with its state now."""
    ids = [uuid.UUID(i) for m in turns for i in m.action_ids or []]
    if not ids:
        return {}
    rows = (await db.scalars(select(PendingAction).where(PendingAction.user_id == user_id,
                                                         PendingAction.id.in_(ids)))).all()
    return {str(a.id): {"id": str(a.id), "tool_id": a.tool_id, "spoken_summary": a.spoken_summary,
                        "status": "expired" if a.status == "pending" and is_past(a.expires_at) else a.status,
                        "expires_at": _iso(a.expires_at)}
            for a in rows}


async def _messages(db: AsyncSession, row: Conversation, limit: int) -> dict:
    turns = (
        await db.scalars(
            select(ConversationMessage).where(ConversationMessage.conversation_id == row.id)
            .order_by(ConversationMessage.created_at.desc()).limit(limit)
        )
    ).all()
    approvals = await _approvals(db, row.user_id, turns)

    def extras(m: ConversationMessage) -> dict:
        found = [approvals[i] for i in m.action_ids or [] if i in approvals]
        return {**({"sources": m.sources} if m.sources else {}), **({"approvals": found} if found else {})}

    return {
        "id": str(row.id), "title": row.title,
        "messages": [{"id": str(m.id), "role": "spidy" if m.role == "model" else "you",
                      "text": arabic.without_waiting_list(m.text) if m.role == "model" else m.text,
                      "created_at": _iso(m.created_at), **extras(m)}
                     for m in reversed(turns)],
    }


async def _delete(db: AsyncSession, row: Conversation, device: Device) -> Response:
    if device.user_id != row.user_id:
        raise ProblemException(403, "Device does not belong to the authenticated account", code="forbidden")
    await db.execute(delete(ConversationMessage).where(ConversationMessage.conversation_id == row.id))
    await db.delete(row)
    await db.commit()
    return Response(status_code=204)


class Rewind(BaseModel):
    """Forget the thread from this question on: 0 is its first question."""

    user_turn: int = Field(ge=0, le=MESSAGES_LIMIT)
    #: The edited question: when it is the first, it names the thread again.
    text: str | None = Field(default=None, max_length=4000)


async def _rewind(db: AsyncSession, row: Conversation, device: Device, body: Rewind) -> dict:
    if device.user_id != row.user_id:
        raise ProblemException(403, "Device does not belong to the authenticated account", code="forbidden")
    asked = (await db.scalars(
        select(ConversationMessage.created_at).where(ConversationMessage.conversation_id == row.id,
                                                     ConversationMessage.role == "user")
        .order_by(ConversationMessage.created_at).offset(body.user_turn).limit(1))).first()
    if asked is not None:
        await db.execute(delete(ConversationMessage).where(ConversationMessage.conversation_id == row.id,
                                                           ConversationMessage.created_at >= asked))
        if body.user_turn == 0 and body.text:
            row.title = title_from(body.text)
        await db.flush()
    kept = await db.scalar(select(func.count()).select_from(ConversationMessage)
                           .where(ConversationMessage.conversation_id == row.id))
    await db.commit()
    return {"id": str(row.id), "kept": kept or 0}


def touch(row: Conversation) -> None:
    row.last_message_at = utcnow()


# --- the caller's own threads ---------------------------------------------

@router.get("/me/conversations")
async def my_conversations(
    limit: int = Query(default=LIST_LIMIT, ge=1, le=LIST_LIMIT),
    user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db),
) -> list[dict]:
    return await _list(db, user.id, limit)


@router.get("/me/conversations/{conversation_id}/messages")
async def my_conversation_messages(
    conversation_id: uuid.UUID, limit: int = Query(default=MESSAGES_LIMIT, ge=1, le=MESSAGES_LIMIT),
    user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db),
) -> dict:
    return await _messages(db, await _own(db, user.id, conversation_id), limit)


@router.delete("/me/conversations/{conversation_id}", status_code=204)
async def delete_my_conversation(
    conversation_id: uuid.UUID, user: User = Depends(get_current_user),
    device: Device = Depends(verify_device_signature), db: AsyncSession = Depends(get_db),
) -> Response:
    return await _delete(db, await _own(db, user.id, conversation_id), device)


@router.post("/me/conversations/{conversation_id}/rewind")
async def rewind_my_conversation(
    conversation_id: uuid.UUID, body: Rewind, user: User = Depends(get_current_user),
    device: Device = Depends(verify_device_signature), db: AsyncSession = Depends(get_db),
) -> dict:
    return await _rewind(db, await _own(db, user.id, conversation_id), device, body)


# --- §14.10: the same, in one household -------------------------------------

H = "/households/{household_id}/conversations"


@router.get(H)
async def household_conversations(
    limit: int = Query(default=LIST_LIMIT, ge=1, le=LIST_LIMIT),
    household: FamilyGroup = Depends(owned_household),
    user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db),
) -> list[dict]:
    return await _list(db, user.id, limit, household.id, in_household=True)


@router.get(H + "/{conversation_id}/messages")
async def household_conversation_messages(
    conversation_id: uuid.UUID, limit: int = Query(default=MESSAGES_LIMIT, ge=1, le=MESSAGES_LIMIT),
    household: FamilyGroup = Depends(owned_household),
    user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db),
) -> dict:
    row = await _own(db, user.id, conversation_id, household.id, in_household=True)
    return await _messages(db, row, limit)


@router.delete(H + "/{conversation_id}", status_code=204)
async def delete_household_conversation(
    conversation_id: uuid.UUID, household: FamilyGroup = Depends(owned_household),
    user: User = Depends(get_current_user), device: Device = Depends(verify_device_signature),
    db: AsyncSession = Depends(get_db),
) -> Response:
    return await _delete(db, await _own(db, user.id, conversation_id, household.id, in_household=True), device)


@router.post(H + "/{conversation_id}/rewind")
async def rewind_household_conversation(
    conversation_id: uuid.UUID, body: Rewind, household: FamilyGroup = Depends(owned_household),
    user: User = Depends(get_current_user), device: Device = Depends(verify_device_signature),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await _rewind(db, await _own(db, user.id, conversation_id, household.id, in_household=True), device, body)
