import uuid
from datetime import timedelta

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.security import (
    create_access_token,
    generate_refresh_token,
    hash_password,
    hash_refresh_token,
    verify_password,
)
from app.auth.oauth_google import GoogleUserInfo
from app.core.time import is_past, utcnow
from app.auth.device_key import DeviceKey, device_key
from app.db.models.oauth_account import OAuthAccount
from app.db.models.refresh_token import RefreshToken
from app.db.models.user import User


async def signup(db: AsyncSession, *, email: str, password: str) -> User:
    existing = await db.scalar(select(User).where(User.email == email))
    if existing is not None:
        # §27.2-style discipline: don't leak whether the account exists via a
        # different error shape than other validation failures.
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Could not create account")

    user = User(email=email, password_hash=hash_password(password))
    db.add(user)
    await db.commit()
    await db.refresh(user)
    return user


async def login_or_signup_with_google(db: AsyncSession, *, userinfo: GoogleUserInfo) -> User:
    """Find-or-create for Google Sign-In (§11.2 social login).

    Trusts `userinfo` as already-verified (see app/auth/oauth_google.py for
    why) but still refuses to create or link an account on an *unverified*
    Google email — that email is the only thing tying this sign-in to a
    SPIDY Account, so it must be one Google itself vouches for.
    """
    if not userinfo.email_verified:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Google account email is not verified")

    existing_link = await db.scalar(
        select(OAuthAccount).where(
            OAuthAccount.provider == "google", OAuthAccount.provider_account_id == userinfo.sub
        )
    )
    if existing_link is not None:
        user = await db.get(User, existing_link.user_id)
        if user is None or user.status != "active":
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Account not active")
        return user

    user = await db.scalar(select(User).where(User.email == userinfo.email))
    if user is None:
        user = User(email=userinfo.email, password_hash=None)
        db.add(user)
        await db.flush()  # assigns user.id without ending the transaction
    elif user.status != "active":
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Account not active")

    db.add(OAuthAccount(user_id=user.id, provider="google", provider_account_id=userinfo.sub, email=userinfo.email))
    await db.commit()
    await db.refresh(user)
    return user


async def authenticate(db: AsyncSession, *, email: str, password: str) -> User:
    user = await db.scalar(select(User).where(User.email == email))
    if user is None or user.password_hash is None or not verify_password(password, user.password_hash):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid email or password")
    if user.status != "active":
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Account not active")
    return user


async def issue_tokens_for_device(db: AsyncSession, *, user: User, device: DeviceKey) -> tuple[str, int, str]:
    """Returns (access_token, expires_in, raw_refresh_token)."""
    settings = get_settings()
    access_token, expires_in = create_access_token(user_id=user.id, device_id=device.id)

    raw_refresh = generate_refresh_token()
    refresh_row = RefreshToken(
        user_id=user.id,
        device_id=device.id,
        token_hash=hash_refresh_token(raw_refresh),
        expires_at=utcnow() + timedelta(days=settings.refresh_token_ttl_days),
    )
    db.add(refresh_row)
    await db.commit()

    return access_token, expires_in, raw_refresh


async def rotate_refresh_token(db: AsyncSession, *, raw_refresh_token: str) -> tuple[str, int, str]:
    settings = get_settings()
    token_hash = hash_refresh_token(raw_refresh_token)
    row = await db.scalar(select(RefreshToken).where(RefreshToken.token_hash == token_hash))

    if row is None or row.revoked_at is not None or is_past(row.expires_at):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid or expired refresh token")

    device = await device_key(db, row.device_id)
    if device is None or device.is_revoked:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Device no longer trusted")

    user = await db.get(User, row.user_id)
    if user is None or user.status != "active":
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Account not active")

    # Rotation: revoke the old token, issue a new one linked via rotated_from.
    row.revoked_at = utcnow()

    access_token, expires_in = create_access_token(user_id=user.id, device_id=device.id)
    raw_refresh = generate_refresh_token()
    new_row = RefreshToken(
        user_id=user.id,
        device_id=device.id,
        token_hash=hash_refresh_token(raw_refresh),
        expires_at=utcnow() + timedelta(days=settings.refresh_token_ttl_days),
        rotated_from=row.id,
    )
    db.add(new_row)
    await db.commit()

    return access_token, expires_in, raw_refresh


async def logout_all(db: AsyncSession, *, user_id: uuid.UUID) -> None:
    result = await db.scalars(
        select(RefreshToken).where(RefreshToken.user_id == user_id, RefreshToken.revoked_at.is_(None))
    )
    now = utcnow()
    for row in result:
        row.revoked_at = now
    await db.commit()
