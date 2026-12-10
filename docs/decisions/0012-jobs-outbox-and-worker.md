# 0012. Jobs, schedules, a transactional outbox and the worker

- **Status:** Accepted (Phase 1, 10 Dec 2026). Phase 1 slice 4. On 10 Dec 2026 the user said "continue with the next slice".
- **Phase:** 1

## Context

The roadmap item (§24.4) is: "Transactional outbox and Postgres job table with a worker; scheduled expiry scans". Its bar: **"A job survives a worker restart; an expiry scan produces exactly one notification per due item."**

The blueprint's design (§8, §11.12, §12.3, §16.9):

- one PostgreSQL database holds jobs and events. No broker.
- `core.jobs` is polled with `SELECT ... FOR UPDATE SKIP LOCKED`.
- `core.schedules` holds a daily expiry scan per household at 07:00 Asia/Dubai (Target).
- `core.domain_events` is the outbox, written in the same transaction as the change.
- the Watcher only notifies. It never executes. Proposals from scans are P11 [Advanced].

Today the only proactive output is the briefing computed when the app opens.

The user stays on Render's free plan (ADR 0010). A separate Render background worker is a paid service, and a free web service sleeps when idle.

## Decision

### 1. Four tables (migration `0007`)

All four live in the `public` schema for now; the schema move is a later step.

- **`jobs`.** Columns: kind, payload, status (`queued`, `running`, `done`, `failed`), `run_after`, `attempts` and `max_attempts` (default 5), `locked_by` and `locked_at` (the lease), `last_error`. Index `ix_jobs__status_run_after`.
- **`schedules`.** Columns: kind, `cron`, timezone, `next_run_at`, `enabled`, plus `user_id`. `user_id` is not in the §12.3 DDL: it is the owner a household job runs as, because the worker needs a user to enter the household's RLS scope. A NULL tenant marks a system schedule.
- **`domain_events`.** Columns: aggregate, id, type, payload (ids only, never DC2 values), `dispatched_at`. Index `ix_domain_events__undispatched`.
- **`notifications`.** Columns: kind (`renewal_due`, `document_expired`), severity, title, body, link, `dedupe_key`, `source_job_id`, `read_at`. Unique key on (`tenant_id`, `dedupe_key`).

**Backfill.** Every existing household gets its `expiry_scan` schedule. One system schedule, `idempotency_sweep` (03:30 Dubai), deletes expired idempotency keys (ADR 0011).

### 2. RLS, with a worker flag

A new function, `app_is_worker()`, reads the transaction-local setting `app.worker`. Only `app/worker` sets it, through `set_context(..., worker=True)`. Unset reads as false, so RLS fails closed.

| Table | Who can see and write rows |
|---|---|
| `jobs` | The worker only. The API cannot read or queue a job, not even for its own household. |
| `schedules`, `domain_events` | The worker, or the household in scope. The API writes them together with the change. |
| `notifications` | The household and its owner, like all other household data |
| `idempotency_keys` | Also the worker, for the sweep |

**Same role, separate flag.** The worker uses the same database role as the API, and only this setting separates them. A separate worker role belongs with the auth role for the identity tables (ADR 0009), because Neon's free plan and the current single connection string make one role simpler today. The flag gives no access to household data: a household job still sets that household's scope.

### 3. Outbox

`app/core/outbox.emit()` adds the event to the caller's session, so the event and the change commit or roll back together.

- **Today's events:** `document.saved`, written when a document is saved (`POST /compliance/documents`) and when one is corrected (`PATCH /households/{hid}/documents/{id}`).
- **Dispatch:** the worker handles each event and sets `dispatched_at` in the same transaction as the jobs it creates. Each event is therefore acted on once.
- **Subscriber:** `document.saved` queues an expiry scan for the household. A scan already queued for that household absorbs it.

### 4. The worker (`app/worker/runner.py`)

Each tick runs three steps:

1. **Due schedules** (`SKIP LOCKED`) are turned into jobs, and `next_run_at` moves to the next day.
2. **The outbox** is dispatched.
3. **Due jobs** are claimed and run, one at a time.

**Claiming a job.** The worker sets the status to `running`, records its id and the time in `locked_at`, increments `attempts`, and commits.

**Running a job.** The handler runs in a second transaction. That transaction also marks the job `done`, so the handler's writes and the completion commit together.

**When a handler fails:**

- the transaction rolls back, so nothing is half-written;
- the job goes back to `queued`, with back-off (30 s, then doubling up to 1 h) and `last_error`;
- after `max_attempts` it becomes `failed`.

**When a worker dies:** after the lease (5 minutes), any worker claims the job again. That is what "survives a restart" means here.

**Two ways to run it:**

- `python -m app.worker`, as its own process. This is the target, a separate worker service.
- `SPIDY_WORKER_MODE=inline`: a loop inside the web process, started by the app's lifespan. `render.yaml` uses this. On Render's free plan, a scan due while the service sleeps runs when it next wakes, which is late but not lost.

### 5. The expiry scan

The scan plans every member with the built planner, and makes one notification per item that is `due`, `urgent` or `expired`.

- **Dedupe key:** (member, document type, expiry date, status).
  - A second scan, the same day or later, adds nothing.
  - Each stage change (`due` to `urgent` to `expired`) gives one new notification.
  - A renewed document, with a new expiry date, starts again.
- **Difference from the blueprint.** Its wording keys on (document, stage, day). The day is left out here so that a daily scan does not repeat the same notification every day.
- **Content.** The text names the member and the document type, never a document number.
- **Activity log.** The scan adds a Watcher step, "Scheduled check: N items need attention, M new notifications".
- **Limits.** No model is called and nothing is executed.

### 6. API

- `GET /households/{hid}/notifications?unread_only&limit` returns the newest first, with an unread count.
- `POST /notifications/{id}/read` is device-signed, like every other write.
- Another household's id, or another user's notification, gets 404 `tenant_forbidden`.

## Consequences

- The roadmap bar is tested:
  - a job claimed by a worker that "dies" is finished by another after the lease;
  - repeated scans and outbox re-scans add no notifications beyond one per due item;
  - on PostgreSQL, two workers running at once produce no duplicates.
- Not built yet:
  - **Push.** It needs the push service and the phone. The feed is in-app only, and the app does not show it yet (screen 16 still shows the approval queue).
  - **Quiet hours and notification preferences.**
  - **The SSE notification stream.**
  - **Proposals from scans** (P11, [Advanced]).
  - **Other kinds:** `gate_blocked` notifications, and daily briefs as jobs.
- The worker loop is one process per web instance. With several instances, `SKIP LOCKED` keeps them from doing the same work twice. This needs PostgreSQL; on SQLite only one worker may run.
