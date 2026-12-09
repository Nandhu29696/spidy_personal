from httpx import AsyncClient

from tests.signing_helper import make_device_keypair, sign_headers


async def _signup_login_and_register_device(client: AsyncClient, email: str):
    await client.post("/api/v1/auth/signup", json={"email": email, "password": "correct horse battery"})
    login = await client.post("/api/v1/auth/login", json={"email": email, "password": "correct horse battery"})
    access_token = login.json()["access_token"]

    private_key, pubkey_pem = make_device_keypair()
    register = await client.post(
        "/api/v1/devices",
        json={"name": "Test phone", "platform": "android", "identity_pubkey": pubkey_pem, "integrity_token": "any-non-empty-token"},
        headers={"Authorization": f"Bearer {access_token}"},
    )
    assert register.status_code == 201
    body = register.json()
    return access_token, private_key, body["device"]["id"]


async def test_register_device_requires_bearer_token(client: AsyncClient) -> None:
    _, pubkey_pem = make_device_keypair()
    response = await client.post(
        "/api/v1/devices",
        json={"name": "Test phone", "platform": "android", "identity_pubkey": pubkey_pem},
    )
    assert response.status_code == 401


async def test_list_devices_with_valid_signature(client: AsyncClient) -> None:
    access_token, private_key, device_id = await _signup_login_and_register_device(client, "list@example.com")

    headers = sign_headers(private_key, device_id=device_id, method="GET", path="/api/v1/devices")
    headers["Authorization"] = f"Bearer {access_token}"

    response = await client.get("/api/v1/devices", headers=headers)
    assert response.status_code == 200
    devices = response.json()
    assert len(devices) == 1
    assert devices[0]["id"] == device_id
    assert devices[0]["trust_level"] == "basic"


async def test_list_devices_rejects_invalid_signature(client: AsyncClient) -> None:
    access_token, private_key, device_id = await _signup_login_and_register_device(client, "badsig@example.com")

    headers = sign_headers(private_key, device_id=device_id, method="GET", path="/api/v1/devices")
    headers["X-Spidy-Signature"] = "not-a-real-signature"
    headers["Authorization"] = f"Bearer {access_token}"

    response = await client.get("/api/v1/devices", headers=headers)
    assert response.status_code == 401


async def test_list_devices_rejects_replayed_nonce(client: AsyncClient) -> None:
    access_token, private_key, device_id = await _signup_login_and_register_device(client, "replay@example.com")

    headers = sign_headers(private_key, device_id=device_id, method="GET", path="/api/v1/devices")
    headers["Authorization"] = f"Bearer {access_token}"

    first = await client.get("/api/v1/devices", headers=headers)
    assert first.status_code == 200

    replay = await client.get("/api/v1/devices", headers=headers)
    assert replay.status_code == 401


async def test_list_devices_rejects_stale_timestamp(client: AsyncClient) -> None:
    access_token, private_key, device_id = await _signup_login_and_register_device(client, "stale@example.com")

    headers = sign_headers(
        private_key, device_id=device_id, method="GET", path="/api/v1/devices", timestamp=1_000_000_000
    )
    headers["Authorization"] = f"Bearer {access_token}"

    response = await client.get("/api/v1/devices", headers=headers)
    assert response.status_code == 401


async def test_revoke_device(client: AsyncClient) -> None:
    access_token, private_key, device_id = await _signup_login_and_register_device(client, "revoke@example.com")

    headers = sign_headers(private_key, device_id=device_id, method="DELETE", path=f"/api/v1/devices/{device_id}")
    headers["Authorization"] = f"Bearer {access_token}"

    response = await client.delete(f"/api/v1/devices/{device_id}", headers=headers)
    assert response.status_code == 204

    list_headers = sign_headers(private_key, device_id=device_id, method="GET", path="/api/v1/devices")
    list_headers["Authorization"] = f"Bearer {access_token}"
    listing = await client.get("/api/v1/devices", headers=list_headers)
    # The revoked device itself can no longer authenticate (its own signature
    # now belongs to a revoked device) — it must be rejected, not just absent.
    assert listing.status_code == 401


async def test_submit_integrity(client: AsyncClient) -> None:
    import json

    access_token, private_key, device_id = await _signup_login_and_register_device(client, "integrity@example.com")

    payload = {"integrity_token": "another-non-empty-token"}
    body = json.dumps(payload).encode("utf-8")
    headers = sign_headers(
        private_key, device_id=device_id, method="POST", path=f"/api/v1/devices/{device_id}/integrity", body=body
    )
    headers["Authorization"] = f"Bearer {access_token}"
    headers["Content-Type"] = "application/json"

    response = await client.post(f"/api/v1/devices/{device_id}/integrity", content=body, headers=headers)
    assert response.status_code == 200
    assert response.json()["trust_level"] == "basic"
