"""Wake-up signals for live streams (blueprint §14.8 "SSE fan-out"; ADR 0029).

A signal carries no content, only "look again": the stream then reads the
database under the reader's own RLS scope, as before. So nothing personal
passes through Redis, and a lost signal costs only latency: every stream
still looks on its own every `fallback` seconds.

- `memory`: an in-process hub. It reaches streams in the same process, which
  covers one API process with the worker inline (`SPIDY_WORKER_MODE=inline`).
- `redis`: Redis pub/sub, so a notification written by the worker on one
  process wakes a stream held by another.
"""

import asyncio
import logging
import uuid
from collections import defaultdict
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from redis.exceptions import RedisError

from app.core import shared_state

logger = logging.getLogger("spidy.fanout")


def feed_channel(user_id: uuid.UUID | str) -> str:
    """The channel for one account's notification feed."""
    return shared_state.key("feed", user_id)


class _Hub:
    def __init__(self) -> None:
        self._waiting: dict[str, set[asyncio.Event]] = defaultdict(set)

    def publish(self, channel: str) -> None:
        for event in self._waiting.get(channel, ()):
            event.set()

    def join(self, channel: str, event: asyncio.Event) -> None:
        self._waiting[channel].add(event)

    def leave(self, channel: str, event: asyncio.Event) -> None:
        waiting = self._waiting.get(channel)
        if waiting is not None:
            waiting.discard(event)
            if not waiting:
                del self._waiting[channel]


_hub = _Hub()


async def publish(channel: str) -> None:
    """Wake every stream listening on `channel`. Never raises: a missed
    signal only delays the stream until its next own look."""
    _hub.publish(channel)  # streams in this process, whichever the backend
    if shared_state.backend() != "redis":
        return
    try:
        await shared_state.redis_client().publish(channel, b"1")
    except RedisError as exc:
        logger.warning("fan-out signal not sent: %s", type(exc).__name__)


class Subscription:
    """One stream's listener. With Redis, one reader task per subscription
    turns pub/sub messages into the same local event the in-process hub sets,
    so waiting never cancels a Redis read half-way."""

    def __init__(self, channel: str) -> None:
        self.channel = channel
        self._event = asyncio.Event()
        self._pubsub = None
        self._reader: asyncio.Task | None = None

    async def _open(self) -> None:
        _hub.join(self.channel, self._event)
        if shared_state.backend() != "redis":
            return
        try:
            self._pubsub = shared_state.redis_client().pubsub()
            await self._pubsub.subscribe(self.channel)
        except RedisError as exc:
            logger.warning("fan-out subscribe failed, polling only: %s", type(exc).__name__)
            self._pubsub = None
            return
        self._reader = asyncio.create_task(self._read())

    async def _read(self) -> None:
        try:
            while True:
                if await self._pubsub.get_message(ignore_subscribe_messages=True, timeout=1.0) is not None:
                    self._event.set()
        except RedisError as exc:  # Redis went away: the hub and the stream's own looks carry on
            logger.warning("fan-out lost, polling only: %s", type(exc).__name__)

    async def _close(self) -> None:
        _hub.leave(self.channel, self._event)
        if self._reader is not None:
            self._reader.cancel()
            await asyncio.gather(self._reader, return_exceptions=True)
        if self._pubsub is not None:
            try:
                await self._pubsub.aclose()
            except (RedisError, OSError):
                pass

    async def wait(self, timeout: float) -> bool:
        """True if a signal came within `timeout` seconds, False if the time ran out."""
        try:
            await asyncio.wait_for(self._event.wait(), timeout)
        except TimeoutError:
            return False
        self._event.clear()
        return True


@asynccontextmanager
async def subscribe(channel: str) -> AsyncIterator[Subscription]:
    sub = Subscription(channel)
    await sub._open()
    try:
        yield sub
    finally:
        await sub._close()
