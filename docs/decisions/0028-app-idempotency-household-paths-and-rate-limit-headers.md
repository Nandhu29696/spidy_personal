# 0028. The app sends Idempotency-Key and uses the household paths; RateLimit headers

- **Status:** Accepted (Phase 1, 10 Dec 2026). This is tracker item W28, third in the Priority 1 order of `docs/programme/SPIDY_IMPLEMENTATION_PLAN.md`. On 10 Dec 2026 the user said "continue with W28".
- **Phase:** 1 (§14.1 and §14.10 household paths; §14.5 `Idempotency-Key`; §14.7 rate limits and their headers; ADR 0006, ADR 0011)

## Context

ADR 0011 built three things on the server:
- `Idempotency-Key` handling;
- Problem Details errors;
- household-scoped aliases (`/households/{hid}/...`) for the built `/compliance/...` and `/agent/message` routes.

The app used none of them:
- It called the old paths.
- It sent no key, so a write retried after a dropped connection could be done twice.

§14.7 also asks for two more things:
- a per-device limit on signed writes (120 a minute, Target);
- `RateLimit-Limit`, `RateLimit-Remaining`, `RateLimit-Reset` headers, and `Retry-After` on 429.

The AI cap (60 requests per user per hour) was built, but answered a bare 429 with no headers.

The app also had no way to learn its household id. It read it from the overview, which itself needs the id once the old path goes.

## Decision

### 1. `GET /households`

Returns one entry per active membership: `id`, `name`, `emirate`, `synthetic`, `role`, `member_id` and `primary`.
- `primary` marks the account's own household: the one it owns, from `first_household_id`.
- Each household is read in its own RLS scope (`set_context(user, household)`), and the user scope is restored afterwards. A joined household (ADR 0024) therefore lists correctly under forced RLS.
- Sorted primary first, then by name.

### 2. `POST /households/{hid}/documents`

This is the household path of the built `POST /compliance/documents`, which saves a document after the owner has confirmed the Reader's fields.
- It is checked like the other aliases: `owned_household` first, then "the path must name the account's own household".
- It is device-signed L1, as before.
- §14.10 lists `extract` but no route for saving the confirmed fields. The table is recorded as DIS-10 in TRACEABILITY.

### 3. The app's client (`app/src/lib/client.ts`)

**Household paths.**
- The household id comes from `GET /households`; `primary` is used.
  - One lookup is shared by the screens that ask at the same moment.
  - It is forgotten on sign-in, sign-out, session restore, after the demo seed, after joining a household, and after a 404, which retries once.
- Overview, briefing, actions, agent turns, document reads and document saves use `/households/{hid}/...`.
- **Before a household exists:**
  - the overview is the same empty answer the old route gave (`household: null`, `members: []`, today in Asia/Dubai);
  - the briefing and the agent use their user-level routes, which say there is nothing to check yet;
  - reading or saving a document answers "Set up your household first" (`household_required`).
- The demo seed, the activity log and the calendar file have no household path in the contract and keep theirs.

**Idempotency-Key.** Every signed write (any method but GET) carries a fresh RFC 4122 v4 key. The key stays the same on every try of that write:
- **401:** the refresh retry reuses it.
- **Network failure** (the request may have reached the server): it is tried once more after 600 ms. The server answers with the stored result (`Idempotent-Replayed: true`) instead of acting twice.
- **409 `idempotency_in_progress`:** waits for `Retry-After` (at most 5 s) and tries again, up to 3 times.

Unsigned and GET requests send no key.

**429.** `SpidyError` carries `retryAfter` from the header. When the AI cap is reached, Chat says so in English and Arabic: "You have reached the limit of AI requests for now. Try again in about {minutes} min."

### 4. Rate limits on the server (`app/core/rate_limit.py`)

**One sliding-window counter type, two uses:**
- **AI requests:** per user, 1 hour, `SPIDY_AI_REQUESTS_PER_HOUR` (60). Unchanged in value.
- **Signed writes:** per device, 1 minute, `SPIDY_SIGNED_WRITES_PER_MINUTE` (120, the §14.7 Target).
  - Counted in `verify_device_signature` after the signature is valid, so a forged request cannot use up a device's allowance.
  - An idempotent replay is answered before the route runs, so it is not counted.

**The 429 response** is a Problem Details error (`code: rate_limited`) with `Retry-After` in seconds.

**Headers.**
- A response to which a limit applied carries `RateLimit-Limit`, `RateLimit-Remaining` and `RateLimit-Reset`.
- When both limits apply (an agent turn is both an AI request and a signed write), the one closer to running out is reported.
- Responses that no limit applies to carry none.
- The headers are added by a pure ASGI middleware, so streaming responses are not buffered, and they are exposed to browsers through CORS.
- The header names follow the IETF RateLimit header fields draft, in the separate-header form §14.7 names.

## Consequences

**The counters live in process memory.**
- They are correct for the one Render process.
- They reset when it restarts.
- They are not shared between replicas.
- W27 moves them (and the nonce cache) to Redis. That is the §26 exit check "two API replicas pass the replay and rate-limit tests".

**Not built here:**
- **Auth-attempt limits (§14.7, per IP and email).** Sign-in is not a signed write. They stay [MVP], as a separate item.
- **MCP-call limits.** Also a separate item.
- **Plan quotas.** They come with billing (§21).

**The old routes stay.**
- The app no longer calls `/compliance/overview`, `/compliance/briefing` (once a household exists), `/compliance/actions` or `/compliance/documents...`.
- Older app builds still do, so the routes are not removed.

**The retry after a network failure is limited to signed writes.** Those are the writes that carry a key. Unsigned POSTs (sign-in, the briefing) are not retried.

**The app has one household.** It uses the `primary` one. Choosing among several households (an adult who joined another one, ADR 0024) is a later screen; that adult reaches the joined household's documents through the existing `/households/{hid}/documents` routes.

**Tests:**
- `backend/tests/test_households_and_rate_limits.py`:
  - the sliding window;
  - the households list with roles and primary;
  - a document save on the household path, with another household refused;
  - the AI cap's headers and 429 with `Retry-After`;
  - the per-device write limit, with another device unaffected.
- `backend/tests/test_deploy.py` was updated for the new signature of the AI cap.
- `tests/conftest.py` resets the counters around every test.
- **PostgreSQL suite:** `test_invitations_under_rls` now also checks `GET /households` under forced RLS. An adult who joined a second household sees both, with the right roles; the inviting owner sees only theirs.
- **Web check on 10 Dec 2026** (port 8002, scratch build, synthetic data). The model was a **mock** returning fixed synthetic fields, so no outside service was called. It covered:
  - the no-household home;
  - the seed and the household paths;
  - a document save whose first response the check dropped: the second try had the same key, got the stored answer, and one document was saved;
  - the AI cap set to 3: the 4th request got 429 and the message in English and Arabic;
  - every signed write carrying a v4 key.
