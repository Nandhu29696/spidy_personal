"""Single-use nonce cache for request-signature replay protection (§10.6).

Wrapped behind a small protocol so the backend can run against Redis in real
dev/staging/prod and against an in-memory cache in tests / a Docker-less
local run — the "wrap every external dependency in a thin SPIDY-owned seam"
rule (§19.5) applied to Redis specifically. The backend is chosen explicitly
via SPIDY_STATE_BACKEND (or SPIDY_NONCE_CACHE_BACKEND), not auto-detected — a
silently-swapped cache would quietly weaken replay protection instead of
failing loudly. With Redis, every API process shares the nonces (ADR 0029);
when Redis cannot be reached the request is refused (503), never let through.
"""

import logging
import time
from typing import Protocol

from redis.asyncio import Redis
from redis.exceptions import RedisError

from app.core import shared_state
from app.core.problems import ProblemException

logger = logging.getLogger("spidy.nonce_cache")


class NonceCache(Protocol):
    async def claim(self, nonce: str, ttl_seconds: int) -> bool:
        """Returns True if the nonce was not seen before (and is now reserved),
        False if it was already claimed (a replay)."""
        ...


class RedisNonceCache:
    def __init__(self, redis: Redis) -> None:
        self._redis = redis

    async def claim(self, nonce: str, ttl_seconds: int) -> bool:
        key = shared_state.key("nonce", nonce)
        try:
            # NX = only set if not already present; atomic claim-or-reject.
            return bool(await self._redis.set(key, "1", nx=True, ex=ttl_seconds))
        except RedisError as exc:  # fail closed: a replay must never get through
            logger.warning("nonce cache unavailable: %s", type(exc).__name__)
            raise ProblemException(503, "Request checks are unavailable for a moment. Please try again.",
                                   code="service_unavailable", headers={"Retry-After": "5"}) from exc


class InMemoryNonceCache:
    """Local-dev/test fallback when Redis isn't installed (§25.0 $0 stack).
    Not safe for a multi-process deployment — RedisNonceCache is required
    outside a single-process local dev run."""

    def __init__(self) -> None:
        self._seen: dict[str, float] = {}

    async def claim(self, nonce: str, ttl_seconds: int) -> bool:
        now = time.monotonic()
        self._prune(now)
        if nonce in self._seen:
            return False
        self._seen[nonce] = now + ttl_seconds
        return True

    def _prune(self, now: float) -> None:
        expired = [n for n, expires_at in self._seen.items() if expires_at <= now]
        for n in expired:
            del self._seen[n]


_memory_cache = InMemoryNonceCache()


def get_nonce_cache() -> NonceCache:
    if shared_state.backend() == "memory":
        return _memory_cache
    return RedisNonceCache(shared_state.redis_client())
