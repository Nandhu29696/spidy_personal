# 0058. Agent turn reliability: tool failures, time limits, one safe retry, reuse, Stop

- **Status:** Accepted (20 Dec 2026). From the "Competition perfection and production readiness" brief,
  sections 4.5–4.7, and audit finding S10 (`docs/programme/COMPETITION_AUDIT.md`).
- **Relates to:** ADR 0057 (the turn continues after a proposal); ADR 0030 (allowance).

## Context

- A tool that raised an exception ended the whole turn with a server error. Earlier steps were lost and the
  user saw nothing useful.
- No tool had a time limit. A slow outside service (the weather service, Google Search) held the turn open.
- The limits (6 rounds) were fixed in code, and the number of tool calls in one round was unbounded.
- A model sometimes asked the same read-only question twice in one turn.
- Once sent, a request could not be stopped.

## Decision

1. **A failing tool doesn't end the turn.** The exception is logged (type only in the message), the database
   session is rolled back and the rows the turn still uses are reloaded, a `tool_failed` step is recorded, and
   the model is told `tool_failed` or `timeout` with "nothing was changed by it; tell the user plainly and
   don't guess". The model then answers.
2. **Time limits apply only to read-only (L0) tools:** `SPIDY_AGENT_TOOL_TIMEOUT_SECONDS`, 20 s by default.
   A write (L1) is never cut off halfway, because it may already have happened.
3. **At most one retry, and only for read-only tools,** after a timeout, a network-type error, or a result the
   tool marks `retryable` (the weather tool does this when the weather service can't be reached). The retry is
   recorded as a `retrying` step.
   - Writes are never retried.
   - `web_research` is never retried, because each call is a paid Google Search.
   - A bug (any other exception) is not retried.
4. **Identical read-only calls in one turn reuse the first answer** (same tool, same arguments), recorded as a
   `reused` step.
5. **Configurable limits:**
   - `SPIDY_AGENT_MAX_ROUNDS`: 6, as before;
   - `SPIDY_AGENT_MAX_TOOL_CALLS`: 12 per turn; extra calls are refused to the model;
   - `SPIDY_AGENT_TURN_BUDGET_SECONDS`: 90 s per turn. Past that, SPIDY stops before its next model call and
     says it took too long.
   - Approvals already prepared stay listed whichever limit ends the turn.
6. **Stop.** `POST /api/v1/agent/runs/{run_id}/cancel` (signed by the device, owner only) records a
   `cancel_requested` event. The running turn checks for it before each model call and before each tool:
   - a tool already running finishes; nothing new starts;
   - the reply is "Stopped. I didn't do anything more after you pressed Stop.", plus any approvals already
     prepared, which the user can still approve or decline;
   - the request and the stop are both in the activity history;
   - it answers 404 for an unknown or someone else's run, and 409 for a finished one.

   The app shows a **Stop** button next to "SPIDY is working…".

## Consequences

- No new tables: the stop request is an `agent_events` row (seq 0, so the live step stream doesn't send it).
- A model call already in progress isn't interrupted; Stop takes effect when it returns.
- Workflow tests: `tests/test_agent_reliability.py` (11 scripted tests).
