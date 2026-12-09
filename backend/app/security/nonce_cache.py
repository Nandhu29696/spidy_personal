"""Single-use nonce cache for request-signature replay protection (§10.6).

Wrapped behind a small protocol so the backend can run against Redis in real
dev/staging/prod and against an in-memory cache in tests / a Docker-less
local run — the "wrap every external dependency in a thin SPIDY-owned seam"
rule (§19.5) applied to Redis specifically. The backend is chosen explicitly
via SPIDY_NONCE_CACHE_BACKEND, not auto-detected — a silently-swapped cache
would quietly weaken replay protection instead of failing loudly.
"""

import time
from typing import Protocol

from redis.asyncio import Redis

from app.core.config import get_settings


class NonceCache(Protocol):
    async def claim(self, nonce: str, ttl_seconds: int) -> bool:
        """Returns True if the nonce was not seen before (and is now reserved),
        False if it was already claimed (a replay)."""
        ...


class RedisNonceCache:
    def __init__(self, redis: Redis) -> None:
        self._redis = redis

    async def claim(self, nonce: str, ttl_seconds: int) -> bool:
        key = f"spidy:nonce:{nonce}"
        # NX = only set if not already present; atomic claim-or-reject.
        return bool(await self._redis.set(key, "1", nx=True, ex=ttl_seconds))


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


_redis_client: Redis | None = None
_memory_cache = InMemoryNonceCache()


def get_nonce_cache() -> NonceCache:
    global _redis_client
    settings = get_settings()
    if settings.nonce_cache_backend == "memory":
        return _memory_cache
    if _redis_client is None:
        _redis_client = Redis.from_url(settings.redis_url)
    return RedisNonceCache(_redis_client)
