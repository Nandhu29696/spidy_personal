"""Rate limits (blueprint §14.7; ADR 0028, ADR 0029). The counters live where
`SPIDY_STATE_BACKEND` says: in Redis, shared by every API process, or in
process memory for one process. If Redis cannot be reached, the request goes
through without a count and the miss is logged (fail open, §9.7): a limit is
a guard against abuse, not a security check.

| Limit | Key | Default |
|---|---|---|
| AI requests (agent turns, document reads) | user | 60 an hour (`SPIDY_AI_REQUESTS_PER_HOUR`) |
| Signed writes | device | 120 a minute (`SPIDY_SIGNED_WRITES_PER_MINUTE`; Target) |
| Sign-ins and sign-ups (ADR 0059) | client address | 30 per 15 minutes (`SPIDY_SIGNIN_ATTEMPTS_PER_ADDRESS`) |
| Token refreshes | client address | 120 per 15 minutes (`SPIDY_REFRESHES_PER_ADDRESS`) |
| Password logins | account (email) | 10 per 15 minutes (`SPIDY_LOGIN_ATTEMPTS_PER_ACCOUNT`) |

Both are sliding windows. A limited response carries `RateLimit-Limit`,
`RateLimit-Remaining` and `RateLimit-Reset` (seconds until a request leaves
the window). When two limits apply, the headers name the one closer to its
end. Middleware (`RateLimitHeaders`) adds the headers to the response; a 429
also carries `Retry-After` and the Problem Details code `rate_limited`.

A hosted demo URL is public; without the AI cap anyone with an account could
exhaust the model quota for everyone else.
"""

import logging
import time
import uuid
from collections import defaultdict, deque
from dataclasses import dataclass

from fastapi import Depends, Request
from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.auth.deps import get_current_user
from redis.exceptions import RedisError, WatchError

from app.core import shared_state
from app.core.config import get_settings
from app.core.problems import ProblemException
from app.db.models.user import User

STATE_KEY = "rate_limit"
logger = logging.getLogger("spidy.rate_limit")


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


class RedisSlidingWindow:
    """The same window in Redis: one sorted set per key, scored by the time of
    each counted request. WATCH makes check-and-add exact across processes; a
    refused request is not counted. Times are wall-clock seconds."""

    def __init__(self, name: str, seconds: int) -> None:
        self.name = name
        self.seconds = seconds

    async def hit(self, key: str, limit: int, now: float | None = None) -> tuple[bool, Window]:
        now = time.time() if now is None else now
        name = shared_state.key("rl", self.name, key)
        client = shared_state.redis_client()
        for _ in range(8):
            async with client.pipeline(transaction=True) as pipe:
                try:
                    await pipe.watch(name)
                    # Read only before MULTI: our own change to a watched key would abort the EXEC.
                    inside = f"({now - self.seconds}"  # a hit exactly `seconds` old has left the window
                    count = await pipe.zcount(name, inside, "+inf")
                    oldest = await pipe.zrangebyscore(name, inside, "+inf", start=0, num=1, withscores=True)
                    allowed = count < limit
                    pipe.multi()
                    pipe.zremrangebyscore(name, "-inf", now - self.seconds)
                    if allowed:
                        pipe.zadd(name, {f"{now:.6f}:{uuid.uuid4().hex[:8]}": now})
                        count += 1
                        if not oldest:
                            oldest = [(b"", now)]
                    pipe.expire(name, self.seconds + 1)
                    await pipe.execute()
                except WatchError:  # another process counted in between: look again
                    continue
            first = oldest[0][1] if oldest else now
            reset = max(1, int(self.seconds - (now - first)) + 1)
            return allowed, Window(limit, max(0, limit - count), reset)
        raise RedisError("rate-limit window kept changing")


_ai = SlidingWindow(3600)
_writes = SlidingWindow(60)
_demo = SlidingWindow(3600)
_ai_shared = RedisSlidingWindow("ai", 3600)
_writes_shared = RedisSlidingWindow("writes", 60)
_demo_shared = RedisSlidingWindow("demo", 3600)
_SIGNIN_SECONDS = 900
_signin = SlidingWindow(_SIGNIN_SECONDS)
_refresh = SlidingWindow(_SIGNIN_SECONDS)
_account = SlidingWindow(_SIGNIN_SECONDS)
_signin_shared = RedisSlidingWindow("signin", _SIGNIN_SECONDS)
_refresh_shared = RedisSlidingWindow("refresh", _SIGNIN_SECONDS)
_account_shared = RedisSlidingWindow("login_account", _SIGNIN_SECONDS)


def client_address(request: Request) -> str:
    """The visitor's address. Behind a proxy it is the forwarded one, which uvicorn takes only from proxies
    on private networks (ADR 0059), so a visitor can't choose it by sending their own X-Forwarded-For."""
    return request.client.host if request.client else "unknown"


def _note(request: Request, window: Window) -> None:
    """Keep the limit closest to its end for the response headers."""
    current: Window | None = getattr(request.state, STATE_KEY, None)
    if current is None or (window.remaining, -window.reset) < (current.remaining, -current.reset):
        setattr(request.state, STATE_KEY, window)


async def _check(request: Request, local: SlidingWindow, shared: RedisSlidingWindow,
                 key: str, limit: int, message: str) -> None:
    if limit <= 0:
        return
    if shared_state.backend() == "redis":
        try:
            allowed, window = await shared.hit(key, limit)
        except RedisError as exc:
            logger.warning("rate limit %s not counted, Redis unavailable: %s", shared.name, type(exc).__name__)
            return
    else:
        allowed, window = local.hit(key, limit)
    _note(request, window)
    if not allowed:
        raise ProblemException(429, message, code="rate_limited", headers={"Retry-After": str(window.reset)})


async def ai_rate_limit(request: Request, user: User = Depends(get_current_user)) -> None:
    limit = get_settings().ai_requests_per_hour
    await _check(request, _ai, _ai_shared, str(user.id), limit,
           f"Limit of {limit} AI requests per hour reached. Please try again later.")


async def signed_write_limit(request: Request, device_id: str) -> None:
    """Called by the device-signature check once the signature is valid, so a
    request that fails the signature cannot use up a device's allowance."""
    limit = get_settings().signed_writes_per_minute
    await _check(request, _writes, _writes_shared, device_id, limit,
           f"Too many changes from this device: the limit is {limit} a minute. Please wait a moment.")


async def demo_start_limit(request: Request) -> None:
    """New judge demos per client address an hour (ADR 0048). Behind Render's
    proxy the address is the forwarded one (uvicorn --proxy-headers)."""
    limit = get_settings().demo_starts_per_hour
    address = client_address(request)
    await _check(request, _demo, _demo_shared, address, limit,
           f"Limit of {limit} new demos an hour from one address reached. Please try again later.")


async def signin_address_limit(request: Request) -> None:
    """Sign-ins and sign-ups from one address (ADR 0059): slows password guessing across many accounts."""
    limit = get_settings().signin_attempts_per_address
    await _check(request, _signin, _signin_shared, client_address(request), limit,
                 "Too many sign-in attempts from this network. Please wait a few minutes and try again.")


async def refresh_address_limit(request: Request) -> None:
    limit = get_settings().refreshes_per_address
    await _check(request, _refresh, _refresh_shared, client_address(request), limit,
                 "Too many session refreshes from this network. Please wait a few minutes.")


async def login_account_limit(request: Request, email: str) -> None:
    """Password logins for one account, from any address (ADR 0059): slows guessing one person's password."""
    limit = get_settings().login_attempts_per_account
    await _check(request, _account, _account_shared, email.strip().lower(), limit,
                 "Too many sign-in attempts for this account. Please wait a few minutes and try again.")


_alert_mail = SlidingWindow(3600)
_alert_mail_shared = RedisSlidingWindow("alert_mail", 3600)


async def server_alert_mail_allowed() -> bool:
    """Email alerts from the whole server an hour (ADR 0067). Counts one email if it fits.
    Unlike the request limits this fails closed: if Redis can't be reached, nothing is sent
    now, and a digest waits for the next run."""
    limit = get_settings().email_alerts_per_hour_server
    if limit <= 0:
        return False
    if shared_state.backend() == "redis":
        try:
            allowed, _ = await _alert_mail_shared.hit("server", limit)
        except RedisError as exc:
            logger.warning("alert email not sent, Redis unavailable: %s", type(exc).__name__)
            return False
        return allowed
    return _alert_mail.hit("server", limit)[0]


def reset_rate_limits() -> None:
    """Clears the in-memory counters (tests). Redis counters expire on their own."""
    for window in (_ai, _writes, _demo, _signin, _refresh, _account, _alert_mail):
        window.clear()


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
