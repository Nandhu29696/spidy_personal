"""Signing out ends sessions and open notification streams (ADR 0038, tracker
W63). Synthetic data only.

Before this, an access token stayed good for its 15 minutes after "sign out
everywhere" or a device revocation, and an open notification stream checked
the token only when it opened. Now every request and every look of an open
stream checks the session: signed out on the device, signed out everywhere,
device revoked, account closed, household access removed, token expired."""

import asyncio
import time
import uuid

import jwt
import pytest
from httpx import AsyncClient
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.security import _settings, decode_access_token
from app.db.models.membership import Membership
from app.notifications import router as notif_router
from tests.signing_helper import make_device_keypair, sign_headers
from tests.test_household import Owner, _owner
from tests.test_memberships import _join, _user_id
from tests.test_run_stream import _events

STREAM = "/api/v1/notifications/stream"
PASSWORD = "correct horse battery"


@pytest.fixture
def maker(db_session):
    return async_sessionmaker(bind=db_session.bind, expire_on_commit=False, class_=AsyncSession)


@pytest.fixture(autouse=True)
def quick(monkeypatch):
    """Streams of up to 5 s that look every 50 ms: an end for any other reason
    than time must come well before 5 s."""
    monkeypatch.setattr(notif_router, "STREAM_MAX_SECONDS", 5.0)
    monkeypatch.setattr(notif_router, "STREAM_POLL_SECONDS", 0.05)


class Device:
    """One signed-in device: its key, its id and a device-bound token pair."""

    def __init__(self, client: AsyncClient, email: str, key, device_id: str, tokens: dict):
        self.client, self.email, self.key, self.device_id = client, email, key, device_id
        self.access, self.refresh = tokens["access_token"], tokens["refresh_token"]

    @property
    def auth(self) -> dict:
        return {"Authorization": f"Bearer {self.access}"}

    async def get(self, path: str, **params):
        return await self.client.get(path, params=params, headers=self.auth)

    async def send(self, method: str, path: str):
        headers = sign_headers(self.key, device_id=self.device_id, method=method, path=path, body=b"")
        return await self.client.request(method, path, headers={**headers, **self.auth})


async def _device(client: AsyncClient, email: str, bearer: str) -> Device:
    """Registers a new device with `bearer`, then signs in on it."""
    key, pem = make_device_keypair()
    made = await client.post("/api/v1/devices", headers={"Authorization": f"Bearer {bearer}"},
                             json={"name": "Test phone", "platform": "android", "identity_pubkey": pem, "integrity_token": "tok"})
    device_id = made.json()["device"]["id"]
    login = await client.post("/api/v1/auth/login", json={"email": email, "password": PASSWORD, "device_id": device_id})
    assert login.status_code == 200 and login.json()["refresh_token"]
    return Device(client, email, key, device_id, login.json())


async def _two_devices(client: AsyncClient, email: str) -> tuple[Owner, Device, Device]:
    me = await _owner(client, email)  # a household with the demo data, so a stream has a feed to follow
    return me, await _device(client, email, me.token), await _device(client, email, me.token)


async def _stream_while(device: Device, action, after: float = 0.3) -> tuple[list[tuple[str, dict]], float]:
    async def later():
        await asyncio.sleep(after)
        return await action()

    started = time.monotonic()
    resp, done = await asyncio.gather(device.get(STREAM), later())
    assert done.status_code == 204, done.text
    return _events(resp.text), time.monotonic() - started


async def test_signing_out_on_a_device_ends_its_session_and_stream_only(client: AsyncClient) -> None:
    me, phone, laptop = await _two_devices(client, "se1@example.com")
    events, took = await _stream_while(phone, lambda: client.post("/api/v1/auth/logout", headers=phone.auth))
    assert events[0][0] == "unread"
    assert events[-1] == ("end", {"reason": "signed_out"})
    assert took < 3.0  # ended by the sign-out, not by the 5 s limit

    refused = await phone.get("/api/v1/households")
    assert refused.status_code == 401 and refused.json()["detail"] == "Signed out"
    assert (await client.post("/api/v1/auth/refresh", json={"refresh_token": phone.refresh})).status_code == 401
    assert (await laptop.get("/api/v1/households")).status_code == 200  # the other device is still signed in
    assert (await client.post("/api/v1/auth/refresh", json={"refresh_token": laptop.refresh})).status_code == 200

    again = await client.post("/api/v1/auth/login", json={"email": phone.email, "password": PASSWORD, "device_id": phone.device_id})
    phone.access = again.json()["access_token"]
    assert (await phone.get("/api/v1/households")).status_code == 200  # signing in again on the device works


async def test_signing_out_everywhere_ends_every_session_and_stream(client: AsyncClient) -> None:
    me, phone, laptop = await _two_devices(client, "se2@example.com")
    events, took = await _stream_while(phone, lambda: client.post("/api/v1/auth/logout-all", headers=laptop.auth))
    assert events[-1] == ("end", {"reason": "signed_out"}) and took < 3.0

    for bearer in (phone.auth, laptop.auth, me.auth):  # device tokens and the device-less one
        refused = await client.get("/api/v1/households", headers=bearer)
        assert refused.status_code == 401 and refused.json()["detail"] == "Signed out"
    assert (await client.get(STREAM, headers=phone.auth)).status_code == 401  # no new stream either
    for device in (phone, laptop):
        assert (await client.post("/api/v1/auth/refresh", json={"refresh_token": device.refresh})).status_code == 401

    fresh = await client.post("/api/v1/auth/login", json={"email": phone.email, "password": PASSWORD, "device_id": laptop.device_id})
    assert (await client.get("/api/v1/households", headers={"Authorization": f"Bearer {fresh.json()['access_token']}"})).status_code == 200


async def test_revoking_a_device_ends_its_stream_and_its_token(client: AsyncClient) -> None:
    me, phone, laptop = await _two_devices(client, "se3@example.com")
    events, took = await _stream_while(phone, lambda: laptop.send("DELETE", f"/api/v1/devices/{phone.device_id}"))
    assert events[-1] == ("end", {"reason": "device_revoked"}) and took < 3.0

    refused = await phone.get("/api/v1/households")
    assert refused.status_code == 401 and refused.json()["detail"] == "Device no longer trusted"
    assert (await laptop.get("/api/v1/households")).status_code == 200


async def test_a_stream_ends_when_its_token_expires(client: AsyncClient) -> None:
    me, phone, _ = await _two_devices(client, "se4@example.com")
    claims = decode_access_token(phone.access)
    short = jwt.encode({**claims, "exp": int(time.time()) + 2}, _settings.jwt_secret, algorithm=_settings.jwt_algorithm)

    started = time.monotonic()
    events = _events((await client.get(STREAM, headers={"Authorization": f"Bearer {short}"})).text)
    assert events[-1] == ("end", {"reason": "token_expired"})
    assert time.monotonic() - started < 4.0  # not the 5 s limit
    plain = _events((await phone.get(STREAM)).text)  # a normal token runs to the limit
    assert plain[-1] == ("end", {"reason": "timeout"})


async def test_a_removed_member_stream_ends(client: AsyncClient, db_session, maker) -> None:
    me = await _owner(client, "se5-owner@example.com")
    adult = await _owner(client, "se5-adult@example.com")
    adult_id = await _user_id(db_session, adult)  # before joining: then the household has two memberships
    await _join(db_session, me, adult, "adult", "Lina Haddad")

    async def remove():
        async with maker() as db:
            await db.execute(update(Membership).where(Membership.tenant_id == uuid.UUID(me.hid),
                                                      Membership.user_id == adult_id).values(status="removed"))
            await db.commit()

    async def later():
        await asyncio.sleep(0.3)
        await remove()

    resp, _ = await asyncio.gather(adult.get(STREAM, household_id=me.hid), later())
    events = _events(resp.text)
    assert events[0] == ("unread", {"household_id": me.hid, "unread": 0})
    assert events[-1] == ("end", {"reason": "access_removed"})
    assert (await adult.get(STREAM, household_id=me.hid)).status_code == 404  # and cannot open a new one
