"""Rate limits (blueprint §14.7; ADR 0028). In process memory, so one API
process; Redis takes over in W27.

| Limit | Key | Default |
|---|---|---|
| AI requests (agent turns, document reads) | user | 60 an hour (`SPIDY_AI_REQUESTS_PER_HOUR`) |
| Signed writes | device | 120 a minute (`SPIDY_SIGNED_WRITES_PER_MINUTE`; Target) |

Both are sliding windows. A limited response carries `RateLimit-Limit`,
`RateLimit-Remaining` and `RateLimit-Reset` (seconds until a request leaves
the window). When two limits apply, the headers name the one closer to its
end. Middleware (`RateLimitHeaders`) adds the headers to the response; a 429
also carries `Retry-After` and the Problem Details code `rate_limited`.

A hosted demo URL is public; without the AI cap anyone with an account could
exhaust the model quota for everyone else.
"""

import time
from collections import defaultdict, deque
from dataclasses import dataclass

from fastapi import Depends, Request
from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.auth.deps import get_current_user
from app.core.config import get_settings
from app.core.problems import ProblemException
from app.db.models.user import User

STATE_KEY = "rate_limit"


@dataclass(frozen=True)
class Window:
    limit: int
    remaining: int
    reset: int  # seconds


class SlidingWindow:
    def __init__(self, seconds: int) -> None:
        self.seconds = seconds
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    def hit(self, key: str, limit: int, now: float | None = None) -> tuple[bool, Window]:
        """Counts one request for `key` if it fits. Returns (allowed, the window after it)."""
        now = time.monotonic() if now is None else now
        hits = self._hits[key]
        while hits and now - hits[0] >= self.seconds:
            hits.popleft()
        allowed = len(hits) < limit
        if allowed:
            hits.append(now)
        reset = max(1, int(self.seconds - (now - hits[0])) + 1) if hits else 0
        return allowed, Window(limit, max(0, limit - len(hits)), reset)

    def clear(self) -> None:
        self._hits.clear()


_ai = SlidingWindow(3600)
_writes = SlidingWindow(60)


def _note(request: Request, window: Window) -> None:
    """Keep the limit closest to its end for the response headers."""
    current: Window | None = getattr(request.state, STATE_KEY, None)
    if current is None or (window.remaining, -window.reset) < (current.remaining, -current.reset):
        setattr(request.state, STATE_KEY, window)


def _check(request: Request, store: SlidingWindow, key: str, limit: int, message: str) -> None:
    if limit <= 0:
        return
    allowed, window = store.hit(key, limit)
    _note(request, window)
    if not allowed:
        raise ProblemException(429, message, code="rate_limited", headers={"Retry-After": str(window.reset)})


def ai_rate_limit(request: Request, user: User = Depends(get_current_user)) -> None:
    limit = get_settings().ai_requests_per_hour
    _check(request, _ai, str(user.id), limit,
           f"Limit of {limit} AI requests per hour reached. Please try again later.")


def signed_write_limit(request: Request, device_id: str) -> None:
    """Called by the device-signature check once the signature is valid, so a
    request that fails the signature cannot use up a device's allowance."""
    limit = get_settings().signed_writes_per_minute
    _check(request, _writes, device_id, limit,
           f"Too many changes from this device: the limit is {limit} a minute. Please wait a moment.")


def reset_rate_limits() -> None:
    _ai.clear()
    _writes.clear()


class RateLimitHeaders:
    """Adds `RateLimit-*` headers to a response whose request was counted."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                window: Window | None = scope.get("state", {}).get(STATE_KEY)
                if window is not None:
                    headers = MutableHeaders(scope=message)
                    headers["RateLimit-Limit"] = str(window.limit)
                    headers["RateLimit-Remaining"] = str(window.remaining)
                    headers["RateLimit-Reset"] = str(window.reset)
            await send(message)

        await self.app(scope, receive, with_headers)
