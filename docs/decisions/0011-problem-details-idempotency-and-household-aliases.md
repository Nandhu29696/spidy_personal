# 0011. Problem Details errors, Idempotency-Key and household-scoped aliases

- **Status:** Accepted (Phase 1, 10 Dec 2026). Phase 1 slice 3. On 10 Dec 2026 the user said "continue with the next slice".
- **Phase:** 1

## Context

Phase 1 lists three API contract items, each [MVP] (blueprint §14.5, §14.6, §14.10; roadmap row "Problem Details errors, `Idempotency-Key`, tenant-scoped aliases for the built routes"):

- **Errors.** The built API returns FastAPI's `{"detail": "..."}`. The target is RFC 9457 Problem Details, with a stable `code` and a `trace_id`. The old `detail` field stays.
- **Retries.** Mobile clients retry. Every side-effecting POST should accept `Idempotency-Key`, kept for 24 hours and keyed by (user, key, method, path).
- **Paths.** New routes are household-scoped (`/households/{hid}/...`, ADR 0006). The built `/compliance/...` and `/agent/message` routes need aliases in that form. The old paths stay.

There is no Redis on Render. The blueprint already allows idempotency to fall back to `core.idempotency_keys`.

## Decision

### 1. Problem Details for every error

The handlers live in `app/core/problems.py`. Every `HTTPException`, validation error and unhandled exception becomes `application/problem+json` with these members:

| Member | Value |
|---|---|
| `type` | `urn:spidy:problem:<code>`. A URN, because no documentation URL exists yet. |
| `title` | The HTTP reason phrase |
| `status` | The status code |
| `detail` | The message the API returned before. Clients that read `detail` keep working. |
| `instance` | The request path |
| `code` | The stable snake_case name clients switch on |
| `trace_id` | Also sent as `X-Trace-Id` and logged with the reason. A valid incoming `X-Request-Id` is reused. |

- **Validation errors (422)** also carry `errors[]` (`field`, `message`, `type`). Their `detail` becomes a readable string instead of Pydantic's list.
- **Unhandled exceptions** become 500 `internal_error`. The message is generic, and the stack trace is only logged.

The routers are unchanged. The `code` comes from the status and, where one status covers several situations, from the message, following the §14.6 table:

| Status | Code |
|---|---|
| 401 | `unauthenticated`, `signature_invalid` or `nonce_replayed` |
| 403 | `device_not_owned` |
| 404 | `tenant_forbidden` for any record lookup, so another household's record looks exactly like a missing one. `not_found` for unknown routes. |
| 409 | `already_executed` or `payload_mismatch` |
| 410 | `approval_expired` |
| 413 | `payload_too_large` |
| 422 | `validation_failed` |
| 429 | `rate_limited`, now with `Retry-After` |
| 503 | `model_unavailable` |

A router that needs a specific code can raise `ProblemException(..., code=...)`.

**Status changes.** These are the only status codes that change:

- A model outage in the Reader was 502 and is now **503** `model_unavailable`, with "Nothing was changed".
- A missing `GEMINI_API_KEY` was 501 and is now **503**.

Both follow §14.6. Passkeys and Google Sign-In stay 501 `not_implemented`.

### 2. `Idempotency-Key` as middleware, stored in the database

This is a pure ASGI middleware, `app/core/idempotency.py`. It applies to POST, PUT, PATCH and DELETE requests that carry the header and a valid access token:

1. The key must be a UUID. Any other value gets 400 `idempotency_key_invalid`.
2. The middleware hashes the method, path, query and body. It claims the key by inserting a row in `idempotency_keys` (migration `0006`), with primary key (user_id, key, method, path) and a 24-hour expiry. The database's unique key settles a race.
3. **Same key and same body:** the stored status and body come back with `Idempotent-Replayed: true`. The handler does not run again, so nothing is created, executed or approved twice.
4. **Same key and a different body:** 422 `idempotency_key_reuse`.
5. **Same key while the first request is still running:** 409 `idempotency_in_progress` with `Retry-After: 1`.
6. **Only 2xx responses are stored.** A non-2xx response or an exception deletes the claim, so the client can fix the cause and retry with the same key. A stored 401 is never replayed against a request with a fresh signature. Streams (SSE) are not stored.
7. **The stored body is sealed** (AES-256-GCM). The key is derived with HKDF from `SPIDY_DATA_KEY` under its own label, and the ciphertext is bound to the user, key, method and path. A stored response can contain a decrypted document number (the document PATCH returns it), and ADR 0010 keeps DC2 values out of plaintext storage. This differs from the §12.3 DDL, which has `response_body jsonb`.
8. **The table is user-scoped under forced RLS** (`user_id = app_current_user()`). The middleware sets the user context on its own short-lived sessions.

Expired rows are deleted when their key is used again. The expiry-scan job (slice 4) will sweep the rest.

A replay does not re-check the device signature. It returns a response the same bearer-token holder already received, and it executes nothing. A second approval *without* the key is still refused with 409 `already_executed`, as before.

### 3. Household-scoped aliases

These routes are in `app/household/aliases.py`, each under `/api/v1/households/{household_id}`:

| Alias | Built route |
|---|---|
| `GET /overview` | `GET /compliance/overview` |
| `GET /members/{member_id}/plan` | One member's plan from the same planner |
| `POST /briefings` | `GET /compliance/briefing` |
| `POST /documents/extract` | `POST /compliance/documents/extract` |
| `POST /agent/messages` | `POST /agent/message` |
| `GET /actions?status` | `GET /compliance/actions` |

How the aliases work:

- Each alias first runs `owned_household`. Another household's id answers 404 `tenant_forbidden`, and the RLS scope becomes the household in the path.
- Each alias then runs the built handler, so device signatures, the AI rate limit and the responses are the same.
- `/actions/{id}/authorize` and `/cancel` keep their paths.

**One household per account.** Today an account has one household. The agent, its tools and the approval list work on the owner's household. So the agent and actions aliases also check that the path names that household. Overview, plan and briefings are computed from the household in the path. The old routes stay, and the app still uses them.

## Consequences

- Clients get stable codes and a trace id to quote in support. The app's client still reads `detail`, which is now always a string, including for 422.
- One retried POST can no longer create two tasks or expenses, or approve twice.
- Storage cost is one row per keyed request for 24 hours. Each idempotent request costs two extra small transactions: claim and store.
- Not yet done:
  - The app does not send `Idempotency-Key` yet. That belongs with the `@spidy/client` package.
  - Redis caching of keys is not built (no Redis on Render).
  - `RateLimit-*` headers and the cursor pagination of §14.6 are not built.
  - `quota_exceeded` waits for plans (Phase 3).
- The isolation suite on PostgreSQL now also covers `idempotency_keys`: RLS forced, no rows visible without context or to another user, and a replay that works under RLS.
