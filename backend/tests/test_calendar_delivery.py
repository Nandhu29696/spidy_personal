"""Google Calendar after approval (ADR 0054, step 2). Synthetic data; Google is
a fake transport, never the real service."""

import json
import urllib.parse
import uuid
from datetime import timedelta

import httpx
import pytest
from httpx import AsyncClient
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import get_settings
from app.core.time import utcnow
from app.db.models.delivery import CalendarConnection, Delivery
from app.db.models.jobs import DomainEvent, Notification
from app.delivery import google_calendar as google
from app.providers.llm import LLMResponse, ToolCall
from app.worker.runner import Worker
from tests.test_agent import _override_llm
from tests.test_api_contract import assert_problem
from tests.test_household import _owner

REFRESH = "synthetic-refresh-token-not-real"


@pytest.fixture
def maker(db_session):
    return async_sessionmaker(bind=db_session.bind, expire_on_commit=False, class_=AsyncSession)


@pytest.fixture
def configured(monkeypatch):
    settings = get_settings()
    for name, value in (("google_oauth_client_id", "client-id.test"), ("google_oauth_client_secret", "not-a-secret"),
                        ("google_calendar_redirect_uri", "https://api.example.test/api/v1/calendar/google/callback")):
        monkeypatch.setattr(settings, name, value)


class FakeGoogle:
    """Google's token, userinfo, events and revoke endpoints."""

    def __init__(self, *, scope: str = f"openid email {google.SCOPE_EVENTS}", refresh: str | None = REFRESH,
                 events_status: int = 200, refresh_error: str | None = None) -> None:
        self.scope, self.refresh, self.events_status, self.refresh_error = scope, refresh, events_status, refresh_error
        self.events: list[dict] = []
        self.revoked: list[str] = []
        self.token_calls: list[dict] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url == google.TOKEN_URL:
            form = dict(urllib.parse.parse_qsl(request.content.decode()))
            self.token_calls.append(form)
            if form["grant_type"] == "refresh_token":
                if self.refresh_error:
                    return httpx.Response(400, json={"error": self.refresh_error})
                return httpx.Response(200, json={"access_token": "access-2", "expires_in": 3599})
            body = {"access_token": "access-1", "scope": self.scope, "expires_in": 3599}
            if self.refresh:
                body["refresh_token"] = self.refresh
            return httpx.Response(200, json=body)
        if url == google.USERINFO_URL:
            return httpx.Response(200, json={"email": "omar.haddad@example.com", "email_verified": True})
        if url == google.EVENTS_URL:
            event = json.loads(request.content)
            if any(e["id"] == event["id"] for e in self.events):
                return httpx.Response(409, json={"error": {"message": "duplicate"}})
            if self.events_status == 200:
                self.events.append(event)
            return httpx.Response(self.events_status, json=event)
        if url == google.REVOKE_URL:
            self.revoked.append(dict(urllib.parse.parse_qsl(request.content.decode()))["token"])
            return httpx.Response(200)
        return httpx.Response(404)


async def _connect(me, fake: FakeGoogle) -> str:
    google.set_transport(httpx.MockTransport(fake))
    started = await me.send("POST", "/api/v1/me/calendar/google/start")
    assert started.status_code == 200, started.text
    query = dict(urllib.parse.parse_qsl(urllib.parse.urlparse(started.json()["url"]).query))
    page = await me.client.get("/api/v1/calendar/google/callback", params={"state": query["state"], "code": "c0de"})
    assert page.status_code == 200, page.text
    return query["state"]


async def _pack(me) -> dict:
    _override_llm([LLMResponse(text=None, tool_calls=[ToolCall(call_id="p", name="prepare_renewal_pack",
                                                                args={"member": "me"})])])
    r = await me.send("POST", me.h("/agent/messages"), {"text": "Sort out my renewals"})
    assert r.status_code == 200, r.text
    return r.json()["pending_action"]


async def test_calendar_is_hidden_until_the_server_is_set_up(client: AsyncClient) -> None:
    me = await _owner(client, "cal0@example.com")
    assert (await me.get("/api/v1/me/calendar")).json() == {"available": False, "status": "not_connected",
                                                            "connected": False, "account": None}
    assert_problem(await me.send("POST", "/api/v1/me/calendar/google/start"), 409, "calendar_off")
    assert "calendar_to" not in (await _pack(me))["args"]


async def test_connect_approve_and_the_worker_adds_the_dates_once(client: AsyncClient, maker, configured) -> None:
    me = await _owner(client, "cal1@example.com")
    fake = FakeGoogle()
    google.set_transport(httpx.MockTransport(fake))
    started = (await me.send("POST", "/api/v1/me/calendar/google/start")).json()
    query = dict(urllib.parse.parse_qsl(urllib.parse.urlparse(started["url"]).query))
    assert query["scope"] == f"openid email {google.SCOPE_EVENTS}" and query["access_type"] == "offline"
    assert query["redirect_uri"].endswith("/calendar/google/callback") and "client_secret" not in started["url"]

    page = await client.get("/api/v1/calendar/google/callback", params={"state": query["state"], "code": "c0de"})
    assert page.status_code == 200 and "Google Calendar connected" in page.text
    assert page.headers["cache-control"] == "no-store"
    state = (await me.get("/api/v1/me/calendar")).json()
    assert state == {"available": True, "status": "connected", "connected": True, "account": "o•••@example.com"}
    async with maker() as db:  # the refresh token is sealed, never stored as text
        row = await db.scalar(select(CalendarConnection))
        assert REFRESH.encode() not in row.refresh_token_enc and row.state_sha256 is None

    # The same link cannot be used twice.
    again = await client.get("/api/v1/calendar/google/callback", params={"state": query["state"], "code": "c0de"})
    assert again.status_code == 400 and "not valid" in again.text

    action = await _pack(me)
    assert action["args"]["calendar_to"]["account"] == "o•••@example.com"
    assert "the dates added to your Google Calendar (o•••@example.com)" in action["spoken_summary"]
    assert "nothing goes to anyone else" in action["spoken_summary"]
    assert fake.events == []  # nothing before approval

    ok = await me.approve(action)
    assert ok.status_code == 200 and "added to your Google Calendar" in ok.text, ok.text
    assert fake.events == []  # the worker adds them, not the request

    await Worker(maker).run_once()
    steps = action["args"]["calendar_events"]
    assert len(fake.events) == len(steps) >= 1
    first = fake.events[0]
    assert first["start"] == {"date": steps[0]["date"]} and first["summary"] == steps[0]["summary"]
    assert "Added by SPIDY after you approved it." in first["description"]
    async with maker() as db:
        delivery = await db.scalar(select(Delivery).where(Delivery.channel == "calendar"))
        assert (delivery.status, delivery.dedupe_key) == ("sent", f"calendar:{action['id']}")
        note = await db.scalar(select(Notification).where(Notification.kind == "pack_calendar"))
        assert note.title == "Added to Google Calendar"

    # Even if SPIDY lost its record of the send and the job ran again, Google
    # refuses the same event ids (409), so the calendar gets no duplicates.
    async with maker() as db:
        await db.execute(update(Delivery).values(dedupe_key="calendar:moved-aside"))
        await db.execute(update(Notification).where(Notification.kind == "pack_calendar")
                         .values(dedupe_key="calendar:moved-aside"))
        db.add(DomainEvent(tenant_id=uuid.UUID(me.hid), user_id=row.user_id, aggregate="pending_action",
                           aggregate_id=uuid.UUID(action["id"]), type="renewal_pack.executed", payload={}))
        await db.commit()
    await Worker(maker).run_once()
    assert len(fake.events) == len(steps)
    async with maker() as db:
        statuses = [d.status for d in (await db.scalars(select(Delivery).where(Delivery.channel == "calendar")))]
    assert statuses == ["sent", "sent"]


async def test_inserting_the_same_event_twice_is_harmless() -> None:
    fake = FakeGoogle()
    google.set_transport(httpx.MockTransport(fake))
    events = [{"date": "2027-01-10", "summary": "SPIDY: Renew passport – Omar Haddad", "description": "Why"}]
    assert await google.add_all_day_events("token", "action-1", events) == 1
    assert await google.add_all_day_events("token", "action-1", events) == 1  # 409 counts as done
    assert len(fake.events) == 1 and fake.events[0]["id"] == google.event_id("action-1", 0)
    assert set(fake.events[0]["id"]) <= set("0123456789abcdef")


@pytest.mark.parametrize("fake, code, words", [
    (FakeGoogle(scope="openid email"), 403, "not allowed"),
    (FakeGoogle(refresh=None), 502, "lasting access"),
])
async def test_a_connect_without_calendar_access_connects_nothing(client: AsyncClient, configured, fake, code,
                                                                  words) -> None:
    me = await _owner(client, f"cal-{code}@example.com")
    google.set_transport(httpx.MockTransport(fake))
    started = (await me.send("POST", "/api/v1/me/calendar/google/start")).json()
    state = dict(urllib.parse.parse_qsl(urllib.parse.urlparse(started["url"]).query))["state"]
    page = await client.get("/api/v1/calendar/google/callback", params={"state": state, "code": "c0de"})
    assert page.status_code == code and words in page.text
    assert (await me.get("/api/v1/me/calendar")).json()["connected"] is False


async def test_a_forged_or_late_state_is_refused(client: AsyncClient, maker, configured) -> None:
    me = await _owner(client, "cal2@example.com")
    google.set_transport(httpx.MockTransport(FakeGoogle()))
    started = (await me.send("POST", "/api/v1/me/calendar/google/start")).json()
    state = dict(urllib.parse.parse_qsl(urllib.parse.urlparse(started["url"]).query))["state"]
    user_part = state.split(".", 1)[0]
    forged = await client.get("/api/v1/calendar/google/callback", params={"state": f"{user_part}.guess", "code": "x"})
    assert forged.status_code == 400
    # A wrong guess does not cancel the real link (else anyone knowing a user id could block it);
    # the random part is 256 bits, so guessing it is hopeless.
    async with maker() as db:
        assert (await db.scalar(select(CalendarConnection))).state_sha256 is not None
    started = (await me.send("POST", "/api/v1/me/calendar/google/start")).json()
    state = dict(urllib.parse.parse_qsl(urllib.parse.urlparse(started["url"]).query))["state"]
    async with maker() as db:
        await db.execute(update(CalendarConnection).values(state_expires_at=utcnow() - timedelta(minutes=1)))
        await db.commit()
    expired = await client.get("/api/v1/calendar/google/callback", params={"state": state, "code": "x"})
    assert expired.status_code == 410 and "expired" in expired.text
    garbage = await client.get("/api/v1/calendar/google/callback", params={"state": "nonsense", "code": "x"})
    assert garbage.status_code == 400
    refused = await client.get("/api/v1/calendar/google/callback", params={"error": "access_denied"})
    assert refused.status_code == 400 and "Nothing changed" in refused.text


async def test_access_removed_at_google_asks_the_person_to_reconnect(client: AsyncClient, maker,
                                                                    configured) -> None:
    me = await _owner(client, "cal3@example.com")
    fake = FakeGoogle(refresh_error="invalid_grant")
    await _connect(me, fake)
    action = await _pack(me)
    assert (await me.approve(action)).status_code == 200
    await Worker(maker).run_once()
    async with maker() as db:
        delivery = await db.scalar(select(Delivery).where(Delivery.channel == "calendar"))
        assert delivery.status == "failed" and "removed or has expired" in delivery.detail
        assert (await db.scalar(select(CalendarConnection))).status == "needs_reconnect"
        note = await db.scalar(select(Notification).where(Notification.kind == "pack_calendar"))
        assert note.title == "Not added to Google Calendar" and note.severity == "high"
    assert (await me.get("/api/v1/me/calendar")).json()["status"] == "needs_reconnect"
    assert "calendar_to" not in (await _pack(me))["args"]  # not offered until reconnected


async def test_disconnecting_revokes_at_google_and_stops_the_dates(client: AsyncClient, maker, configured) -> None:
    me = await _owner(client, "cal4@example.com")
    fake = FakeGoogle()
    await _connect(me, fake)
    action = await _pack(me)
    assert (await me.approve(action)).status_code == 200
    gone = await me.send("DELETE", "/api/v1/me/calendar")
    assert gone.json()["connected"] is False and fake.revoked == [REFRESH]
    await Worker(maker).run_once()
    assert fake.events == []
    async with maker() as db:
        delivery = await db.scalar(select(Delivery).where(Delivery.channel == "calendar"))
        assert delivery.status == "skipped" and "disconnected" in delivery.detail


async def test_email_and_calendar_together_in_one_approval(client: AsyncClient, maker, configured) -> None:
    import re

    from app.providers.email import MockSender, set_email_sender

    mailbox = MockSender()
    set_email_sender(mailbox)
    me = await _owner(client, "cal5@example.com")
    await me.send("PUT", "/api/v1/me/delivery/email", {"address": "omar@example.com"})
    code = re.search(r"code is (\d{6})", mailbox.outbox[-1].text).group(1)
    await me.send("POST", "/api/v1/me/delivery/email/verify", {"code": code})
    fake = FakeGoogle()
    await _connect(me, fake)
    action = await _pack(me)
    assert {"email_to", "calendar_to"} <= set(action["args"])
    assert (await me.approve(action)).status_code == 200
    stats = await Worker(maker).run_once()
    assert stats["failed"] == 0, stats
    assert len(mailbox.outbox) == 2 and len(fake.events) == len(action["args"]["calendar_events"])
    async with maker() as db:
        rows = {d.channel: d.status for d in (await db.scalars(select(Delivery))).all()}
    assert rows == {"email": "mock", "calendar": "sent"}


def test_tests_never_reach_google() -> None:
    # The autouse fixture refuses every request; a real call would fail here, not leave the machine.
    import asyncio

    with pytest.raises(google.CalendarError):
        asyncio.run(google.access_token("anything"))
