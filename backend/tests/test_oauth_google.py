from httpx import AsyncClient

from app.auth.oauth_google import GoogleUserInfo, get_google_oauth_client
from app.main import app


class FakeGoogleOAuthClient:
    def __init__(self, userinfo: GoogleUserInfo) -> None:
        self._userinfo = userinfo

    async def fetch_userinfo(self, *, code: str) -> GoogleUserInfo:
        assert code == "valid-code"
        return self._userinfo


def _override_google_client(userinfo: GoogleUserInfo) -> None:
    app.dependency_overrides[get_google_oauth_client] = lambda: FakeGoogleOAuthClient(userinfo)


async def test_google_login_creates_new_account(client: AsyncClient) -> None:
    _override_google_client(
        GoogleUserInfo(sub="google-sub-1", email="newfromgoogle@example.com", email_verified=True, name="New User")
    )

    response = await client.post("/api/v1/auth/oauth/google", json={"code": "valid-code"})
    assert response.status_code == 200
    body = response.json()
    assert body["access_token"]
    assert body["refresh_token"] is None  # no device_id given, same rule as /auth/login


async def test_google_login_rejects_unverified_email(client: AsyncClient) -> None:
    _override_google_client(
        GoogleUserInfo(sub="google-sub-2", email="unverified@example.com", email_verified=False, name=None)
    )

    response = await client.post("/api/v1/auth/oauth/google", json={"code": "valid-code"})
    assert response.status_code == 401


async def test_google_login_links_existing_password_account_by_email(client: AsyncClient) -> None:
    signup = await client.post(
        "/api/v1/auth/signup", json={"email": "existing@example.com", "password": "correct horse battery"}
    )
    existing_user_id = signup.json()["id"]

    _override_google_client(
        GoogleUserInfo(sub="google-sub-3", email="existing@example.com", email_verified=True, name="Existing User")
    )
    response = await client.post("/api/v1/auth/oauth/google", json={"code": "valid-code"})
    assert response.status_code == 200

    # Second Google login with the same Google sub must resolve to the same account.
    response2 = await client.post("/api/v1/auth/oauth/google", json={"code": "valid-code"})
    assert response2.status_code == 200

    from app.core.security import decode_access_token

    payload = decode_access_token(response2.json()["access_token"])
    assert payload["sub"] == existing_user_id


async def test_google_login_then_register_device_issues_refresh_token(client: AsyncClient) -> None:
    from tests.signing_helper import make_device_keypair

    _override_google_client(
        GoogleUserInfo(sub="google-sub-4", email="withdevice@example.com", email_verified=True, name=None)
    )
    login = await client.post("/api/v1/auth/oauth/google", json={"code": "valid-code"})
    access_token = login.json()["access_token"]

    _, pubkey_pem = make_device_keypair()
    register = await client.post(
        "/api/v1/devices",
        json={"name": "Test phone", "platform": "android", "identity_pubkey": pubkey_pem, "integrity_token": "tok"},
        headers={"Authorization": f"Bearer {access_token}"},
    )
    assert register.status_code == 201
    assert register.json()["refresh_token"]
