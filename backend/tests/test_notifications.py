"""The notification feed behind Screen 16 (§19.19; ADR 0015). Synthetic data only.

Paging with a cursor, the unread count over the whole feed, the structured
subject the app words in English or Arabic, and "Mark all as read"."""

import uuid

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.time import utcnow
from app.db.models.jobs import Notification
from app.worker.runner import Worker
from tests.test_api_contract import send
from tests.test_household import _owner
from tests.test_worker import _make_due


@pytest.fixture
def maker(db_session):
    return async_sessionmaker(bind=db_session.bind, expire_on_commit=False, class_=AsyncSession)


async def _scanned(client: AsyncClient, maker, email: str):
    me = await _owner(client, email)
    await _make_due(maker, me.hid)
    await Worker(maker).run_once()
    return me


async def test_the_feed_pages_with_a_cursor_and_counts_all_unread(client: AsyncClient, maker) -> None:
    me = await _scanned(client, maker, "nf1@example.com")
    # Extra rows created at the same instant: the cursor must break the tie on id.
    async with maker() as db:
        owner = (await db.get(Notification, uuid.UUID((await me.get(me.h("/notifications"))).json()["items"][0]["id"]))).user_id
        same = utcnow()
        for k in range(5):
            db.add(Notification(tenant_id=uuid.UUID(me.hid), user_id=owner, kind="system_note", severity="info",
                                title="Synthetic note", body=f"Synthetic note {k}", dedupe_key=f"test:{k}", created_at=same))
        await db.commit()

    whole = (await me.get(me.h("/notifications"))).json()
    assert whole["next_cursor"] is None
    total = len(whole["items"])
    assert total >= 7 and whole["unread"] == total

    seen, cursor, pages = [], None, 0
    while True:
        params = {"limit": "2", **({"cursor": cursor} if cursor else {})}
        page = (await me.get(me.h("/notifications"), **params)).json()
        assert page["unread"] == total  # the whole feed, not the page
        seen += [n["id"] for n in page["items"]]
        pages += 1
        cursor = page["next_cursor"]
        if not cursor:
            break
    assert seen == [n["id"] for n in whole["items"]]  # same order, nothing twice, nothing missed
    assert pages == -(-total // 2)

    bad = await me.get(me.h("/notifications"), cursor="not-a-cursor")
    assert bad.status_code == 422 and bad.json()["code"] == "validation_failed"


async def test_a_cursor_from_another_household_is_refused(client: AsyncClient, maker) -> None:
    me = await _scanned(client, maker, "nf2@example.com")
    other = await _scanned(client, maker, "nf3@example.com")
    theirs = (await other.get(other.h("/notifications"), limit="1")).json()["next_cursor"]
    assert theirs
    assert (await me.get(me.h("/notifications"), cursor=theirs)).status_code == 422


async def test_document_reminders_carry_a_structured_subject(client: AsyncClient, maker) -> None:
    me = await _scanned(client, maker, "nf4@example.com")
    overview = (await me.get("/api/v1/compliance/overview")).json()
    docs = {(m["id"], d["doc_type"]): d for m in overview["members"] for d in m["documents"]}
    feed = (await me.get(me.h("/notifications"))).json()["items"]
    # Today's summary (ADR 0064) has no document subject; every other item is a document reminder.
    [summary] = [n for n in feed if n["kind"] == "daily_summary"]
    assert summary["category"] == "system" and summary["subject"] is None
    items = [n for n in feed if n["kind"] != "daily_summary"]
    assert items
    for n in items:
        assert n["category"] == "documents"
        s = n["subject"]
        doc = docs[(s["member_id"], s["doc_type"])]
        assert s["expiry_date"] == doc["expiry_date"] and s["status"] == doc["status"]
        assert n["kind"] == ("document_expired" if s["status"] == "expired" else "renewal_due")
        assert "number" not in s  # never a document number (DC2)


async def test_mark_all_read_is_signed_and_stays_in_the_household(client: AsyncClient, maker) -> None:
    me = await _scanned(client, maker, "nf5@example.com")
    other = await _scanned(client, maker, "nf6@example.com")
    path = me.h("/notifications/read-all")

    assert (await client.post(path, headers=me.auth)).status_code == 401  # unsigned
    assert (await send(other, "POST", path)).status_code == 404  # not their household

    before = (await me.get(me.h("/notifications"))).json()["unread"]
    done = await send(me, "POST", path)
    assert done.status_code == 200 and done.json() == {"marked": before, "unread": 0}
    feed = (await me.get(me.h("/notifications"))).json()
    assert feed["unread"] == 0 and all(n["read"] for n in feed["items"])
    assert (await me.get(me.h("/notifications"), unread_only="true")).json()["items"] == []
    again = await send(me, "POST", path)
    assert again.json() == {"marked": 0, "unread": 0}

    theirs = (await other.get(other.h("/notifications"))).json()
    assert theirs["unread"] == len(theirs["items"]) > 0  # untouched
