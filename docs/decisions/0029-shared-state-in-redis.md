# 0029. Shared state in Redis: nonces, rate limits and the live-feed signal

- **Status:** Accepted (Phase 1, 10 Dec 2026). This is tracker item W27, fourth in the Priority 1 order of `docs/programme/SPIDY_IMPLEMENTATION_PLAN.md`. On 10 Dec 2026 the user said "continue with W27. No need to ask further. continue until everything completed".
- **Phase:** 1. Blueprint references:
  - §9.4: Redis keys prefixed by product; no personal data values.
  - §9.7: losing Redis is tolerated; readiness checks the database and Redis.
  - §14.5: idempotency.
  - §14.7: rate limits.
  - §14.8: SSE fan-out.
  - §24.4, the Phase 1 exit check: "Two API replicas pass the replay and rate-limit tests".

## Context

Three pieces of state lived in one process's memory:

| State | Where it lived | What goes wrong with two API processes |
|---|---|---|
| Device nonces (replay protection) | Redis was supported but off: Render runs `SPIDY_NONCE_CACHE_BACKEND=memory` | A request replayed to the other process is accepted |
| Rate-limit counters (AI cap, signed writes, ADR 0028) | Process memory only | Each process gives the full limit |
| Live feed (ADR 0018) | Each stream reads the database every 2 s | Works across processes, but costs one query per open stream every 2 s |

There is no Redis server on Render, and the user decided to stay on Render and Neon. Adding a paid service needs the user's go-ahead. So the code must:
- work with Redis when one is configured;
- keep today's single-process behaviour without one;
- be testable here without a Redis server.

## Decision

### 1. One switch: `SPIDY_STATE_BACKEND`

`redis` or `memory`. When unset it follows `SPIDY_NONCE_CACHE_BACKEND`, so existing deployments (Render: memory) behave as before.
- **Chosen explicitly, never detected.** A missing Redis can never quietly weaken replay protection.
- **One client** (`app/core/shared_state.py`), with 2-second timeouts.
- **Every key starts `spidy:personal:`.**
- **Production with `memory`** logs a warning at start: run one process only.

### 2. What is kept in Redis, and what happens when Redis is down

| State | Redis form | Redis unreachable |
|---|---|---|
| Nonces | `SET NX EX` on `spidy:personal:nonce:<nonce>` | **Fail closed:** 503 `service_unavailable` with `Retry-After: 5`. A possible replay is never let through |
| Rate limits | One sorted set per user or device (`…:rl:ai:<user>`, `…:rl:writes:<device>`), scored by request time | **Fail open:** the request goes through uncounted, with no `RateLimit-*` headers, and a warning is logged. A limit guards against abuse; it is not a security check |
| Live-feed signal | Pub/sub on `…:feed:<user id>`; the message is `1`, nothing else | Streams fall back to their own looks |

**Rate limits are exact across processes.**
- The window reads under `WATCH` and writes in `MULTI`/`EXEC`, and tries again if another process counted in between.
- A refused request is not counted, the same as the in-memory window, and both give the same answers for the same requests.

**Redis holds no personal data.** Only:
- nonces;
- request timestamps under a user or device id;
- content-free signals.

### 3. The live feed is woken instead of polled

- After the worker commits new notifications, it publishes the owner's feed signal. Marking notifications read does too, so the user's other open streams update their count.
- A stream waits for the signal. When woken, it reads the database under its own RLS scope, exactly as before. The signal never carries data.
- **Without a signal, a stream looks on its own:**
  - every 15 s when signals can reach it (Redis, or the worker inline in the same process, as on Render);
  - otherwise every 2 s, as before.
- A stream that reaches its time limit with nothing signalled ends without one last look. The app's next stream resumes from `Last-Event-ID`.

### 4. Idempotency stays in the database

§14.5 says keys are stored "in Redis and in `core.idempotency_keys`". The table already does the work across processes:
- the claim is a unique insert, so two processes cannot both run one key;
- the stored response is sealed (ADR 0011).

A Redis copy would be a second store of sealed responses with no gain in correctness, and §9.7 already names the table as the fallback. It is not added. This difference from the blueprint is recorded as DIS-11.

### 5. `GET /readyz`

- **200** `{"status": "ready", "database": "ok", "redis": "ok" | "not used"}`.
- **503** when either is unavailable.
- No error detail is returned. `/health` is unchanged and stays Render's health check.

## Consequences

**The two-replica exit check passes in tests, not on a real deployment.**
- `tests/test_shared_state.py` uses fakeredis. Two clients on one in-memory server stand for two API processes.
- Covered:
  - a nonce used on one is refused on the other, through the API too (401 `nonce_replayed`);
  - the AI cap and the write limit are shared;
  - a count made by another process in the middle of a check is not lost (the `WATCH` retry, forced in the test);
  - a signal from another process wakes a stream.
- No Redis server was run. A real Redis, and a real second process, are checked when one is provisioned.

**Render keeps memory.** It is correct for its one instance. Before a second instance:
- add a Redis (Render Key Value is Render's Redis-compatible service; it is a new, possibly paid service, and needs the user's go-ahead);
- set `SPIDY_STATE_BACKEND=redis` and `SPIDY_REDIS_URL`.

`render.yaml` and `backend/.env.example` say so.

**A separate worker process without Redis** cannot signal the API process. Streams then keep the 2 s look, as before.

**Not built here:**
- the agent run stream still polls the trace every 0.25 s during a run (short-lived);
- the "active conversation cache" (§11.4) is not built;
- per-IP auth limits and MCP limits remain separate items.

**Tests:**
- `backend/tests/test_shared_state.py`, 15 tests:
  - nonces across processes, and Redis down;
  - a replay through the API;
  - the Redis window against the in-memory window;
  - the forced race;
  - the AI cap across processes;
  - fail-open with a log;
  - signed writes limited through Redis;
  - signals in memory, across processes, and with Redis down;
  - a stream woken by another process;
  - the worker's signal;
  - one process with the worker inline, plus its control: with the signal off, nothing reaches the stream before it ends;
  - readiness.
- `tests/conftest.py` forces memory state in tests, whatever the local settings say.
- `fakeredis==2.41.0` was added to `requirements-dev.txt` only; it is not a runtime dependency.
