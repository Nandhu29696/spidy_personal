"""The event bus between the outbox and its subscribers (tracker W78; ADR 0047).

The outbox (`app/core/outbox.py`, ADR 0012) stays the source of truth: an
event is written in the same transaction as the change it records. What
changes is how it reaches its subscribers:

- `outbox` (the default): the worker runs the subscribers itself, in the
  transaction that marks the event dispatched. Nothing else is needed.
- `kafka`: the worker *relays* undispatched events to a Kafka topic and marks
  them dispatched only once Kafka has acknowledged them (`acks=all`, an
  idempotent producer). If Kafka is down nothing is marked and the next tick
  tries again: an event can be sent twice, never lost. The notifications
  service consumes the topic and runs the subscribers; it records each event
  id in `consumed_events` in the same transaction as the jobs it makes, so an
  event delivered twice is acted on once. Its Kafka offset is committed only
  after that transaction commits.

Messages carry what the outbox row carries: ids and the event type, never DC2
values. They are keyed by household, so one household's events stay in order.

`MemoryBus` is an in-process stand-in with the same delivery rules, for tests.
"""

import asyncio
import json
import logging
import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from app.core.config import get_settings

logger = logging.getLogger("spidy.bus")


class BusError(RuntimeError):
    """The bus could not take or give messages; the caller retries later."""


@dataclass(frozen=True)
class Message:
    id: uuid.UUID
    type: str
    tenant_id: uuid.UUID | None
    user_id: uuid.UUID | None
    aggregate: str
    aggregate_id: uuid.UUID | None
    payload: dict
    created_at: str | None

    @classmethod
    def of(cls, event) -> "Message":
        created = event.created_at.isoformat() if isinstance(event.created_at, datetime) else None
        return cls(event.id, event.type, event.tenant_id, event.user_id, event.aggregate, event.aggregate_id,
                   dict(event.payload or {}), created)

    def encode(self) -> bytes:
        def s(value):
            return str(value) if value is not None else None
        return json.dumps({"id": s(self.id), "type": self.type, "tenant_id": s(self.tenant_id),
                           "user_id": s(self.user_id), "aggregate": self.aggregate,
                           "aggregate_id": s(self.aggregate_id), "payload": self.payload,
                           "created_at": self.created_at}, separators=(",", ":")).encode("utf-8")

    @classmethod
    def decode(cls, raw: bytes) -> "Message":
        d = json.loads(raw.decode("utf-8"))

        def u(value):
            return uuid.UUID(value) if value else None
        return cls(uuid.UUID(d["id"]), d["type"], u(d.get("tenant_id")), u(d.get("user_id")), d.get("aggregate", ""),
                   u(d.get("aggregate_id")), d.get("payload") or {}, d.get("created_at"))

    @property
    def key(self) -> bytes:
        return str(self.tenant_id or "none").encode("ascii")


@dataclass(frozen=True)
class Delivery:
    """A message as consumed, with where it came from, for committing or going back."""
    message: Message
    partition: int
    offset: int


class EventBus(Protocol):
    async def publish(self, messages: list[Message]) -> None:
        """Returns once every message is stored by the bus; raises BusError otherwise."""

    async def poll(self, max_records: int, timeout_seconds: float) -> list[Delivery]: ...

    async def commit(self, through: list[Delivery]) -> None:
        """Mark these deliveries (and all before them in their partitions) as done."""

    async def rewind(self, to: Delivery) -> None:
        """Deliver this one again on the next poll (its handling failed)."""

    async def close(self) -> None: ...


class MemoryBus:
    """In-process stand-in for tests: one partition, at-least-once, offsets."""

    def __init__(self) -> None:
        self.log: list[Message] = []
        self.position = 0      # the next offset poll returns
        self.committed = 0     # the next offset after a restart
        self.down = False

    async def publish(self, messages: list[Message]) -> None:
        if self.down:
            raise BusError("bus unavailable")
        self.log.extend(messages)

    async def poll(self, max_records: int, timeout_seconds: float = 0) -> list[Delivery]:
        if self.down:
            raise BusError("bus unavailable")
        out = [Delivery(m, 0, i) for i, m in enumerate(self.log[self.position:self.position + max_records],
                                                       start=self.position)]
        self.position += len(out)
        return out

    async def commit(self, through: list[Delivery]) -> None:
        if through:
            self.committed = max(self.committed, max(d.offset for d in through) + 1)

    async def rewind(self, to: Delivery) -> None:
        self.position = to.offset

    def restart(self) -> None:
        """A consumer restart: delivery resumes at the last committed offset."""
        self.position = self.committed

    async def close(self) -> None:
        return None


class KafkaBus:
    """Kafka through aiokafka. The producer and the consumer start on first use."""

    def __init__(self, bootstrap: str, topic: str, group: str, *, publish_timeout_seconds: float = 20.0) -> None:
        self.bootstrap, self.topic, self.group = bootstrap, topic, group
        # aiokafka keeps retrying a send while the broker is away; without a
        # limit the worker's whole tick (jobs and schedules too) would wait.
        self.publish_timeout = publish_timeout_seconds
        self._unacknowledged: set[asyncio.Future] = set()  # sends that outlived the limit
        self._producer = None
        self._consumer = None

    async def _producer_started(self):
        if self._producer is None:
            from aiokafka import AIOKafkaProducer

            producer = AIOKafkaProducer(bootstrap_servers=self.bootstrap, acks="all", enable_idempotence=True,
                                        request_timeout_ms=15000)
            try:
                await producer.start()
            except Exception as exc:  # noqa: BLE001
                await producer.stop()
                raise BusError(f"Kafka unavailable: {type(exc).__name__}") from None
            self._producer = producer
        return self._producer

    async def publish(self, messages: list[Message]) -> None:
        if not messages:
            return
        # Sends that timed out are still in aiokafka's buffer and go out when the
        # broker is back. Until they are settled, send nothing more: the events
        # stay in the outbox, and an outage does not pile up copies.
        for settled in [f for f in self._unacknowledged if f.done() and not f.cancelled()]:
            settled.exception()  # retrieved, so asyncio does not log it as unseen
        self._unacknowledged = {f for f in self._unacknowledged if not f.done()}
        if self._unacknowledged:
            raise BusError(f"Kafka has not yet acknowledged {len(self._unacknowledged)} earlier events")
        producer = await self._producer_started()
        loop = asyncio.get_running_loop()
        deadline = loop.time() + self.publish_timeout
        futures: list[asyncio.Future] = []
        try:
            for m in messages:
                futures.append(await asyncio.wait_for(producer.send(self.topic, m.encode(), key=m.key),
                                                      timeout=max(deadline - loop.time(), 0.001)))
            # asyncio.wait, not wait_for: a send still waiting is left alone, not cancelled.
            _done, pending = await asyncio.wait(futures, timeout=max(deadline - loop.time(), 0.001))
        except asyncio.TimeoutError:
            pending = {f for f in futures if not f.done()}
        except Exception as exc:  # noqa: BLE001
            raise BusError(f"Kafka did not take the events: {type(exc).__name__}") from None
        if pending or len(futures) < len(messages):
            # They may still arrive later; the outbox sends them again, and the
            # consumer's `consumed_events` makes the second copy a no-op.
            self._unacknowledged = set(pending)
            raise BusError(f"Kafka did not acknowledge within {self.publish_timeout:g}s")
        failed = next((f.exception() for f in futures if f.exception() is not None), None)
        if failed is not None:
            raise BusError(f"Kafka did not take the events: {type(failed).__name__}")

    async def _consumer_started(self):
        if self._consumer is None:
            from aiokafka import AIOKafkaConsumer

            consumer = AIOKafkaConsumer(self.topic, bootstrap_servers=self.bootstrap, group_id=self.group,
                                        enable_auto_commit=False, auto_offset_reset="earliest")
            try:
                await consumer.start()
            except Exception as exc:  # noqa: BLE001
                await consumer.stop()
                raise BusError(f"Kafka unavailable: {type(exc).__name__}") from None
            self._consumer = consumer
        return self._consumer

    async def poll(self, max_records: int, timeout_seconds: float = 1.0) -> list[Delivery]:
        consumer = await self._consumer_started()
        batches = await consumer.getmany(timeout_ms=int(timeout_seconds * 1000), max_records=max_records)
        out = []
        for tp, records in batches.items():
            for r in records:
                try:
                    out.append(Delivery(Message.decode(r.value), tp.partition, r.offset))
                except (ValueError, KeyError):
                    logger.warning("skipping a message that is not a SPIDY event (partition %s offset %s)",
                                   tp.partition, r.offset)
        return out

    async def commit(self, through: list[Delivery]) -> None:
        if not through or self._consumer is None:
            return
        from aiokafka import TopicPartition
        from aiokafka.structs import OffsetAndMetadata

        last: dict[int, int] = {}
        for d in through:
            last[d.partition] = max(last.get(d.partition, -1), d.offset)
        await self._consumer.commit({TopicPartition(self.topic, p): OffsetAndMetadata(o + 1, "")
                                     for p, o in last.items()})

    async def rewind(self, to: Delivery) -> None:
        if self._consumer is not None:
            from aiokafka import TopicPartition

            self._consumer.seek(TopicPartition(self.topic, to.partition), to.offset)

    async def close(self) -> None:
        for client in (self._producer, self._consumer):
            if client is not None:
                await client.stop()
        self._producer = self._consumer = None


_override: EventBus | None = None
_overridden = False
_kafka: KafkaBus | None = None


def set_bus(bus: EventBus | None) -> None:
    """Tests pick the bus directly; None means the outbox mode."""
    global _override, _overridden
    _override, _overridden = bus, True


def reset_bus() -> None:
    global _override, _overridden
    _override, _overridden = None, False


def get_bus() -> EventBus | None:
    """The configured bus, or None in the default outbox mode."""
    global _kafka
    if _overridden:
        return _override
    settings = get_settings()
    if settings.event_bus != "kafka":
        return None
    if _kafka is None:
        _kafka = KafkaBus(settings.kafka_bootstrap, settings.kafka_topic, settings.kafka_group)
    return _kafka
