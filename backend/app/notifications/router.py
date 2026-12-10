"""In-app notifications (blueprint §11.12, §14.10; ADR 0012).

`GET /households/{hid}/notifications` lists the household's notifications,
newest first. `POST /notifications/{id}/read` marks one read (an L1 write,
so device-signed like every other write). Push delivery is not built: it
needs a push service and the phone (§18.5); the app reads this feed.
"""

import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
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


def notification_out(n: Notification) -> dict:
    return {"id": str(n.id), "kind": n.kind, "severity": n.severity, "title": n.title, "body": n.body,
            "link": n.link, "read": n.read_at is not None,
            "created_at": n.created_at.isoformat() if n.created_at else None}


@router.get("/households/{household_id}/notifications")
async def list_notifications(
    unread_only: bool = False,
    limit: int = Query(default=50, ge=1, le=200),
    household: Company = Depends(owned_household),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    query = select(Notification).where(Notification.tenant_id == household.id, Notification.user_id == user.id)
    if unread_only:
        query = query.where(Notification.read_at.is_(None))
    rows = (await db.scalars(query.order_by(Notification.created_at.desc(), Notification.id).limit(limit))).all()
    unread = sum(1 for n in rows if n.read_at is None)
    return {"items": [notification_out(n) for n in rows], "unread": unread}


@router.post("/notifications/{notification_id}/read")
async def mark_read(
    notification_id: uuid.UUID,
    user: User = Depends(get_current_user),
    device: Device = Depends(verify_device_signature),
    db: AsyncSession = Depends(get_db),
) -> dict:
    if device.user_id != user.id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Device does not belong to the authenticated account")
    note = await db.get(Notification, notification_id)
    if note is None or note.user_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Notification not found")
    if note.read_at is None:
        note.read_at = utcnow()
        await db.commit()
    return notification_out(note)
