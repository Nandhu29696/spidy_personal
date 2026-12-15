import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.deps import get_current_user
from app.core import fanout
from app.db.models.device import Device
from app.db.models.user import User
from app.db.session import get_db
from app.devices import service
from app.schemas.device import (
    DeviceIntegrityRequest,
    DeviceOut,
    DeviceRegisterRequest,
    DeviceRegisterResponse,
)
from app.security.integrity import IntegrityVerifier, get_integrity_verifier
from app.security.signing import verify_device_signature

router = APIRouter(prefix="/devices", tags=["devices"])


def _require_matching_device(signed_device: Device, user: User) -> None:
    """The device that signed the request must belong to the bearer-authenticated user."""
    if signed_device.user_id != user.id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Device does not belong to the authenticated account")


@router.post("", response_model=DeviceRegisterResponse, status_code=status.HTTP_201_CREATED)
async def register_device(
    payload: DeviceRegisterRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    integrity_verifier: IntegrityVerifier = Depends(get_integrity_verifier),
) -> DeviceRegisterResponse:
    """Authorized by a fresh account access token only — the device has no
    signing key registered server-side yet (§10.7). From here on, this
    device's requests must be signed (X-Spidy-Device / -Signature / -Timestamp
    / -Nonce headers, §10.6)."""
    device = await service.register_device(
        db,
        user=user,
        name=payload.name,
        platform=payload.platform,
        model=payload.model,
        os_version=payload.os_version,
        identity_pubkey=payload.identity_pubkey,
        confirm_pubkey=payload.confirm_pubkey,
        integrity_token=payload.integrity_token,
        integrity_verifier=integrity_verifier,
    )

    from app.auth import service as auth_service  # local import avoids a circular import

    access_token, expires_in, refresh_token = await auth_service.issue_tokens_for_device(db, user=user, device=device)

    return DeviceRegisterResponse(
        device=DeviceOut.model_validate(device),
        refresh_token=refresh_token,
        access_token=access_token,
        expires_in=expires_in,
    )


@router.get("", response_model=list[DeviceOut])
async def list_devices(
    user: User = Depends(get_current_user),
    signed_device: Device = Depends(verify_device_signature),
    db: AsyncSession = Depends(get_db),
) -> list[Device]:
    _require_matching_device(signed_device, user)
    return await service.list_devices(db, user_id=user.id)


@router.delete("/{device_id}", status_code=status.HTTP_204_NO_CONTENT)
async def revoke_device(
    device_id: uuid.UUID,
    user: User = Depends(get_current_user),
    signed_device: Device = Depends(verify_device_signature),
    db: AsyncSession = Depends(get_db),
) -> None:
    _require_matching_device(signed_device, user)
    await service.revoke_device(db, user_id=user.id, device_id=device_id)
    await fanout.publish(fanout.feed_channel(user.id))  # its open streams end at once (ADR 0038)


@router.post("/{device_id}/integrity", response_model=DeviceOut)
async def submit_integrity(
    device_id: uuid.UUID,
    payload: DeviceIntegrityRequest,
    user: User = Depends(get_current_user),
    signed_device: Device = Depends(verify_device_signature),
    db: AsyncSession = Depends(get_db),
    integrity_verifier: IntegrityVerifier = Depends(get_integrity_verifier),
) -> Device:
    _require_matching_device(signed_device, user)
    return await service.submit_integrity(
        db,
        user_id=user.id,
        device_id=device_id,
        integrity_token=payload.integrity_token,
        integrity_verifier=integrity_verifier,
    )
