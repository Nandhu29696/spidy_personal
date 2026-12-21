"""Sign-in protection (ADR 0059): limits per address and per account, even work for unknown emails, and
forwarded addresses believed only from private-network proxies."""

import re
from pathlib import Path

from httpx import AsyncClient
from uvicorn.middleware.proxy_headers import _TrustedHosts

from app.auth import service as auth_service
from app.core.config import get_settings

LOGIN = "/api/v1/auth/login"


async def _signup(client: AsyncClient, email: str, password: str = "correct horse battery") -> None:
    response = await client.post("/api/v1/auth/signup", json={"email": email, "password": password})
    assert response.status_code == 201, response.text


async def test_wrong_passwords_for_one_account_are_limited(client: AsyncClient, monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "login_attempts_per_account", 3)
    await _signup(client, "guess1@example.com")
    for _ in range(3):
        wrong = await client.post(LOGIN, json={"email": "guess1@example.com", "password": "not the password"})
        assert wrong.status_code == 401
    limited = await client.post(LOGIN, json={"email": "GUESS1@example.com", "password": "correct horse battery"})
    assert limited.status_code == 429, limited.text  # even the right password waits: the account is cooling down
    assert limited.json()["code"] == "rate_limited" and int(limited.headers["Retry-After"]) > 0


async def test_sign_ins_from_one_address_are_limited(client: AsyncClient, monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "signin_attempts_per_address", 2)
    for n in range(2):
        response = await client.post(LOGIN, json={"email": f"spray{n}@example.com", "password": "Summer2026!"})
        assert response.status_code == 401
    limited = await client.post(LOGIN, json={"email": "spray9@example.com", "password": "Summer2026!"})
    assert limited.status_code == 429
    signup = await client.post("/api/v1/auth/signup", json={"email": "new@example.com", "password": "long enough pw"})
    assert signup.status_code == 429  # sign-ups share the address limit


async def test_refreshes_from_one_address_are_limited(client: AsyncClient, monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "refreshes_per_address", 1)
    first = await client.post("/api/v1/auth/refresh", json={"refresh_token": "x" * 40})
    assert first.status_code == 401
    second = await client.post("/api/v1/auth/refresh", json={"refresh_token": "x" * 40})
    assert second.status_code == 429


async def test_unknown_email_does_the_same_password_work(client: AsyncClient, monkeypatch) -> None:
    checked: list[str] = []
    real = auth_service.verify_password

    def counted(password, password_hash):
        checked.append(password_hash[:9])
        return real(password, password_hash)

    monkeypatch.setattr(auth_service, "verify_password", counted)
    response = await client.post(LOGIN, json={"email": "nobody@example.com", "password": "anything at all"})
    assert response.status_code == 401 and response.json()["detail"] == "Invalid email or password"
    assert checked == ["$argon2id"]  # a real Argon2 check ran, as for a wrong password


def test_forwarded_addresses_are_believed_only_from_private_proxies() -> None:
    dockerfile = (Path(__file__).resolve().parents[2] / "Dockerfile").read_text(encoding="utf-8")
    assert "--forwarded-allow-ips='*'" not in dockerfile
    trusted = _TrustedHosts(re.search(r'ENV FORWARDED_ALLOW_IPS="([^"]+)"', dockerfile).group(1))
    # nginx on the host reaches the container from Docker's bridge network.
    assert "172.18.0.1" in trusted and "127.0.0.1" in trusted
    # A visitor's own X-Forwarded-For entry is ignored; the address the proxy saw is used.
    assert trusted.get_trusted_client_host("6.6.6.6, 203.0.113.9") == "203.0.113.9"
    assert "203.0.113.9" not in trusted
