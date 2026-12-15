"""The notifications service: the consumer side of the event bus (tracker W79; ADR 0047).

`python -m app.services.notifications` runs it as its own process. It needs
SPIDY_EVENT_BUS=kafka; in the default outbox mode the worker runs the
subscribers itself and this service has nothing to do.

For each message: in one transaction it records the event id in
`consumed_events` and runs the event's subscriber (`SUBSCRIBERS`, the same
functions the worker runs in outbox mode), which queue jobs for the worker.
Only after that commits is the Kafka offset committed. So:

- a crash before the commit: Kafka delivers the message again, nothing was
  written, it is handled then;
- a crash after the commit but before the offset: Kafka delivers it again,
  the `consumed_events` row is there, it is skipped;
- a failure while handling: the transaction rolls back, the consumer goes
  back to that message and tries it again next poll.

It runs as the worker (`app.worker`, and the worker role when
SPIDY_WORKER_DATABASE_URL is set), because it writes `jobs`.
"""

import asyncio
import logging
import signal
from collections.abc import Callable
from datetime import datetime

from sqlalchemy.exc import IntegrityError

from app.core.bus import Delivery, EventBus, Message
from app.core.config import check_data_key, check_deployment, get_settings
from app.core.safe_errors import describe, install_safe_logging
from app.core.time import utcnow
from app.db.models.jobs import ConsumedEvent
from app.db.tenancy import set_context
from app.worker.runner import SUBSCRIBERS, SessionFactory

logger = logging.getLogger("spidy.notifications")

CONSUMER = "notifications"
BATCH = 100


class NotificationsService:
    def __init__(self, session_factory: SessionFactory, bus: EventBus, *, name: str = CONSUMER,
                 clock: Callable[[], datetime] = utcnow) -> None:
        self.sessions = session_factory
        self.bus = bus
        self.name = name
        self.clock = clock

    async def run_once(self, timeout_seconds: float = 1.0) -> dict:
        """Take what the bus has, act on each new event once, commit the offsets."""
        stats = {"received": 0, "handled": 0, "duplicates": 0, "failed": 0}
        deliveries = await self.bus.poll(BATCH, timeout_seconds)
        stats["received"] = len(deliveries)
        done: list[Delivery] = []
        for i, delivery in enumerate(deliveries):
            try:
                acted = await self.handle(delivery.message)
            except Exception as exc:  # noqa: BLE001 - go back to it; the next poll tries again
                logger.warning("event %s (%s) failed, will retry: %s", delivery.message.id,
                               delivery.message.type, describe(exc))
                stats["failed"] += 1
                await self._rewind(deliveries[i:])
                break
            done.append(delivery)
            stats["handled" if acted else "duplicates"] += 1
        await self.bus.commit(done)
        return stats

    async def _rewind(self, pending: list[Delivery]) -> None:
        """Go back to the first unhandled message of each partition."""
        first: dict[int, Delivery] = {}
        for d in pending:
            if d.partition not in first or d.offset < first[d.partition].offset:
                first[d.partition] = d
        for d in first.values():
            await self.bus.rewind(d)

    async def handle(self, message: Message) -> bool:
        """Act on one event. False if this consumer had already acted on it."""
        now = self.clock()
        async with self.sessions() as db:
            await set_context(db, None, worker=True)
            if await db.get(ConsumedEvent, (self.name, message.id)) is not None:
                return False
            db.add(ConsumedEvent(consumer=self.name, event_id=message.id, consumed_at=now))
            subscriber = SUBSCRIBERS.get(message.type)
            if subscriber is not None:
                await subscriber(db, message, now)
            try:
                await db.commit()
            except IntegrityError:  # another consumer of the same name took it first
                await db.rollback()
                return False
            return True


async def run_forever(session_factory: SessionFactory, bus: EventBus, *, poll_seconds: float = 1.0,
                      retry_seconds: float = 10.0, stop: asyncio.Event | None = None) -> None:
    service = NotificationsService(session_factory, bus)
    logger.info("notifications service started (consumer %r)", service.name)
    stop = stop or asyncio.Event()
    while not stop.is_set():
        try:
            stats = await service.run_once(timeout_seconds=poll_seconds)
            if stats["received"]:
                logger.info("notifications tick %s", stats)
            if not stats["failed"]:
                continue
        except Exception as exc:  # noqa: BLE001 - Kafka or the database restarting must not stop the loop
            logger.warning("notifications tick failed: %s", describe(exc))
        try:
            await asyncio.wait_for(stop.wait(), timeout=retry_seconds)
        except asyncio.TimeoutError:
            pass


async def main() -> None:
    from app.core.bus import get_bus
    from app.db.session import get_worker_session_factory

    settings = get_settings()
    check_data_key(settings)
    check_deployment(settings)
    bus = get_bus()
    if bus is None:
        raise SystemExit("SPIDY_EVENT_BUS is 'outbox': the worker runs the subscribers itself, "
                         "so this service is not needed. Set SPIDY_EVENT_BUS=kafka to use it.")
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, stop.set)
        except (NotImplementedError, RuntimeError):  # Windows: Ctrl+C raises KeyboardInterrupt instead
            pass
    try:
        await run_forever(get_worker_session_factory(), bus, stop=stop)
    finally:
        await bus.close()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    if get_settings().environment == "production":
        install_safe_logging()
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
