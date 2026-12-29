"""The judge demo: no sign-in, a 24 h account with the synthetic family (ADR 0048).
Synthetic data only."""

import uuid
from datetime import datetime, timedelta

import pytest
from httpx import AsyncClient
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.auth.demo import DEMO_OVER
from app.core.config import get_settings
from app.core.time import as_aware_utc, utcnow
from app.db.models.compliance import FamilyGroup
from app.db.models.user import User
from app.demo.router import DEMO_DOMAIN
from app.worker.runner import Worker, enqueue
from tests.test_agent import _post_signed
from tests.test_api_contract import assert_problem
from tests.test_devices import make_device_keypair
from tests.test_household import Owner, _owner


@pytest.fixture
def maker(db_session):
    return async_sessionmaker(bind=db_session.bind, expire_on_commit=False, class_=AsyncSession)


@pytest.fixture
def demo_on(monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "demo_mode", True)
    return settings


async def _start(client: AsyncClient) -> Owner:
    """What the app does: start, register this device's key, seed the synthetic family."""
    started = await client.post("/api/v1/demo/start")
    assert started.status_code == 201, started.text
    token = started.json()["access_token"]
    key, pem = make_device_keypair()
    registered = await client.post("/api/v1/devices", headers={"Authorization": f"Bearer {token}"}, json={
        "name": "Judge browser", "platform": "web", "identity_pubkey": pem, "integrity_token": "web-app"})
    assert registered.status_code == 201, registered.text
    body = registered.json()
    seeded = await _post_signed(client, "/api/v1/compliance/demo/seed", key, body["device"]["id"], body["access_token"], {})
    assert seeded.status_code == 200, seeded.text
    me = Owner(client, body["access_token"], key, body["device"]["id"], seeded.json()["household_id"])
    me.refresh_token = body["refresh_token"]
    return me


async def test_the_demo_is_off_unless_the_deployment_turns_it_on(client: AsyncClient) -> None:
    assert get_settings().demo_mode is False
    assert_problem(await client.post("/api/v1/demo/start"), 404, "not_found")


async def test_a_demo_opens_the_synthetic_family_with_no_sign_in(client: AsyncClient, demo_on, maker) -> None:
    started = await client.post("/api/v1/demo/start")
    ends = as_aware_utc(datetime.fromisoformat(started.json()["ends_at"]))
    assert timedelta(hours=23, minutes=59) < ends - utcnow() <= timedelta(hours=24)

    me = await _start(client)
    households = (await me.get("/api/v1/households")).json()
    assert len(households) == 1 and households[0]["id"] == me.hid
    async with maker() as db:
        group = await db.get(FamilyGroup, uuid.UUID(me.hid))
        assert group.synthetic is True
        owner = await db.get(User, group.owner_user_id)
        assert owner.email.endswith("@" + DEMO_DOMAIN) and owner.password_hash is None
    assert len((await me.get(me.h("/documents"))).json()) > 0
    # Approvals stay device-signed: an unsigned write is refused.
    unsigned = await client.post(me.h("/tasks"), headers=me.auth, json={"title": "Buy milk"})
    assert unsigned.status_code in (400, 401, 403)


async def test_a_new_demo_gets_its_first_notifications_at_once(client: AsyncClient, demo_on, maker) -> None:
    me = await _start(client)
    await Worker(maker).run_once()
    feed = (await me.get(me.h("/notifications"))).json()
    assert any("passport expired 3 days ago" in n["body"] for n in feed["items"]), feed


async def test_a_demo_account_cannot_be_signed_into_with_a_password(client: AsyncClient, demo_on, maker) -> None:
    me = await _start(client)
    async with maker() as db:
        email = (await db.get(User, (await db.get(FamilyGroup, uuid.UUID(me.hid))).owner_user_id)).email
    for password in ("", "password", "correct horse battery"):
        login = await client.post("/api/v1/auth/login", json={"email": email, "password": password})
        assert login.status_code in (401, 422)


async def test_new_demos_are_limited_per_address(client: AsyncClient, demo_on, monkeypatch) -> None:
    monkeypatch.setattr(demo_on, "demo_starts_per_hour", 2)
    for _ in range(2):
        assert (await client.post("/api/v1/demo/start")).status_code == 201
    limited = await client.post("/api/v1/demo/start")
    assert_problem(limited, 429, "rate_limited")
    assert int(limited.headers["Retry-After"]) > 0


async def test_demos_running_at_once_are_capped(client: AsyncClient, demo_on, monkeypatch) -> None:
    monkeypatch.setattr(demo_on, "demo_max_running", 1)
    assert (await client.post("/api/v1/demo/start")).status_code == 201
    assert_problem(await client.post("/api/v1/demo/start"), 503, "demo_busy")


async def test_an_ended_demo_is_refused_at_once(client: AsyncClient, demo_on, maker) -> None:
    me = await _start(client)
    async with maker() as db:
        owner_id = (await db.get(FamilyGroup, uuid.UUID(me.hid))).owner_user_id
        await db.execute(update(User).where(User.id == owner_id).values(demo_expires_at=utcnow() - timedelta(seconds=1)))
        await db.commit()
    over = await me.get("/api/v1/households")
    assert over.status_code == 401 and over.json()["detail"] == DEMO_OVER
    refreshed = await client.post("/api/v1/auth/refresh", json={"refresh_token": me.refresh_token})
    assert refreshed.status_code == 401 and refreshed.json()["detail"] == DEMO_OVER


async def test_the_purge_erases_ended_demos_and_nothing_else(client: AsyncClient, demo_on, maker) -> None:
    ended = await _start(client)
    running = await _start(client)
    real = await _owner(client, "demo-purge-real@example.com")
    async with maker() as db:
        ended_owner = (await db.get(FamilyGroup, uuid.UUID(ended.hid))).owner_user_id
        await db.execute(update(User).where(User.id == ended_owner).values(demo_expires_at=utcnow() - timedelta(minutes=1)))
        await enqueue(db, kind="account_purge", tenant_id=None, payload={}, now=utcnow())
        await db.commit()
    result = await Worker(maker, clock=utcnow).run_once()
    assert result["done"] >= 1

    async def count(model, *where) -> int:
        async with maker() as db:
            return await db.scalar(select(func.count()).select_from(model).where(*where))

    assert await count(User, User.id == ended_owner) == 0
    assert await count(FamilyGroup, FamilyGroup.id == uuid.UUID(ended.hid)) == 0  # ON DELETE CASCADE
    assert await count(FamilyGroup, FamilyGroup.id == uuid.UUID(running.hid)) == 1
    assert await count(User, User.email == "demo-purge-real@example.com") == 1
    assert len((await real.get(real.h("/documents"))).json()) > 0


def test_demo_school_events_avoid_holidays_and_every_document_has_its_own_number():
    """29 Dec 2026: the parent-teacher meeting fell on 1 January, and all of Omar's numbers ended in 2000."""
    from datetime import date, timedelta

    from app.compliance.service import _SYNTHETIC_FAMILY, demo_number
    from app.household.service import school_day

    assert school_day(date(2026, 12, 29), 3) == date(2027, 1, 4)
    for n in range(400):
        today = date(2026, 1, 1) + timedelta(days=n)
        day = school_day(today, 3)
        assert today + timedelta(days=3) <= day <= today + timedelta(days=8)
        assert day.weekday() <= 3 and (day.month, day.day) not in {(1, 1), (12, 2), (12, 3)}
    numbers = [demo_number(name, doc) for name, _, _, docs in _SYNTHETIC_FAMILY for doc in docs]
    assert len({n[-4:] for n in numbers}) == len(numbers) == 16
