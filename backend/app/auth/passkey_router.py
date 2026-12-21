"""Passkey (WebAuthn) endpoints (§14.10, §19.4; ADR 0016).

- `POST /auth/passkey/register/options` and `/register/verify`: add a passkey
  to the signed-in account. Verify is a device-signed write, like adding a device.
- `POST /auth/passkey/login/options` and `/login/verify`: sign in with a
  passkey. Verify returns tokens exactly as `/auth/login` does, bound to the
  device when `device_id` names one of the account's devices.
- `GET /auth/passkeys` and `DELETE /auth/passkeys/{id}`: list and remove.

The ceremonies themselves are in app/auth/passkeys.py. L4 step-up uses the
same passkeys through `POST /actions/{id}/step-up/options` and the
`X-Spidy-StepUp` header (app/actions/router.py).
"""

import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import passkeys
from app.auth.deps import get_auth_db, get_current_user
from app.auth.device_key import DeviceKey, device_key
from app.auth.router import _tokens_for_login
from app.compliance.service import Trace
from app.core.rate_limit import signin_address_limit
from app.db.models.passkey import Passkey
from app.db.models.user import User
from app.db.session import get_db
from app.schemas.auth import TokenPair
from app.security.signing import verify_device_signature

router = APIRouter(prefix="/auth", tags=["auth"])


class RegisterVerifyIn(BaseModel):
    challenge_id: uuid.UUID
    credential: dict
    name: str | None = Field(default=None, max_length=64)


class LoginVerifyIn(BaseModel):
    challenge_id: uuid.UUID
    credential: dict
    device_id: uuid.UUID | None = None


def passkey_out(p: Passkey) -> dict:
    return {"id": str(p.id), "name": p.name, "created_at": p.created_at.isoformat() if p.created_at else None,
            "last_used_at": p.last_used_at.isoformat() if p.last_used_at else None}


def _own_device(user: User, device: DeviceKey) -> None:
    if device.user_id != user.id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Device does not belong to the authenticated account")


@router.post("/passkey/register/options")
async def passkey_register_options(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)) -> dict:
    return await passkeys.registration_options(db, user)


@router.post("/passkey/register/verify", status_code=status.HTTP_201_CREATED)
async def passkey_register_verify(
    payload: RegisterVerifyIn,
    user: User = Depends(get_current_user),
    device: DeviceKey = Depends(verify_device_signature),
    db: AsyncSession = Depends(get_db),
) -> dict:
    _own_device(user, device)
    passkey = await passkeys.register(db, user, challenge_id=payload.challenge_id, credential=payload.credential,
                                      name=payload.name)
    Trace(db, user.id).add("guardian", "passkey_added", "A passkey was added to this account",
                           {"passkey_id": str(passkey.id), "device_id": str(device.id)})
    await db.commit()
    return passkey_out(passkey)


@router.post("/passkey/login/options")
async def passkey_login_options(db: AsyncSession = Depends(get_auth_db)) -> dict:
    return await passkeys.login_options(db)


@router.post("/passkey/login/verify", response_model=TokenPair, dependencies=[Depends(signin_address_limit)])
async def passkey_login_verify(payload: LoginVerifyIn, db: AsyncSession = Depends(get_auth_db)) -> TokenPair:
    user = await passkeys.login(db, challenge_id=payload.challenge_id, credential=payload.credential)
    # The user has just passed the passkey check: a device this account no
    # longer knows (revoked, or from another account) is ignored rather than
    # refused, so the app registers this device next instead of asking for a
    # second passkey prompt. Only a valid device gets a refresh token.
    device_id = payload.device_id
    if device_id is not None:
        device = await device_key(db, device_id)
        if device is None or device.user_id != user.id or device.is_revoked:
            device_id = None
    return await _tokens_for_login(db, user=user, device_id=device_id)


@router.get("/passkeys")
async def list_passkeys(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)) -> list[dict]:
    rows = (await db.scalars(select(Passkey).where(Passkey.user_id == user.id).order_by(Passkey.created_at))).all()
    return [passkey_out(p) for p in rows]


@router.delete("/passkeys/{passkey_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_passkey(
    passkey_id: uuid.UUID,
    user: User = Depends(get_current_user),
    device: DeviceKey = Depends(verify_device_signature),
    db: AsyncSession = Depends(get_db),
) -> None:
    _own_device(user, device)
    passkey = await db.get(Passkey, passkey_id)
    if passkey is None or passkey.user_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Passkey not found")
    await db.delete(passkey)
    Trace(db, user.id).add("guardian", "passkey_removed", "A passkey was removed from this account",
                           {"passkey_id": str(passkey_id), "device_id": str(device.id)})
    await db.commit()
