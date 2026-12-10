"""Shared state in Redis (W27, ADR 0029): device nonces, rate-limit counters and
the live-feed wake-up signal. Tested with fakeredis, so no Redis server: two
clients on one FakeServer stand for two API processes. Synthetic data only."""

import asyncio
import json
import logging
import uuid
from types import SimpleNamespace

import fakeredis
import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core import fanout, rate_limit, shared_state
from app.core.config import Settings
from app.core.problems import ProblemException
from app.core.rate_limit import RedisSlidingWindow, SlidingWindow
from app.main import app
from app.notifications import router as notif_router
from app.security.nonce_cache import RedisNonceCache, get_nonce_cache
from tests.signing_helper import sign_headers
from tests.test_household import _owner
from tests.test_notification_stream import STREAM, _notes, _user_of
from tests.test_notifications import _scanned
from tests.test_run_stream import _events


@pytest.fixture
def server():
    return fakeredis.FakeServer()


def _process(server) -> fakeredis.FakeAsyncRedis:
    """One API process's own connection to the shared Redis."""
    return fakeredis.FakeAsyncRedis(server=server)


@pytest.fixture
def in_redis(server):
    shared_state.use("redis", _process(server))
    yield server
    shared_state.use("memory")


@pytest.fixture
def maker(db_session):
    return async_sessionmaker(bind=db_session.bind, expire_on_commit=False, class_=AsyncSession)


async def test_a_nonce_used_on_one_process_is_refused_on_another(server) -> None:
    a, b = RedisNonceCache(_process(server)), RedisNonceCache(_process(server))
    assert await a.claim("n-1", 300)
    assert not await b.claim("n-1", 300)  # the replay reached the other process
    assert await b.claim("n-2", 300)
    keys = sorted(await _process(server).keys("*"))
    assert keys == [b"spidy:personal:nonce:n-1", b"spidy:personal:nonce:n-2"]  # product prefix, no other data
    assert 0 < await _process(server).ttl(b"spidy:personal:nonce:n-1") <= 300

    server.connected = False  # Redis is down: refuse, never let a possible replay through
    with pytest.raises(ProblemException) as down:
        await a.claim("n-3", 300)
    assert down.value.status_code == 503 and down.value.code == "service_unavailable"


async def test_a_replayed_request_is_refused_through_the_api(client: AsyncClient, in_redis) -> None:
    me = await _owner(client, "ss1@example.com")
    app.dependency_overrides[get_nonce_cache] = get_nonce_cache  # the real choice: Redis, from the shared state
    path = "/api/v1/me/notification-preferences"
    body = json.dumps({"digest": {"enabled": True}}).encode()
    headers = {**sign_headers(me.key, device_id=me.device_id, method="PATCH", path=path, body=body),
               **me.auth, "Content-Type": "application/json"}
    assert (await client.patch(path, content=body, headers=headers)).status_code == 200
    shared_state.use("redis", _process(in_redis))  # the same request again, sent to "another process"
    again = await client.patch(path, content=body, headers=headers)
    assert again.status_code == 401 and again.json()["code"] == "nonce_replayed"


async def test_the_redis_window_counts_like_the_memory_one(in_redis) -> None:
    """The same requests give the same answers in both stores, while the
    requests alternate between two processes."""
    local, shared = SlidingWindow(60), RedisSlidingWindow("test", 60)
    other = _process(in_redis)
    first = shared_state.redis_client()
    for i, at in enumerate([1000.0, 1001.0, 1002.0, 1030.0, 1059.9, 1060.0, 1061.0, 1062.0]):
        shared_state.use("redis", first if i % 2 == 0 else other)
        assert await shared.hit("u", 2, now=at) == local.hit("u", 2, now=at), at
    count = await other.zcard("spidy:personal:rl:test:u")
    assert count <= 2  # refused requests are not counted, and old ones are removed
    assert 0 < await other.ttl("spidy:personal:rl:test:u") <= 61


async def test_a_count_by_another_process_mid_check_is_not_lost(monkeypatch, in_redis) -> None:
    """The race WATCH exists for: process B counts a request after A has read
    the window but before A writes. A's write is dropped, A reads again, and
    the limit holds."""
    from redis.asyncio.client import Pipeline

    window, other = RedisSlidingWindow("race", 60), _process(in_redis)
    assert (await window.hit("d", 2, now=3000.0))[0]
    reads = 0
    real = Pipeline.zrangebyscore

    async def read_then_b_counts(self, *args, **kwargs):
        nonlocal reads
        reads += 1
        result = await real(self, *args, **kwargs)
        if reads == 1:  # B counts its request in between
            await other.zadd("spidy:personal:rl:race:d", {"b": 3000.5})
        return result

    monkeypatch.setattr(Pipeline, "zrangebyscore", read_then_b_counts)
    allowed, after = await window.hit("d", 2, now=3001.0)
    assert reads == 2  # the first try was dropped and the window read again
    assert not allowed and after.remaining == 0
    assert await other.zcard("spidy:personal:rl:race:d") == 2


async def test_the_ai_cap_is_shared_by_two_processes(monkeypatch, in_redis) -> None:
    monkeypatch.setattr(rate_limit, "get_settings", lambda: Settings(ai_requests_per_hour=2, _env_file=None))
    user = SimpleNamespace(id=uuid.uuid4())
    a, b = shared_state.redis_client(), _process(in_redis)
    await rate_limit.ai_rate_limit(SimpleNamespace(state=SimpleNamespace()), user)  # process A
    shared_state.use("redis", b)
    await rate_limit.ai_rate_limit(SimpleNamespace(state=SimpleNamespace()), user)  # process B
    with pytest.raises(ProblemException) as capped:
        await rate_limit.ai_rate_limit(SimpleNamespace(state=SimpleNamespace()), user)
    assert capped.value.status_code == 429 and capped.value.headers["Retry-After"]
    shared_state.use("redis", a)
    with pytest.raises(ProblemException):
        await rate_limit.ai_rate_limit(SimpleNamespace(state=SimpleNamespace()), user)  # A knows too


async def test_without_redis_limits_let_requests_through_and_log_it(monkeypatch, in_redis, caplog) -> None:
    monkeypatch.setattr(rate_limit, "get_settings", lambda: Settings(ai_requests_per_hour=1, _env_file=None))
    in_redis.connected = False
    request = SimpleNamespace(state=SimpleNamespace())
    with caplog.at_level(logging.WARNING, logger="spidy.rate_limit"):
        for _ in range(3):
            await rate_limit.ai_rate_limit(request, SimpleNamespace(id=uuid.uuid4()))
    assert not hasattr(request.state, rate_limit.STATE_KEY)  # no headers: nothing was counted
    assert "Redis unavailable" in caplog.text


async def test_signed_writes_are_limited_through_redis(client: AsyncClient, monkeypatch, in_redis) -> None:
    me = await _owner(client, "ss2@example.com")
    await _process(in_redis).delete(f"spidy:personal:rl:writes:{me.device_id}")  # the setup's own seed write
    monkeypatch.setattr(rate_limit, "get_settings", lambda: Settings(signed_writes_per_minute=2, _env_file=None))
    path = "/api/v1/me/notification-preferences"
    first = await me.send("PATCH", path, {"digest": {"enabled": True}})
    assert first.status_code == 200 and first.headers["ratelimit-limit"] == "2"
    assert first.headers["ratelimit-remaining"] == "1"
    shared_state.use("redis", _process(in_redis))
    assert (await me.send("PATCH", path, {"digest": {"enabled": False}})).headers["ratelimit-remaining"] == "0"
    refused = await me.send("PATCH", path, {"digest": {"enabled": True}})
    assert refused.status_code == 429 and refused.json()["code"] == "rate_limited"
    assert await _process(in_redis).exists(f"spidy:personal:rl:writes:{me.device_id}")


async def test_a_signal_wakes_a_listener_in_memory() -> None:
    async with fanout.subscribe("spidy:personal:feed:x") as sub:
        assert not await sub.wait(0.05)
        await fanout.publish("spidy:personal:feed:x")
        assert await sub.wait(1.0)
        await fanout.publish("spidy:personal:feed:other")
        assert not await sub.wait(0.05)  # only its own channel


async def test_a_signal_from_another_process_wakes_a_listener(in_redis) -> None:
    channel = fanout.feed_channel(uuid.uuid4())
    async with fanout.subscribe(channel) as sub:
        await asyncio.sleep(0.05)
        await _process(in_redis).publish(channel, b"1")  # published by another process
        assert await sub.wait(2.0)
        assert not await sub.wait(0.05)


async def test_without_redis_a_listener_still_works(in_redis) -> None:
    in_redis.connected = False
    async with fanout.subscribe("spidy:personal:feed:y") as sub:
        await fanout.publish("spidy:personal:feed:y")  # logged, not raised; this process still hears it
        assert await sub.wait(1.0)
        assert not await sub.wait(0.05)


async def test_the_stream_is_woken_instead_of_waiting(client: AsyncClient, maker, monkeypatch, in_redis) -> None:
    """With the signal shared, the stream looks only every 15 s on its own; a
    notification signalled from another process still arrives at once."""
    monkeypatch.setattr(notif_router, "STREAM_MAX_SECONDS", 2.0)
    me = await _scanned(client, maker, "ss3@example.com")
    owner = await _user_of(maker, me)
    assert notif_router._poll_seconds() == 15.0

    async def worker_elsewhere() -> list[str]:
        await asyncio.sleep(0.4)
        made = await _notes(maker, me.hid, owner, "woken")
        await _process(in_redis).publish(fanout.feed_channel(owner), b"1")
        return made

    resp, made = await asyncio.gather(me.get(STREAM), worker_elsewhere())
    assert [d["id"] for e, d in _events(resp.text) if e == "notification"] == made


async def test_the_worker_signals_the_owner_after_new_notifications(client: AsyncClient, maker, monkeypatch) -> None:
    sent: list[str] = []

    async def record(channel: str) -> None:
        sent.append(channel)

    monkeypatch.setattr(fanout, "publish", record)
    me = await _scanned(client, maker, "ss4@example.com")
    assert sent == [fanout.feed_channel(await _user_of(maker, me))]


async def test_readiness_checks_the_database_and_redis(client: AsyncClient, server) -> None:
    ready = await client.get("/readyz")
    assert ready.status_code == 200 and ready.json() == {"status": "ready", "database": "ok", "redis": "not used"}
    shared_state.use("redis", _process(server))
    assert (await client.get("/readyz")).json()["redis"] == "ok"
    server.connected = False
    down = await client.get("/readyz")
    assert down.status_code == 503 and down.json() == {"status": "not ready", "database": "ok", "redis": "unavailable"}


async def test_one_process_the_inline_worker_wakes_the_stream(client: AsyncClient, maker, monkeypatch) -> None:
    """The Render demo: memory state and the worker inline. The stream waits
    up to 15 s on its own, yet the scan's notifications arrive at once,
    because the worker's signal reaches it in the same process."""
    from app.worker.runner import Worker
    from tests.test_notifications import _make_due

    monkeypatch.setattr(notif_router, "get_settings", lambda: Settings(worker_mode="inline", _env_file=None))
    monkeypatch.setattr(notif_router, "STREAM_MAX_SECONDS", 2.0)
    assert notif_router._poll_seconds() == 15.0
    me = await _owner(client, "ss5@example.com")
    await _make_due(maker, me.hid)

    async def scan_meanwhile() -> dict:
        await asyncio.sleep(0.4)
        return await Worker(maker).run_once()

    resp, _ = await asyncio.gather(me.get(STREAM), scan_meanwhile())
    live = [d for e, d in _events(resp.text) if e == "notification"]
    assert live, resp.text[:300]
    assert {d["id"] for d in live} == {n["id"] for n in (await me.get(me.h("/notifications"))).json()["items"]}


async def test_without_a_signal_the_stream_waits_for_its_own_look(client: AsyncClient, maker, monkeypatch) -> None:
    """The control for the two tests above: the same scan with the signal
    switched off reaches no stream before it ends, so those tests show the
    signal at work, not the stream's own looks."""
    from app.worker.runner import Worker
    from tests.test_notifications import _make_due

    async def silent(channel: str) -> None:
        return None

    monkeypatch.setattr(fanout, "publish", silent)
    monkeypatch.setattr(notif_router, "get_settings", lambda: Settings(worker_mode="inline", _env_file=None))
    monkeypatch.setattr(notif_router, "STREAM_MAX_SECONDS", 2.0)
    me = await _owner(client, "ss6@example.com")
    await _make_due(maker, me.hid)

    async def scan_meanwhile() -> dict:
        await asyncio.sleep(0.4)
        return await Worker(maker).run_once()

    resp, _ = await asyncio.gather(me.get(STREAM), scan_meanwhile())
    assert [e for e, _ in _events(resp.text)] == ["unread", "end"]
    assert (await me.get(me.h("/notifications"))).json()["items"]  # the scan did add them
