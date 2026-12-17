"""The person's own email address for approved items (ADR 0054).

GET is read-only; every change is device-signed. A refused code still saves
the try it used, so codes cannot be guessed by repeating the request.
"""

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.deps import get_current_user
from app.compliance.service import Trace
from app.core.problems import ProblemException
from app.core.time import utcnow
from app.db.models.device import Device
from app.db.models.user import User
from app.db.session import get_db
from app.delivery import service
from app.security.signing import verify_device_signature

router = APIRouter(tags=["delivery"])


class AddressIn(BaseModel):
    address: str = Field(max_length=254)


class CodeIn(BaseModel):
    code: str = Field(min_length=1, max_length=12)


def _same_owner(device: Device, user: User) -> None:
    if device.user_id != user.id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Device does not belong to the authenticated account")


@router.get("/me/delivery/email")
async def get_email(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)) -> dict:
    return service.state(await service.email_row(db, user.id))


@router.put("/me/delivery/email")
async def set_email(payload: AddressIn, user: User = Depends(get_current_user),
                    device: Device = Depends(verify_device_signature), db: AsyncSession = Depends(get_db)) -> dict:
    """Set the address and email it a code."""
    _same_owner(device, user)
    try:
        row = await service.start(db, user.id, payload.address, utcnow())
    except ProblemException:
        await db.commit()  # keeps the hourly count
        raise
    Trace(db, user.id).add("guardian", "delivery", f"Sent a code to {service.mask(row.address)}",
                           {"channel": "email"})
    await db.commit()
    return service.state(row)


@router.post("/me/delivery/email/verify")
async def verify_email(payload: CodeIn, user: User = Depends(get_current_user),
                       device: Device = Depends(verify_device_signature), db: AsyncSession = Depends(get_db)) -> dict:
    _same_owner(device, user)
    try:
        row = await service.verify(db, user.id, payload.code, utcnow())
    except ProblemException:
        await db.commit()  # keeps the try it used
        raise
    Trace(db, user.id).add("guardian", "delivery", f"Verified {service.mask(row.address)} for approved items",
                           {"channel": "email"})
    await db.commit()
    return service.state(row)


@router.delete("/me/delivery/email")
async def remove_email(user: User = Depends(get_current_user), device: Device = Depends(verify_device_signature),
                       db: AsyncSession = Depends(get_db)) -> dict:
    _same_owner(device, user)
    await service.remove(db, user.id)
    Trace(db, user.id).add("guardian", "delivery", "Removed the email address: nothing more will be emailed",
                           {"channel": "email"})
    await db.commit()
    return service.state(None)
