"""In-app notifications (blueprint §11.12, §14.10, §19.19; ADR 0012, ADR 0015,
ADR 0018).

`GET /households/{hid}/notifications` lists the household's notifications,
newest first, a page at a time (`cursor` from the previous page's
`next_cursor`). `unread` counts every unread notification, not just the page.
`POST /notifications/{id}/read` marks one read and
`POST /households/{hid}/notifications/read-all` marks them all ("Mark all as
read" on Screen 16). Both are L1 writes, so device-signed like every other
write. `GET /notifications/stream` is the live feed (Server-Sent Events): a
`notification` event for each new one and an `unread` event whenever the count
changes. The app keeps polling the list as the fallback when the stream drops.
A stream looks again when it is woken (a new notification or a read, ADR 0029)
and, failing that, on its own every few seconds.
Push delivery is not built: it needs a push service and the phone (§18.5).

Each item carries `category` (the Screen 16 filter: documents, family,
finance, system) and, for document reminders, `subject` (member, document
type, expiry date, stage). The app words the notification from `subject` in
the user's language and counts the days from today, so "expires in 30 days"
does not go stale; `title` and `body` stay as the English fallback.
"""

import base64
import binascii
import json
import time
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import StreamingResponse
from sqlalchemy import and_, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.deps import get_current_user, session_ended
from app.core import fanout, shared_state
from app.core.config import get_settings
from app.core.time import utcnow
from app.db.membership import access_for
from app.db.models.compliance import FamilyGroup
from app.db.models.device import Device
from app.db.models.jobs import Notification
from app.db.models.user import User
from app.db.session import get_db, get_session_factory
from app.db.tenancy import copy_context, set_context
from app.household.access import need
from app.security.signing import verify_device_signature

router = APIRouter(tags=["notifications"])

# Screen 16 filters. Kinds not listed here fall under "system".
CATEGORY = {"renewal_due": "documents", "document_expired": "documents"}

# Live feed limits (ADR 0018). A stream ends after STREAM_MAX_SECONDS and the
# app opens a new one, so the bearer token is checked again at least that
# often. Each poll reads the newest WINDOW notifications and sends the ones it
# has not seen, so one committed late with an earlier timestamp is still
# caught while it is in the window (a timestamp cursor would skip it).
STREAM_MAX_SECONDS = 300.0
# How long a stream waits for a wake-up signal before it looks on its own
# (ADR 0029). Signals reach it when they are shared (Redis) or come from this
# process (the worker inline); otherwise only its own looks find a change.
STREAM_POLL_SECONDS = 2.0
STREAM_SIGNALLED_POLL_SECONDS = 15.0
STREAM_RETRY_MS = 5000
WINDOW = 50
_HEARTBEAT_SECONDS = 15.0


def subject_of(n: Notification) -> dict | None:
    """The structured subject, read from the dedupe key (app/worker/handlers.py):
    a document reminder `doc:{member_id}:{doc_type}:{expiry_date}:{status}`, or
    an accepted invitation `invite:{invitation_id}:{role}:{member_id}`."""
    parts = n.dedupe_key.split(":")
    if len(parts) == 5 and parts[0] == "doc":
        return {"member_id": parts[1], "doc_type": parts[2], "expiry_date": parts[3], "status": parts[4]}
    if len(parts) == 4 and parts[0] == "invite":
        return {"invitation_id": parts[1], "role": parts[2], "member_id": parts[3] or None}
    return None


def notification_out(n: Notification) -> dict:
    return {"id": str(n.id), "kind": n.kind, "category": CATEGORY.get(n.kind, "system"), "severity": n.severity,
            "title": n.title, "body": n.body, "link": n.link, "subject": subject_of(n), "read": n.read_at is not None,
            "created_at": n.created_at.isoformat() if n.created_at else None}


def _encode_cursor(n: Notification) -> str:
    return base64.urlsafe_b64encode(str(n.id).encode()).decode().rstrip("=")


def _decode_cursor(cursor: str) -> uuid.UUID:
    try:
        return uuid.UUID(base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4)).decode())
    except (ValueError, binascii.Error, UnicodeDecodeError):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "The cursor is not valid") from None


@router.get("/households/{household_id}/notifications")
async def list_notifications(
    unread_only: bool = False,
    limit: int = Query(default=50, ge=1, le=200),
    cursor: str | None = None,
    household: FamilyGroup = Depends(need("notifications.read")),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    mine = and_(Notification.tenant_id == household.id, Notification.user_id == user.id)
    query = select(Notification).where(mine)
    if unread_only:
        query = query.where(Notification.read_at.is_(None))
    if cursor:
        after = _decode_cursor(cursor)
        if await db.scalar(select(Notification.id).where(mine, Notification.id == after)) is None:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "The cursor is not valid")
        # Keyset on (created_at, id), both descending. The reference time is read
        # in SQL, so it is compared in the database's own storage format.
        ref = select(Notification.created_at).where(Notification.id == after).scalar_subquery()
        query = query.where(or_(Notification.created_at < ref,
                                and_(Notification.created_at == ref, Notification.id < after)))
    rows = (await db.scalars(query.order_by(Notification.created_at.desc(), Notification.id.desc())
                             .limit(limit + 1))).all()
    page, more = rows[:limit], len(rows) > limit
    unread = await db.scalar(select(func.count()).select_from(Notification)
                             .where(mine, Notification.read_at.is_(None)))
    return {"items": [notification_out(n) for n in page], "unread": unread or 0,
            "next_cursor": _encode_cursor(page[-1]) if more else None}


def _sse(event: str, data: dict, event_id: str | None = None) -> str:
    head = f"id: {event_id}\n" if event_id is not None else ""
    return f"{head}event: {event}\ndata: {json.dumps(data, ensure_ascii=False, default=str)}\n\n"


@router.get("/notifications/stream")
async def notification_stream(
    request: Request,
    household_id: uuid.UUID | None = None,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    session_factory=Depends(get_session_factory),
) -> StreamingResponse:
    """Server-Sent Events for the caller's notification feed in one household
    (`household_id`, or the account's first household).

    Events: `unread` (`{household_id, unread}`) when the stream opens and each
    time the count changes; `notification` (one item, as in the list, with its
    id as the event id) for each new notification, oldest first; `reset` when
    a `Last-Event-ID` cannot be resumed from (the app reloads the list); `end`
    when the stream reaches its time limit. A `Last-Event-ID` naming one of
    the newest notifications replays the ones after it."""
    if household_id is not None:
        access = await access_for(db, user.id, household_id)  # ADR 0023
        if access is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Household not found")
        if not access.can("notifications.read"):
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Your role in this household does not allow this")
        await set_context(db, user.id, household_id)
    tenant = db.info.get("app.tenant_id") or ""
    if not tenant:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Household not found")
    hid, user_id = uuid.UUID(tenant), user.id
    mine = and_(Notification.tenant_id == hid, Notification.user_id == user_id)
    resume = request.headers.get("last-event-id")

    claims = request.state.access_claims
    # The token is checked again on every look, not only when the stream opens
    # (ADR 0038): the stream ends when the session ends (signed out, here or
    # everywhere; the device revoked; the account closed), when the caller's
    # access to the household is removed, and when the token itself expires.
    token_left = float(claims["exp"]) - time.time()

    async def poll() -> tuple[list[Notification], int, str | None]:
        async with session_factory() as session:
            copy_context(db, session)  # the same RLS scope (§12.7), applied on the session's first begin
            ended = await session_ended(session, claims)
            if ended is None:
                still = await access_for(session, user_id, hid)
                if still is None or not still.can("notifications.read"):
                    ended = "access_removed"
            if ended is not None:
                return [], 0, ended
            window = (await session.scalars(select(Notification).where(mine)
                                            .order_by(Notification.created_at.desc(), Notification.id.desc())
                                            .limit(WINDOW))).all()
            unread = await session.scalar(select(func.count()).select_from(Notification)
                                          .where(mine, Notification.read_at.is_(None)))
        return list(window), unread or 0, None

    async def stream():
        async with fanout.subscribe(fanout.feed_channel(user_id)) as woken:
            async for chunk in _stream(woken):
                yield chunk

    async def _stream(woken: fanout.Subscription):
        started = beat = time.monotonic()
        limit = min(STREAM_MAX_SECONDS, max(0.0, token_left))
        wait = min(_poll_seconds(), _HEARTBEAT_SECONDS)
        yield f"retry: {STREAM_RETRY_MS}\n: stream open\n\n"
        window, unread, ended = await poll()
        if ended is not None:
            yield _sse("end", {"reason": ended})
            return
        ids = [str(n.id) for n in window]
        seen = set(ids)
        if resume:
            if resume in seen:
                for n in reversed(window[:ids.index(resume)]):
                    yield _sse("notification", {**notification_out(n), "household_id": str(hid)}, str(n.id))
            else:
                yield _sse("reset", {"household_id": str(hid)})
        yield _sse("unread", {"household_id": str(hid), "unread": unread})
        while time.monotonic() - started < limit:
            if await request.is_disconnected():
                return
            if time.monotonic() - beat > _HEARTBEAT_SECONDS:
                beat = time.monotonic()
                yield ": keep-alive\n\n"
            left = limit - (time.monotonic() - started)
            if not await woken.wait(min(wait, max(0.0, left))) and wait >= left:
                break  # time is up with nothing new signalled: the app's next stream resumes from Last-Event-ID
            window, count, ended = await poll()
            if ended is not None:
                yield _sse("end", {"reason": ended})
                return
            for n in reversed(window):
                if str(n.id) not in seen:
                    seen.add(str(n.id))
                    yield _sse("notification", {**notification_out(n), "household_id": str(hid)}, str(n.id))
            if count != unread:
                unread = count
                yield _sse("unread", {"household_id": str(hid), "unread": unread})
        # The token's expiry came first: the app refreshes it and opens a new stream.
        yield _sse("end", {"reason": "token_expired" if limit < STREAM_MAX_SECONDS else "timeout"})

    return StreamingResponse(
        stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
    )


def _poll_seconds() -> float:
    if shared_state.backend() == "redis" or get_settings().worker_mode == "inline":
        return max(STREAM_POLL_SECONDS, STREAM_SIGNALLED_POLL_SECONDS)
    return STREAM_POLL_SECONDS


def _own_device(user: User, device: Device) -> None:
    if device.user_id != user.id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Device does not belong to the authenticated account")


@router.post("/households/{household_id}/notifications/read-all")
async def mark_all_read(
    household: FamilyGroup = Depends(need("notifications.read")),
    user: User = Depends(get_current_user),
    device: Device = Depends(verify_device_signature),
    db: AsyncSession = Depends(get_db),
) -> dict:
    _own_device(user, device)
    result = await db.execute(
        update(Notification)
        .where(Notification.tenant_id == household.id, Notification.user_id == user.id, Notification.read_at.is_(None))
        .values(read_at=utcnow())
        .execution_options(synchronize_session=False))
    await db.commit()
    await fanout.publish(fanout.feed_channel(user.id))  # the user's other open streams update their count
    return {"marked": result.rowcount or 0, "unread": 0}


@router.post("/notifications/{notification_id}/read")
async def mark_read(
    notification_id: uuid.UUID,
    user: User = Depends(get_current_user),
    device: Device = Depends(verify_device_signature),
    db: AsyncSession = Depends(get_db),
) -> dict:
    _own_device(user, device)
    note = await db.get(Notification, notification_id)
    if note is None or note.user_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Notification not found")
    if note.read_at is None:
        note.read_at = utcnow()
        await db.commit()
        await fanout.publish(fanout.feed_channel(user.id))
    return notification_out(note)
