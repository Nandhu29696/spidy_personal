from httpx import AsyncClient


async def test_signup_then_login_without_device_returns_access_token_only(client: AsyncClient) -> None:
    signup = await client.post("/api/v1/auth/signup", json={"email": "owner@example.com", "password": "correct horse battery"})
    assert signup.status_code == 201
    assert signup.json()["email"] == "owner@example.com"

    login = await client.post("/api/v1/auth/login", json={"email": "owner@example.com", "password": "correct horse battery"})
    assert login.status_code == 200
    body = login.json()
    assert body["access_token"]
    assert body["refresh_token"] is None


async def test_signup_duplicate_email_rejected(client: AsyncClient) -> None:
    payload = {"email": "dupe@example.com", "password": "correct horse battery"}
    first = await client.post("/api/v1/auth/signup", json=payload)
    assert first.status_code == 201
    second = await client.post("/api/v1/auth/signup", json=payload)
    assert second.status_code == 400


async def test_login_wrong_password_rejected(client: AsyncClient) -> None:
    await client.post("/api/v1/auth/signup", json={"email": "owner2@example.com", "password": "correct horse battery"})
    login = await client.post("/api/v1/auth/login", json={"email": "owner2@example.com", "password": "wrong password"})
    assert login.status_code == 401


async def test_refresh_rotates_token_and_rejects_reuse(client: AsyncClient) -> None:
    from tests.signing_helper import make_device_keypair

    await client.post("/api/v1/auth/signup", json={"email": "rotate@example.com", "password": "correct horse battery"})
    login = await client.post("/api/v1/auth/login", json={"email": "rotate@example.com", "password": "correct horse battery"})
    access_token = login.json()["access_token"]

    _, pubkey_pem = make_device_keypair()
    register = await client.post(
        "/api/v1/devices",
        json={"name": "Test phone", "platform": "android", "identity_pubkey": pubkey_pem, "integrity_token": "any-non-empty-token"},
        headers={"Authorization": f"Bearer {access_token}"},
    )
    assert register.status_code == 201
    old_refresh = register.json()["refresh_token"]

    first_refresh = await client.post("/api/v1/auth/refresh", json={"refresh_token": old_refresh})
    assert first_refresh.status_code == 200
    assert first_refresh.json()["refresh_token"] != old_refresh

    replay = await client.post("/api/v1/auth/refresh", json={"refresh_token": old_refresh})
    assert replay.status_code == 401


async def test_logout_all_revokes_refresh_tokens(client: AsyncClient) -> None:
    from tests.signing_helper import make_device_keypair

    await client.post("/api/v1/auth/signup", json={"email": "logout@example.com", "password": "correct horse battery"})
    login = await client.post("/api/v1/auth/login", json={"email": "logout@example.com", "password": "correct horse battery"})
    access_token = login.json()["access_token"]

    _, pubkey_pem = make_device_keypair()
    register = await client.post(
        "/api/v1/devices",
        json={"name": "Test phone", "platform": "android", "identity_pubkey": pubkey_pem, "integrity_token": "any-non-empty-token"},
        headers={"Authorization": f"Bearer {access_token}"},
    )
    refresh_token = register.json()["refresh_token"]

    logout = await client.post("/api/v1/auth/logout-all", headers={"Authorization": f"Bearer {access_token}"})
    assert logout.status_code == 204

    refresh_after_logout = await client.post("/api/v1/auth/refresh", json={"refresh_token": refresh_token})
    assert refresh_after_logout.status_code == 401
