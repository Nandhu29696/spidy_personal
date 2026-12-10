"""In-app notifications (blueprint §11.12, §14.10, §19.19; ADR 0012, ADR 0015).

`GET /households/{hid}/notifications` lists the household's notifications,
newest first, a page at a time (`cursor` from the previous page's
`next_cursor`). `unread` counts every unread notification, not just the page.
`POST /notifications/{id}/read` marks one read and
`POST /households/{hid}/notifications/read-all` marks them all ("Mark all as
read" on Screen 16). Both are L1 writes, so device-signed like every other
write. Push delivery and the SSE stream are not built: push needs a push
service and the phone (§18.5); the app polls this feed.

Each item carries `category` (the Screen 16 filter: documents, family,
finance, system) and, for document reminders, `subject` (member, document
type, expiry date, stage). The app words the notification from `subject` in
the user's language and counts the days from today, so "expires in 30 days"
does not go stale; `title` and `body` stay as the English fallback.
"""

import base64
import binascii
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import and_, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.deps import get_current_user
from app.core.time import utcnow
from app.db.models.compliance import Company
from app.db.models.device import Device
from app.db.models.jobs import Notification
from app.db.models.user import User
from app.db.session import get_db
from app.household.router import owned_household
from app.security.signing import verify_device_signature

router = APIRouter(tags=["notifications"])

# Screen 16 filters. Kinds not listed here fall under "system".
CATEGORY = {"renewal_due": "documents", "document_expired": "documents"}


def subject_of(n: Notification) -> dict | None:
    """The structured subject of a document reminder, read from its dedupe key
    `doc:{member_id}:{doc_type}:{expiry_date}:{status}` (app/worker/handlers.py)."""
    parts = n.dedupe_key.split(":")
    if len(parts) != 5 or parts[0] != "doc":
        return None
    return {"member_id": parts[1], "doc_type": parts[2], "expiry_date": parts[3], "status": parts[4]}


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
    household: Company = Depends(owned_household),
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


def _own_device(user: User, device: Device) -> None:
    if device.user_id != user.id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Device does not belong to the authenticated account")


@router.post("/households/{household_id}/notifications/read-all")
async def mark_all_read(
    household: Company = Depends(owned_household),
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
    return notification_out(note)
