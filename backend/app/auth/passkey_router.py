"""WebAuthn/passkey endpoints (§35.1: POST /auth/passkey/*).

NOT IMPLEMENTED. Registration/authentication-ceremony verification is
security-critical and was deliberately not hand-written without a live
browser/authenticator to test it against (the `webauthn` package is in
requirements.txt for when this is picked up). Routes exist now so the
mobile/web team can code against the final URL shape; every call fails
closed with 501, never a fake success.
"""

from fastapi import APIRouter, HTTPException, status

router = APIRouter(prefix="/auth/passkey", tags=["auth"])

_NOT_IMPLEMENTED = "Passkey/WebAuthn support is not implemented yet (see app/auth/passkey_router.py)."


@router.post("/register/options", status_code=status.HTTP_501_NOT_IMPLEMENTED)
async def passkey_register_options() -> None:
    raise HTTPException(status.HTTP_501_NOT_IMPLEMENTED, _NOT_IMPLEMENTED)


@router.post("/register/verify", status_code=status.HTTP_501_NOT_IMPLEMENTED)
async def passkey_register_verify() -> None:
    raise HTTPException(status.HTTP_501_NOT_IMPLEMENTED, _NOT_IMPLEMENTED)


@router.post("/login/options", status_code=status.HTTP_501_NOT_IMPLEMENTED)
async def passkey_login_options() -> None:
    raise HTTPException(status.HTTP_501_NOT_IMPLEMENTED, _NOT_IMPLEMENTED)


@router.post("/login/verify", status_code=status.HTTP_501_NOT_IMPLEMENTED)
async def passkey_login_verify() -> None:
    raise HTTPException(status.HTTP_501_NOT_IMPLEMENTED, _NOT_IMPLEMENTED)
