import uuid

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import decode_access_token
from app.db.models.user import User
from app.db.session import get_db
from app.db.tenancy import set_context, set_user_context

_bearer = HTTPBearer(auto_error=False)


async def get_current_user(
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

    # RLS scope for the rest of the request (§12.7; no-op on SQLite).
    await set_user_context(db, user.id)
    return user


async def get_auth_db(db: AsyncSession = Depends(get_db)) -> AsyncSession:
    """The session for the routes that run before a user is known (sign-up,
    login, Google sign-in, refresh): it may read the identity tables across
    users, and nothing else (ADR 0014). Household data stays closed: no
    tenant is set."""
    await set_context(db, None, auth=True)
    return db
