"""The live notification feed, `GET /notifications/stream` (§14.10, §19.19;
ADR 0018). Synthetic data only.

The stream opens with the unread count, sends each new notification once
(oldest first) and the count whenever it changes, resumes after a
`Last-Event-ID`, and never shows another account's household."""

import asyncio
import uuid

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.time import utcnow
from app.db.models.jobs import Notification
from app.notifications import router as notif_router
from tests.test_notifications import _scanned
from tests.test_run_stream import _events

STREAM = "/api/v1/notifications/stream"


@pytest.fixture
def maker(db_session):
    return async_sessionmaker(bind=db_session.bind, expire_on_commit=False, class_=AsyncSession)


@pytest.fixture
def short(monkeypatch):
    def set_limits(seconds: float) -> None:
        monkeypatch.setattr(notif_router, "STREAM_MAX_SECONDS", seconds)
        monkeypatch.setattr(notif_router, "STREAM_POLL_SECONDS", 0.05)
    return set_limits


async def _notes(maker, hid: str, user_id: uuid.UUID, *tags: str) -> list[str]:
    """Synthetic notes, committed together at one instant (ties broken on id)."""
    async with maker() as db:
        made = [Notification(tenant_id=uuid.UUID(hid), user_id=user_id, kind="system_note", severity="info",
                             title="Synthetic note", body=f"Synthetic note {tag}", dedupe_key=f"test:{tag}",
                             created_at=utcnow()) for tag in tags]
        at = made[0].created_at
        for n in made:
            n.created_at = at
        db.add_all(made)
        await db.commit()
        return [str(n.id) for n in sorted(made, key=lambda n: n.id)]


async def _user_of(maker, me) -> uuid.UUID:
    first = (await me.get(me.h("/notifications"))).json()["items"][0]["id"]
    async with maker() as db:
        return (await db.get(Notification, uuid.UUID(first))).user_id


async def test_the_stream_opens_with_the_unread_count_and_ends(client: AsyncClient, maker, short) -> None:
    short(0.3)
    me = await _scanned(client, maker, "ns1@example.com")
    unread = (await me.get(me.h("/notifications"))).json()["unread"]
    assert unread > 0

    resp = await me.get(STREAM)
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("text/event-stream")
    assert resp.headers["cache-control"] == "no-store"
    assert resp.text.startswith("retry: ")
    events = _events(resp.text)
    assert events[0] == ("unread", {"household_id": me.hid, "unread": unread})
    assert [e for e, _ in events] == ["unread", "end"]  # nothing old is replayed without Last-Event-ID
    assert events[-1][1] == {"reason": "timeout"}

    named = _events((await me.get(STREAM, household_id=me.hid)).text)
    assert named[0][1]["unread"] == unread


async def test_new_notifications_and_reads_arrive_live(client: AsyncClient, maker, short) -> None:
    short(1.2)
    me = await _scanned(client, maker, "ns2@example.com")
    owner = await _user_of(maker, me)
    before = (await me.get(me.h("/notifications"))).json()["unread"]

    async def meanwhile() -> list[str]:
        await asyncio.sleep(0.25)
        made = await _notes(maker, me.hid, owner, "live-1", "live-2")
        await asyncio.sleep(0.3)
        assert (await me.send("POST", me.h("/notifications/read-all"))).status_code == 200
        return made

    resp, made = await asyncio.gather(me.get(STREAM), meanwhile())
    events = _events(resp.text)
    live = [d for e, d in events if e == "notification"]
    assert [d["id"] for d in live] == made  # each once, oldest first
    assert all(d["household_id"] == me.hid and d["category"] == "system" and not d["read"] for d in live)
    counts = [d["unread"] for e, d in events if e == "unread"]
    assert counts == [before, before + 2, 0]
    assert f"id: {made[0]}" in resp.text  # the event id is the notification id, for Last-Event-ID


async def test_the_stream_resumes_after_the_last_event_id(client: AsyncClient, maker, short) -> None:
    short(0.2)
    me = await _scanned(client, maker, "ns3@example.com")
    owner = await _user_of(maker, me)
    for k in range(3):
        await _notes(maker, me.hid, owner, f"resume-{k}")
    newest = [n["id"] for n in (await me.get(me.h("/notifications"))).json()["items"]]

    resp = await client.get(STREAM, headers={**me.auth, "Last-Event-ID": newest[2]})
    replayed = [d["id"] for e, d in _events(resp.text) if e == "notification"]
    assert replayed == [newest[1], newest[0]]

    unknown = await client.get(STREAM, headers={**me.auth, "Last-Event-ID": str(uuid.uuid4())})
    kinds = [e for e, _ in _events(unknown.text)]
    assert kinds[0] == "reset" and "notification" not in kinds


async def test_the_stream_never_shows_another_household(client: AsyncClient, maker, short) -> None:
    short(0.8)
    me = await _scanned(client, maker, "ns4@example.com")
    other = await _scanned(client, maker, "ns5@example.com")
    owner = await _user_of(maker, me)

    assert (await client.get(STREAM)).status_code == 401
    refused = await other.get(STREAM, household_id=me.hid)
    assert refused.status_code == 404 and refused.json()["code"] == "tenant_forbidden"  # as the list
    assert (await other.get(STREAM, household_id=str(uuid.uuid4()))).status_code == 404

    mine = (await me.get(me.h("/notifications"))).json()["items"]
    resp = await client.get(STREAM, headers={**other.auth, "Last-Event-ID": mine[1]["id"]})
    assert "notification" not in [e for e, _ in _events(resp.text)]  # my id resumes nothing for them

    async def meanwhile() -> None:
        await asyncio.sleep(0.2)
        await _notes(maker, me.hid, owner, "private")

    theirs, _ = await asyncio.gather(other.get(STREAM), meanwhile())
    events = _events(theirs.text)
    assert "notification" not in [e for e, _ in events]
    assert {d["household_id"] for e, d in events if e == "unread"} == {other.hid}
