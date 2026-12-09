"""Google Sign-In (OAuth2 authorization code flow, §11.2 "social login").

The mobile/web client drives the consent screen itself (system browser /
custom tab, PKCE recommended client-side) and hands this backend only the
resulting authorization `code` — the Google client *secret* never leaves the
backend, matching the "client never holds a provider credential" rule
already applied to Gemini (§5.7.1, §10.5).

We trust Google's userinfo response because we fetched it ourselves, server
to server, over TLS, using an access token Google handed us directly in
exchange for our confidential client secret — the client never sees or
relays that access token. No local ID-token/JWT signature verification is
needed for that reason (contrast with the passkey/WebAuthn ceremony, which
verifies a signature produced by an untrusted client and so was deliberately
left unimplemented rather than hand-rolled, see app/auth/passkey_router.py).
"""

import dataclasses
from typing import Protocol

import httpx
from fastapi import HTTPException, status

from app.core.config import get_settings

_TOKEN_ENDPOINT = "https://oauth2.googleapis.com/token"
_USERINFO_ENDPOINT = "https://openidconnect.googleapis.com/v1/userinfo"


@dataclasses.dataclass
class GoogleUserInfo:
    sub: str
    email: str
    email_verified: bool
    name: str | None


class GoogleOAuthClient(Protocol):
    async def fetch_userinfo(self, *, code: str) -> GoogleUserInfo: ...


class HttpGoogleOAuthClient:
    """Real implementation — exchanges the code, then calls Google's userinfo endpoint."""

    async def fetch_userinfo(self, *, code: str) -> GoogleUserInfo:
        settings = get_settings()
        if not (settings.google_oauth_client_id and settings.google_oauth_client_secret and settings.google_oauth_redirect_uri):
            raise HTTPException(status.HTTP_501_NOT_IMPLEMENTED, "Google Sign-In is not configured on this server")

        async with httpx.AsyncClient(timeout=10.0) as client:
            token_response = await client.post(
                _TOKEN_ENDPOINT,
                data={
                    "code": code,
                    "client_id": settings.google_oauth_client_id,
                    "client_secret": settings.google_oauth_client_secret,
                    "redirect_uri": settings.google_oauth_redirect_uri,
                    "grant_type": "authorization_code",
                },
            )
            if token_response.status_code != 200:
                raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Could not exchange Google authorization code")

            access_token = token_response.json().get("access_token")
            if not access_token:
                raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Google did not return an access token")

            userinfo_response = await client.get(
                _USERINFO_ENDPOINT, headers={"Authorization": f"Bearer {access_token}"}
            )
            if userinfo_response.status_code != 200:
                raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Could not fetch Google account info")

        payload = userinfo_response.json()
        email = payload.get("email")
        if not email:
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Google account has no email")

        return GoogleUserInfo(
            sub=payload["sub"],
            email=email,
            email_verified=bool(payload.get("email_verified", False)),
            name=payload.get("name"),
        )


def get_google_oauth_client() -> GoogleOAuthClient:
    return HttpGoogleOAuthClient()
