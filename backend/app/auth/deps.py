import uuid
from collections.abc import AsyncGenerator

import jwt
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.demo import DEMO_OVER, demo_over
from app.core.security import decode_access_token
from app.core.time import as_aware_utc
from app.db.models.device import Device
from app.db.models.user import User
from app.db import session as db_session
from app.db.session import get_db
from app.db.tenancy import set_context, set_user_context

_bearer = HTTPBearer(auto_error=False)


ENDED_DETAIL = {
    "account_closed": "Account not active",
    "signed_out": "Signed out",
    "device_revoked": "Device no longer trusted",
}


async def session_ended(db: AsyncSession, claims: dict) -> str | None:
    """Why the session behind a verified access token has ended, or None while
    it stands (ADR 0038): the account is closed (`account_closed`), the user
    signed out everywhere after the token was issued (`signed_out`), signed out
    on the token's device after it was issued (`signed_out`), or that device
    was revoked (`device_revoked`). Reads only the caller's own rows, so it
    works in the user's RLS scope. Every request runs it; so does an open
    notification stream on each look."""
    user_id = uuid.UUID(claims["sub"])
    issued = float(claims.get("iat") or 0)
    row = (await db.execute(select(User.status, User.sessions_revoked_at).where(User.id == user_id))).first()
    if row is None or row.status != "active":
        return "account_closed"
    if row.sessions_revoked_at is not None and issued < as_aware_utc(row.sessions_revoked_at).timestamp():
        return "signed_out"
    device_id = claims.get("device_id")
    if device_id:
        device = (await db.execute(select(Device.revoked_at, Device.signed_out_at)
                                   .where(Device.id == uuid.UUID(device_id), Device.user_id == user_id))).first()
        if device is None or device.revoked_at is not None:
            return "device_revoked"
        if device.signed_out_at is not None and issued < as_aware_utc(device.signed_out_at).timestamp():
            return "signed_out"
    return None


async def get_current_user(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
    db: AsyncSession = Depends(get_db),
) -> User:
    if credentials is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Missing bearer token")

    try:
        payload = decode_access_token(credentials.credentials)
    except jwt.PyJWTError:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid or expired access token")

    if payload.get("type") != "access":
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Wrong token type")

    user_id = uuid.UUID(payload["sub"])
    # RLS (ADR 0014): the users table shows only the caller's own row, so the
    # user scope comes first, from the verified token.
    await set_context(db, user_id)
    user = await db.get(User, user_id)
    if user is None or user.status != "active":
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Account not active")
    if demo_over(user):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, DEMO_OVER)
    ended = await session_ended(db, payload)
    if ended is not None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, ENDED_DETAIL[ended])
    request.state.access_claims = payload  # for routes that need the token's device or times (ADR 0038)

    # RLS scope for the rest of the request (§12.7; no-op on SQLite).
    await set_user_context(db, user.id)
    return user


async def get_auth_db(db: AsyncSession = Depends(get_db)) -> AsyncGenerator[AsyncSession, None]:
    """The session for the routes that run before a user is known (sign-up,
    login, Google sign-in, refresh, passkey login): it may read the identity
    tables across users, and nothing else (ADR 0014). Household data stays
    closed: no tenant is set.

    With the separate sign-in role configured (`SPIDY_AUTH_DATABASE_URL`, ADR
    0020) the whole request runs as that role, which has no grant on any
    household table and sees only the identity columns sign-in needs; the
    main session is never used. Otherwise it is the main session with the
    auth flag."""
    factory = db_session.get_auth_session_factory()
    if factory is None:
        await set_context(db, None, auth=True)
        yield db
        return
    async with factory() as session:
        await set_context(session, None, auth=True)
        yield session
