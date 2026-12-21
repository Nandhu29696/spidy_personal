import uuid

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import service
from app.auth.deps import get_auth_db, get_current_user
from app.auth.oauth_google import GoogleOAuthClient, get_google_oauth_client
from app.core.rate_limit import login_account_limit, refresh_address_limit, signin_address_limit
from app.core.security import create_access_token
from app.auth.device_key import device_key
from app.db.models.user import User
from app.db.session import get_db
from app.schemas.auth import GoogleOAuthRequest, LoginRequest, RefreshRequest, SignupRequest, TokenPair, UserOut

router = APIRouter(prefix="/auth", tags=["auth"])


async def _tokens_for_login(db: AsyncSession, *, user: User, device_id: uuid.UUID | None) -> TokenPair:
    if device_id is None:
        # No device registered yet (§10.7 sequence: login happens before device
        # key generation). Short-lived access token only, just enough to call
        # POST /devices next; no refresh token is issued without a device.
        access_token, expires_in = create_access_token(user_id=user.id)
        return TokenPair(access_token=access_token, expires_in=expires_in, refresh_token=None)

    device = await device_key(db, device_id)
    if device is None or device.user_id != user.id or device.is_revoked:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Unknown or revoked device")

    access_token, expires_in, refresh_token = await service.issue_tokens_for_device(db, user=user, device=device)
    return TokenPair(access_token=access_token, expires_in=expires_in, refresh_token=refresh_token)


@router.post("/signup", response_model=UserOut, status_code=status.HTTP_201_CREATED,
             dependencies=[Depends(signin_address_limit)])
async def signup(payload: SignupRequest, db: AsyncSession = Depends(get_auth_db)) -> User:
    return await service.signup(db, email=payload.email, password=payload.password)


@router.post("/login", response_model=TokenPair, dependencies=[Depends(signin_address_limit)])
async def login(payload: LoginRequest, request: Request, db: AsyncSession = Depends(get_auth_db)) -> TokenPair:
    await login_account_limit(request, payload.email)
    user = await service.authenticate(db, email=payload.email, password=payload.password)
    return await _tokens_for_login(db, user=user, device_id=payload.device_id)


@router.post("/oauth/google", response_model=TokenPair, dependencies=[Depends(signin_address_limit)])
async def login_with_google(
    payload: GoogleOAuthRequest,
    db: AsyncSession = Depends(get_auth_db),
    google_client: GoogleOAuthClient = Depends(get_google_oauth_client),
) -> TokenPair:
    userinfo = await google_client.fetch_userinfo(code=payload.code)
    user = await service.login_or_signup_with_google(db, userinfo=userinfo)
    return await _tokens_for_login(db, user=user, device_id=payload.device_id)


@router.post("/refresh", response_model=TokenPair, dependencies=[Depends(refresh_address_limit)])
async def refresh(payload: RefreshRequest, db: AsyncSession = Depends(get_auth_db)) -> TokenPair:
    access_token, expires_in, refresh_token = await service.rotate_refresh_token(
        db, raw_refresh_token=payload.refresh_token
    )
    return TokenPair(access_token=access_token, expires_in=expires_in, refresh_token=refresh_token)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(request: Request, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)) -> None:
    """Sign out on this device (the one in the access token; ADR 0038)."""
    device_id = request.state.access_claims.get("device_id")
    await service.logout_device(db, user_id=user.id, device_id=uuid.UUID(device_id) if device_id else None)


@router.post("/logout-all", status_code=status.HTTP_204_NO_CONTENT)
async def logout_all(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)) -> None:
    await service.logout_all(db, user_id=user.id)
