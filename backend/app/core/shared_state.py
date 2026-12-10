"""Shared short-lived state (blueprint §9.4, §9.7, §14.7, §14.8; ADR 0029).

Three things must be shared once there is more than one API process:
- device nonces (a request replayed to a second process must still be refused);
- rate-limit counters (a user must not get the limit once per process);
- the live-feed wake-up signal (a notification written by the worker must wake
  the stream on whichever process holds it).

`SPIDY_STATE_BACKEND` chooses where they live: `redis` (shared) or `memory`
(one process). It is chosen explicitly, never detected, so replay protection
cannot quietly weaken when Redis is missing.

Redis holds no personal data values: only nonces, counters (timestamps under a
user or device id) and wake-up signals without content. Every key starts with
`spidy:personal:` (§9.4: keys prefixed by product). Losing Redis is tolerated
(§9.7): nonce checks then refuse requests (fail closed), rate limits let
requests through and log it (fail open), and the live feed falls back to
polling.
"""

import logging
from typing import Literal

from redis.asyncio import Redis

from app.core.config import get_settings

logger = logging.getLogger("spidy.shared_state")

PREFIX = "spidy:personal:"

Backend = Literal["redis", "memory"]

_client: Redis | None = None
_forced: Backend | None = None


def key(*parts: object) -> str:
    return PREFIX + ":".join(str(p) for p in parts)


def backend() -> Backend:
    return _forced or get_settings().shared_state_backend


def redis_client() -> Redis:
    global _client
    if _client is None:
        # Short timeouts: a slow Redis must not hold a request for long.
        _client = Redis.from_url(get_settings().redis_url, socket_connect_timeout=2, socket_timeout=2)
    return _client


def use(chosen: Backend | None, client: Redis | None = None) -> None:
    """For tests and tools: force a backend (and, for redis, a client). `None` goes back to the settings."""
    global _client, _forced
    _forced = chosen
    _client = client


async def ready() -> str:
    """'not used', 'ok', or raises: for the readiness probe."""
    if backend() != "redis":
        return "not used"
    await redis_client().ping()
    return "ok"
