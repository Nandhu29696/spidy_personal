import uuid

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.time import utcnow
from app.db.models.device import Device
from app.db.models.user import User
from app.security.integrity import IntegrityVerifier


async def register_device(
    db: AsyncSession,
    *,
    user: User,
    name: str,
    platform: str,
    model: str | None,
    os_version: str | None,
    identity_pubkey: str,
    confirm_pubkey: str | None,
    integrity_token: str | None,
    integrity_verifier: IntegrityVerifier,
) -> Device:
    result = await integrity_verifier.verify(integrity_token)

    device = Device(
        user_id=user.id,
        name=name,
        platform=platform,
        model=model,
        os_version=os_version,
        identity_pubkey=identity_pubkey,
        confirm_pubkey=confirm_pubkey,
        attestation_summary=result.summary,
        trust_level=result.trust_level,
        integrity_last_ok_at=utcnow() if result.passed else None,
        last_seen_at=utcnow(),
    )
    db.add(device)
    await db.commit()
    await db.refresh(device)
    return device


async def list_devices(db: AsyncSession, *, user_id: uuid.UUID) -> list[Device]:
    result = await db.scalars(
        select(Device).where(Device.user_id == user_id, Device.revoked_at.is_(None)).order_by(Device.created_at)
    )
    return list(result)


async def revoke_device(db: AsyncSession, *, user_id: uuid.UUID, device_id: uuid.UUID) -> None:
    device = await db.get(Device, device_id)
    if device is None or device.user_id != user_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Device not found")
    device.revoked_at = utcnow()
    await db.commit()


async def submit_integrity(
    db: AsyncSession,
    *,
    user_id: uuid.UUID,
    device_id: uuid.UUID,
    integrity_token: str,
    integrity_verifier: IntegrityVerifier,
) -> Device:
    device = await db.get(Device, device_id)
    if device is None or device.user_id != user_id or device.is_revoked:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Device not found")

    result = await integrity_verifier.verify(integrity_token)
    device.attestation_summary = result.summary
    device.trust_level = result.trust_level
    device.integrity_last_ok_at = utcnow() if result.passed else device.integrity_last_ok_at
    await db.commit()
    await db.refresh(device)
    return device
