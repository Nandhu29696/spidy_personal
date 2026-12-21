"""Jobs, schedules, the outbox and notifications (ADR 0012). Synthetic data only.

Roadmap bar (§24.4): "a job survives a worker restart; an expiry scan produces
exactly one notification per due item"."""

import uuid
from datetime import datetime, timedelta, timezone

import jwt
import pytest
from httpx import AsyncClient
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.time import as_aware_utc, utcnow
from app.db.models.idempotency import IdempotencyKey
from app.db.models.jobs import DomainEvent, Job, Notification, Schedule
from app.worker.cron import next_run
from app.worker.runner import Worker, enqueue
from tests.test_api_contract import send
from tests.test_household import _owner

DUE = {"due", "urgent", "expired"}


@pytest.fixture
def maker(db_session):
    return async_sessionmaker(bind=db_session.bind, expire_on_commit=False, class_=AsyncSession)


async def _due_items(me) -> int:
    overview = (await me.get("/api/v1/compliance/overview")).json()
    return sum(1 for m in overview["members"] for d in m["documents"] if d["status"] in DUE)


async def _make_due(maker, hid: str) -> None:
    async with maker() as db:
        await db.execute(update(Schedule).where(Schedule.tenant_id == uuid.UUID(hid))
                         .values(next_run_at=utcnow() - timedelta(minutes=1)))
        await db.commit()


async def _count(maker, model, *where) -> int:
    async with maker() as db:
        return await db.scalar(select(func.count()).select_from(model).where(*where))


def test_daily_schedule_times() -> None:
    after = datetime(2026, 12, 10, 2, 0, tzinfo=timezone.utc)  # 06:00 in Dubai
    assert next_run("0 7 * * *", "Asia/Dubai", after) == datetime(2026, 12, 10, 3, 0, tzinfo=timezone.utc)
    assert next_run("0 7 * * *", "Asia/Dubai", datetime(2026, 12, 10, 3, 0, tzinfo=timezone.utc)) == \
        datetime(2026, 12, 11, 3, 0, tzinfo=timezone.utc)
    with pytest.raises(ValueError):
        next_run("*/5 * * * *", "Asia/Dubai", after)  # only daily schedules
    with pytest.raises(ValueError):
        next_run("0 7 * * *", "Europe/Paris", after)


async def test_a_new_household_gets_a_daily_expiry_scan(client: AsyncClient, maker) -> None:
    me = await _owner(client, "wk1@example.com")
    async with maker() as db:
        rows = (await db.scalars(select(Schedule).where(Schedule.tenant_id == uuid.UUID(me.hid)))).all()
    assert [(s.kind, s.cron, s.timezone) for s in rows] == [("expiry_scan", "0 7 * * *", "Asia/Dubai")]
    local = as_aware_utc(rows[0].next_run_at).astimezone(timezone(timedelta(hours=4)))
    assert (local.hour, local.minute) == (7, 0)


async def test_expiry_scan_notifies_exactly_once_per_due_item(client: AsyncClient, maker) -> None:
    me = await _owner(client, "wk2@example.com")
    expected = await _due_items(me)
    assert expected > 0  # the synthetic family has an expired passport and more

    await _make_due(maker, me.hid)
    stats = await Worker(maker).run_once()
    assert stats["scheduled"] == 1 and stats["done"] == 1
    feed = (await me.get(me.h("/notifications"))).json()
    # One per due item, plus today's summary (ADR 0064), once a day.
    assert len(feed["items"]) == expected + 1 and feed["unread"] == expected + 1
    assert {n["kind"] for n in feed["items"]} <= {"renewal_due", "document_expired", "daily_summary"}
    assert sum(n["kind"] == "daily_summary" for n in feed["items"]) == 1
    assert not any("DEMO-" in n["body"] for n in feed["items"])  # never a document number (DC2)

    # Run again (schedule due again, and a document change through the outbox): nothing new.
    await _make_due(maker, me.hid)
    doc = (await me.get(me.h("/documents"))).json()[0]
    assert (await send(me, "PATCH", me.h(f"/documents/{doc['id']}"), {"number": "SYN-0001"})).status_code == 200
    stats = await Worker(maker).run_once()
    assert stats["done"] >= 1 and stats["failed"] == 0
    assert len((await me.get(me.h("/notifications"))).json()["items"]) == expected + 1

    # The scan is in the activity log as a Watcher step.
    steps = (await me.get("/api/v1/compliance/activity")).json()
    assert any(s["agent"] == "watcher" and s["kind"] == "scanned" for s in steps)


async def test_document_save_writes_its_event_in_the_same_transaction(client: AsyncClient, maker) -> None:
    me = await _owner(client, "wk3@example.com")
    member = (await me.get(me.h("/members"))).json()[0]
    saved = await send(me, "POST", "/api/v1/compliance/documents", {
        "member_id": member["id"], "doc_type": "passport", "number": "SYN-P-1", "expiry_date": "2027-03-01"})
    assert saved.status_code == 200
    refused = await send(me, "POST", "/api/v1/compliance/documents", {
        "member_id": member["id"], "doc_type": "not_a_type", "expiry_date": "2027-03-01"})
    assert refused.status_code == 422

    async with maker() as db:
        events = (await db.scalars(select(DomainEvent).where(DomainEvent.tenant_id == uuid.UUID(me.hid)))).all()
    assert len(events) == 1  # the refused save left no event
    event = events[0]
    assert event.type == "document.saved" and str(event.aggregate_id) == saved.json()["document_id"]
    assert event.dispatched_at is None and "SYN-P-1" not in str(event.payload)

    # A second save before the worker runs: two events, one coalesced re-scan.
    doc = (await me.get(me.h("/documents"))).json()[0]
    await send(me, "PATCH", me.h(f"/documents/{doc['id']}"), {"number": "SYN-P-2"})
    stats = await Worker(maker).run_once()
    assert stats["dispatched"] == 2 and stats["done"] == 1
    async with maker() as db:
        jobs = (await db.scalars(select(Job).where(Job.tenant_id == uuid.UUID(me.hid)))).all()
        assert [(j.kind, j.status, j.payload["trigger"]) for j in jobs] == [("expiry_scan", "done", "document.saved")]
        assert await db.scalar(select(func.count()).select_from(DomainEvent)
                               .where(DomainEvent.dispatched_at.is_(None))) == 0


async def test_a_job_survives_a_worker_restart(maker) -> None:
    async with maker() as db:
        job = await enqueue(db, kind="idempotency_sweep", tenant_id=None, payload={}, now=utcnow())
        await db.commit()
    now = utcnow()
    first = Worker(maker, worker_id="worker-a", clock=lambda: now)
    assert await first.claim() == job.id  # ...and worker A dies here, before running it

    second = Worker(maker, worker_id="worker-b", clock=lambda: now + timedelta(minutes=1))
    assert await second.claim() is None  # the lease still holds

    later = Worker(maker, worker_id="worker-b", clock=lambda: now + timedelta(minutes=6))
    assert (await later.run_once())["done"] == 1  # lease ran out: claimed again and finished
    async with maker() as db:
        done = await db.get(Job, job.id)
    assert done.status == "done" and done.attempts == 2 and done.locked_by is None


async def test_a_failing_job_is_retried_with_back_off_then_marked_failed(maker) -> None:
    now = utcnow()
    async with maker() as db:
        job = Job(kind="no_such_kind", payload={}, status="queued", run_after=now, max_attempts=2)
        db.add(job)
        await db.commit()
    assert (await Worker(maker, clock=lambda: now).run_once())["retried"] == 1
    async with maker() as db:
        row = await db.get(Job, job.id)
        assert row.status == "queued" and "no handler" in row.last_error
        assert as_aware_utc(row.run_after) >= now + timedelta(seconds=30)
    assert (await Worker(maker, clock=lambda: now + timedelta(seconds=5)).run_once())["retried"] == 0  # backing off
    assert (await Worker(maker, clock=lambda: now + timedelta(seconds=31)).run_once())["failed"] == 1
    async with maker() as db:
        assert (await db.get(Job, job.id)).status == "failed"


async def test_failed_handler_writes_nothing(client: AsyncClient, maker, monkeypatch) -> None:
    me = await _owner(client, "wk4@example.com")
    from app.worker import handlers

    async def half_then_crash(db, job, now):
        await handlers.expiry_scan(db, job, now)  # adds notifications to the transaction...
        raise RuntimeError("crash before commit")

    monkeypatch.setitem(handlers.HANDLERS, "expiry_scan", half_then_crash)
    await _make_due(maker, me.hid)
    assert (await Worker(maker).run_once())["retried"] == 1
    assert await _count(maker, Notification, Notification.tenant_id == uuid.UUID(me.hid)) == 0  # ...rolled back


async def test_idempotency_sweep_removes_expired_keys(client: AsyncClient, maker) -> None:
    me = await _owner(client, "wk5@example.com")
    user_id = uuid.UUID(jwt.decode(me.token, options={"verify_signature": False})["sub"])
    now = utcnow()
    async with maker() as db:
        for expires in (now - timedelta(hours=1), now + timedelta(hours=1)):
            db.add(IdempotencyKey(user_id=user_id, key=uuid.uuid4(), method="POST", path="/x",
                                  request_hash="0" * 64, expires_at=expires))
        await enqueue(db, kind="idempotency_sweep", tenant_id=None, payload={}, now=now)
        await db.commit()
    assert (await Worker(maker).run_once())["done"] >= 1
    assert await _count(maker, IdempotencyKey, IdempotencyKey.user_id == user_id) == 1


async def test_notifications_are_private_and_can_be_marked_read(client: AsyncClient, maker) -> None:
    me = await _owner(client, "wk6@example.com")
    other = await _owner(client, "wk7@example.com")
    await _make_due(maker, me.hid)
    await Worker(maker).run_once()
    first = (await me.get(me.h("/notifications"))).json()["items"][0]

    assert (await other.get(me.h("/notifications"))).status_code == 404
    assert (await send(other, "POST", f"/api/v1/notifications/{first['id']}/read")).status_code == 404
    unsigned = await client.post(f"/api/v1/notifications/{first['id']}/read", headers=me.auth)
    assert unsigned.status_code == 401

    read = await send(me, "POST", f"/api/v1/notifications/{first['id']}/read")
    assert read.status_code == 200 and read.json()["read"] is True
    feed = (await me.get(me.h("/notifications"), unread_only="true")).json()
    assert first["id"] not in {n["id"] for n in feed["items"]}
