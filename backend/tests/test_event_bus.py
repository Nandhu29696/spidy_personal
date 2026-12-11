"""The event bus between the outbox and the notifications service (tracker W78, W79; ADR 0047).

Most tests use `MemoryBus`, which keeps Kafka's delivery rules (at least once,
offsets committed by the consumer). The last test runs against a real Kafka
broker and is skipped unless SPIDY_TEST_KAFKA_BOOTSTRAP names one.
"""

import asyncio
import os
import uuid

import pytest
from httpx import AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core import bus as bus_module
from app.core.bus import BusError, KafkaBus, MemoryBus, Message, get_bus, reset_bus
from app.core.config import get_settings
from app.db.models.jobs import ConsumedEvent, DomainEvent, Job
from app.services.notifications import NotificationsService
from app.worker import runner
from app.worker.runner import Worker
from tests.test_api_contract import send
from tests.test_household import _owner


@pytest.fixture
def maker(db_session):
    return async_sessionmaker(bind=db_session.bind, expire_on_commit=False, class_=AsyncSession)


async def _two_saves(client: AsyncClient, email: str):
    """A household with two document saves in its outbox; the number is synthetic."""
    me = await _owner(client, email)
    member = (await me.get(me.h("/members"))).json()[0]
    saved = await send(me, "POST", "/api/v1/compliance/documents", {
        "member_id": member["id"], "doc_type": "passport", "number": "SYN-BUS-1", "expiry_date": "2027-03-01"})
    assert saved.status_code == 200
    await send(me, "PATCH", me.h(f"/documents/{saved.json()['document_id']}"), {"number": "SYN-BUS-2"})
    return me, uuid.UUID(me.hid)


async def _jobs(maker, hid: uuid.UUID) -> list[tuple[str, str, str]]:
    async with maker() as db:
        jobs = (await db.scalars(select(Job).where(Job.tenant_id == hid, Job.kind == "expiry_scan"))).all()
    return sorted((j.kind, j.status, j.payload.get("trigger", "")) for j in jobs)


async def _undispatched(maker, hid: uuid.UUID) -> int:
    async with maker() as db:
        return await db.scalar(select(func.count()).select_from(DomainEvent)
                               .where(DomainEvent.tenant_id == hid, DomainEvent.dispatched_at.is_(None)))


def test_a_message_round_trips_and_is_keyed_by_household() -> None:
    tenant, user, doc = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    message = Message(uuid.uuid4(), "document.saved", tenant, user, "document", doc, {"doc_type": "passport"},
                      "2026-12-11T10:00:00+00:00")
    assert Message.decode(message.encode()) == message
    assert message.key == str(tenant).encode()
    assert Message(uuid.uuid4(), "x", None, None, "", None, {}, None).key == b"none"


def test_the_default_is_the_outbox_and_kafka_is_chosen_by_setting(monkeypatch) -> None:
    reset_bus()  # what the app does, not the tests' pin
    monkeypatch.setattr(bus_module, "_kafka", None)
    settings = get_settings()
    monkeypatch.setattr(settings, "event_bus", "outbox")
    assert get_bus() is None
    monkeypatch.setattr(settings, "event_bus", "kafka")
    chosen = get_bus()
    assert isinstance(chosen, KafkaBus) and chosen.topic == settings.kafka_topic  # nothing connects until used
    assert get_bus() is chosen


async def test_the_worker_relays_and_the_service_acts(client: AsyncClient, maker) -> None:
    me, hid = await _two_saves(client, "bus1@example.com")
    bus = MemoryBus()

    stats = await Worker(maker, bus=bus).run_once()
    ours = [m for m in bus.log if m.tenant_id == hid]
    assert [m.type for m in ours] == ["document.saved", "document.saved"]
    assert "SYN-BUS" not in str([m.encode() for m in ours])  # ids and types only, never the number
    assert stats["dispatched"] >= 2 and await _undispatched(maker, hid) == 0
    assert await _jobs(maker, hid) == []  # the worker relayed; it ran no subscriber

    handled = await NotificationsService(maker, bus).run_once()
    assert handled["handled"] == len(bus.log) and handled["failed"] == 0
    assert bus.committed == len(bus.log)
    assert await _jobs(maker, hid) == [("expiry_scan", "queued", "document.saved")]  # two events, one coalesced scan

    assert (await Worker(maker, bus=bus).run_once())["done"] >= 1
    assert await _jobs(maker, hid) == [("expiry_scan", "done", "document.saved")]
    async with maker() as db:
        consumed = (await db.scalars(select(ConsumedEvent.event_id))).all()
    assert {m.id for m in ours} <= set(consumed)


async def test_a_message_delivered_twice_is_acted_on_once(client: AsyncClient, maker) -> None:
    me, hid = await _two_saves(client, "bus2@example.com")
    bus = MemoryBus()
    await Worker(maker, bus=bus).run_once()
    service = NotificationsService(maker, bus)
    await service.run_once()
    async with maker() as db:
        await db.execute(Job.__table__.delete().where(Job.tenant_id == hid))  # as if the scan had run and gone
        await db.commit()

    # The consumer dies after its transaction, before Kafka has the offset ...
    bus.committed = 0
    bus.restart()
    # ... and the relay sends one event again (it died before marking it dispatched).
    await bus.publish([m for m in bus.log if m.tenant_id == hid][:1])

    again = await service.run_once()
    assert again["handled"] == 0 and again["duplicates"] == len(bus.log)
    assert await _jobs(maker, hid) == []  # nothing queued a second time


async def test_while_the_bus_is_down_events_wait_in_the_outbox(client: AsyncClient, maker) -> None:
    me, hid = await _two_saves(client, "bus3@example.com")
    bus = MemoryBus()
    bus.down = True
    assert (await Worker(maker, bus=bus).run_once())["dispatched"] == 0
    assert await _undispatched(maker, hid) == 2 and bus.log == []
    with pytest.raises(BusError):
        await NotificationsService(maker, bus).run_once()

    bus.down = False
    await Worker(maker, bus=bus).run_once()
    assert await _undispatched(maker, hid) == 0 and len([m for m in bus.log if m.tenant_id == hid]) == 2


async def test_a_failure_writes_nothing_and_the_message_comes_again(client: AsyncClient, maker, monkeypatch) -> None:
    me, hid = await _two_saves(client, "bus4@example.com")
    bus = MemoryBus()
    await Worker(maker, bus=bus).run_once()
    real = runner.SUBSCRIBERS["document.saved"]
    calls = {"n": 0}

    async def flaky(db, event, now):
        calls["n"] += 1
        await real(db, event, now)
        if calls["n"] == 1:
            raise RuntimeError("database went away")

    monkeypatch.setitem(runner.SUBSCRIBERS, "document.saved", flaky)
    service = NotificationsService(maker, bus)
    first = await service.run_once()
    assert first["failed"] == 1 and first["handled"] == 0
    assert bus.committed == 0 and bus.position == 0  # back to the failed message
    assert await _jobs(maker, hid) == []
    async with maker() as db:
        assert await db.scalar(select(func.count()).select_from(ConsumedEvent)) == 0

    second = await service.run_once()
    assert second["failed"] == 0 and second["handled"] == len(bus.log)
    assert await _jobs(maker, hid) == [("expiry_scan", "queued", "document.saved")]


async def test_a_kafka_send_that_never_ends_is_given_up(monkeypatch) -> None:
    """Found running against a stopped broker: aiokafka retries forever, so the
    relay sets a limit and the worker's tick goes on."""
    class Stuck:
        async def send(self, *args, **kwargs):
            return asyncio.get_running_loop().create_future()  # never acknowledged

    kafka = KafkaBus("localhost:1", "t", "g", publish_timeout_seconds=0.05)

    async def started():
        return Stuck()

    monkeypatch.setattr(kafka, "_producer_started", started)
    message = Message(uuid.uuid4(), "document.saved", uuid.uuid4(), None, "document", None, {}, None)
    with pytest.raises(BusError, match="did not acknowledge"):
        await kafka.publish([message])
    # While that send is unsettled nothing more is sent, so an outage piles up no copies.
    with pytest.raises(BusError, match="not yet acknowledged 1 earlier"):
        await kafka.publish([message])
    for future in kafka._unacknowledged:
        future.set_result(None)  # the broker came back and took it
    sent = []

    class Quick:
        async def send(self, topic, value, key):
            sent.append(value)
            done = asyncio.get_running_loop().create_future()
            done.set_result(None)
            return done

    async def quick():
        return Quick()

    monkeypatch.setattr(kafka, "_producer_started", quick)
    await kafka.publish([message])
    assert sent == [message.encode()]


async def test_outbox_mode_is_unchanged(client: AsyncClient, maker) -> None:
    me, hid = await _two_saves(client, "bus5@example.com")
    stats = await Worker(maker).run_once()  # no bus: the worker runs the subscribers
    assert stats["dispatched"] >= 2 and await _undispatched(maker, hid) == 0
    assert await _jobs(maker, hid) == [("expiry_scan", "done", "document.saved")]
    async with maker() as db:
        assert await db.scalar(select(func.count()).select_from(ConsumedEvent)) == 0


KAFKA = os.environ.get("SPIDY_TEST_KAFKA_BOOTSTRAP", "")


@pytest.mark.skipif(not KAFKA, reason="set SPIDY_TEST_KAFKA_BOOTSTRAP to a local Kafka broker to run")
async def test_through_a_real_kafka_broker(client: AsyncClient, maker) -> None:
    me, hid = await _two_saves(client, "bus6@example.com")
    run = uuid.uuid4().hex[:8]
    topic, group = f"spidy-test-{run}", f"spidy-test-{run}"  # a topic of its own, so nothing else is read
    relay = KafkaBus(KAFKA, topic, group)
    consumer = KafkaBus(KAFKA, topic, group)
    try:
        await Worker(maker, bus=relay).run_once()
        assert await _undispatched(maker, hid) == 0
        service = NotificationsService(maker, consumer)
        handled = 0
        for _ in range(30):  # joining the group takes a few seconds
            handled += (await service.run_once(timeout_seconds=1.0))["handled"]
            if handled >= 2:
                break
        assert handled >= 2
        assert await _jobs(maker, hid) == [("expiry_scan", "queued", "document.saved")]
    finally:
        await relay.close()
        await consumer.close()

    # A new consumer in the same group starts after the committed offsets.
    later = KafkaBus(KAFKA, topic, group)
    try:
        seen = []
        for _ in range(8):
            seen += await later.poll(100, 1.0)
            await asyncio.sleep(0)
        assert seen == []
    finally:
        await later.close()
