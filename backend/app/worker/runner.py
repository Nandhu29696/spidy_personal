"""The worker loop (blueprint §8, §11.12; ADR 0012).

One `run_once()` does three things, each in its own short transactions:

1. **Schedules.** Every enabled schedule whose `next_run_at` has passed gets
   a queued job, and `next_run_at` moves to the next day. Rows are taken with
   `FOR UPDATE SKIP LOCKED`, so two workers never enqueue the same run.
2. **Outbox.** Undispatched `domain_events` are handled and marked
   `dispatched_at` in the same transaction as the jobs they create, so each
   event is acted on once ("exactly-once intent"). With SPIDY_EVENT_BUS=kafka
   the worker instead relays them to Kafka and marks them dispatched once
   Kafka has acknowledged them; the notifications service runs the
   subscribers (`app/services/notifications.py`, ADR 0047).
3. **Jobs.** A due job is claimed (`SKIP LOCKED`; status `running`, a lease
   in `locked_at`), then run in a second transaction that also marks it
   `done`. If the handler fails, the transaction rolls back and the job goes
   back to `queued` with back-off and `last_error`, or to `failed` after
   `max_attempts`. If the worker dies, the lease runs out and any worker
   claims the job again: a restart loses no work and leaves nothing
   half-written.

On SQLite (tests, local demo) `SKIP LOCKED` is ignored; it is only needed
when more than one worker runs, which needs PostgreSQL anyway.

The worker sets `app.worker` (RLS) to reach the worker-only tables, and the
household scope of each household job for everything else. With
SPIDY_WORKER_DATABASE_URL set it runs as the separate role
`spidy_personal_worker`, and then only that role's flag counts (ADR 0021).
"""

import asyncio
import logging
import os
import socket
import uuid
from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from datetime import datetime, timedelta

from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import fanout
from app.core.bus import BusError, EventBus, Message
from app.core.safe_errors import describe
from app.core.time import as_aware_utc, utcnow
from app.db.models.jobs import DomainEvent, Job, Schedule
from app.db.tenancy import set_context
from app.worker.cron import next_run
from app.delivery import alerts
from app.worker.handlers import HANDLERS, job_scope

logger = logging.getLogger("spidy.worker")

SessionFactory = Callable[[], AbstractAsyncContextManager[AsyncSession]]
LEASE = timedelta(minutes=5)
BATCH = 100


def backoff(attempts: int) -> timedelta:
    return timedelta(seconds=min(30 * 2 ** max(attempts - 1, 0), 3600))


async def enqueue(db: AsyncSession, *, kind: str, tenant_id: uuid.UUID | None, payload: dict, now: datetime) -> Job | None:
    """Queue a job unless the same kind is already queued for the same household (coalesced)."""
    same_tenant = Job.tenant_id.is_(None) if tenant_id is None else Job.tenant_id == tenant_id
    queued = await db.scalar(select(Job.id).where(Job.kind == kind, same_tenant, Job.status == "queued").limit(1))
    if queued is not None:
        return None
    job = Job(kind=kind, tenant_id=tenant_id, payload=payload, status="queued", run_after=now)
    db.add(job)
    return job


async def _on_document_saved(db: AsyncSession, event: DomainEvent, now: datetime) -> None:
    if event.tenant_id is not None and event.user_id is not None:
        await enqueue(db, kind="expiry_scan", tenant_id=event.tenant_id, now=now,
                      payload={"user_id": str(event.user_id), "trigger": event.type})


async def _on_invitation_accepted(db: AsyncSession, event: DomainEvent, now: datetime) -> None:
    # One job covers every acceptance not yet notified, so coalescing loses none.
    if event.tenant_id is not None and event.user_id is not None:
        await enqueue(db, kind="invitation_notice", tenant_id=event.tenant_id, now=now,
                      payload={"user_id": str(event.user_id), "trigger": event.type})


async def _on_renewal_pack_executed(db: AsyncSession, event: DomainEvent, now: datetime) -> None:
    # Not coalesced: each adult's packs are their own (RLS on user_id), and the
    # job itself sends each pack once (ADR 0054).
    if event.tenant_id is not None and event.user_id is not None:
        db.add(Job(kind="pack_delivery", tenant_id=event.tenant_id, status="queued", run_after=now,
                   payload={"user_id": str(event.user_id), "trigger": event.type}))


async def _on_action_proposed(db: AsyncSession, event: DomainEvent, now: datetime) -> None:
    # ADR 0067: the job emails "waiting for your approval" if the person turned alerts on.
    action_id = (event.payload or {}).get("action_id")
    if event.tenant_id is not None and event.user_id is not None and action_id:
        await alerts.queue_alert_job(db, event.tenant_id, event.user_id, now, action_id=action_id)


# event type -> subscriber. Events with no subscriber are marked dispatched.
# A subscriber reads only `type`, `tenant_id` and `user_id`, so it takes a
# DomainEvent here or a bus Message in the notifications service.
SUBSCRIBERS = {"document.saved": _on_document_saved, "demo.seeded": _on_document_saved,
               "invitation.accepted": _on_invitation_accepted,
               "renewal_pack.executed": _on_renewal_pack_executed,
               # ADR 0065: an approved email draft goes to the person's own address by the same job.
               "email_draft.executed": _on_renewal_pack_executed,
               "action.proposed": _on_action_proposed}


class NoHandler(LookupError):
    """A job kind this worker does not know."""


class Worker:
    def __init__(self, session_factory: SessionFactory, *, worker_id: str | None = None, lease: timedelta = LEASE,
                 clock: Callable[[], datetime] = utcnow, bus: EventBus | None = None) -> None:
        self.sessions = session_factory
        self.bus = bus  # None: run the subscribers here (outbox mode)
        self.id = worker_id or f"{socket.gethostname()}:{os.getpid()}:{uuid.uuid4().hex[:6]}"
        self.lease = lease
        self.clock = clock

    async def run_once(self, max_jobs: int = 50) -> dict:
        stats = {"scheduled": await self.enqueue_due_schedules(), "dispatched": await self.dispatch_outbox(),
                 "done": 0, "retried": 0, "failed": 0}
        for _ in range(max_jobs):
            job_id = await self.claim()
            if job_id is None:
                break
            stats[await self.run_job(job_id)] += 1
        return stats

    async def enqueue_due_schedules(self) -> int:
        now = self.clock()
        async with self.sessions() as db:
            await set_context(db, None, worker=True)
            due = (await db.scalars(
                select(Schedule).where(Schedule.enabled.is_(True), Schedule.next_run_at <= now)
                .order_by(Schedule.next_run_at).limit(BATCH).with_for_update(skip_locked=True)
            )).all()
            for schedule in due:
                payload = {"trigger": "schedule", "schedule_id": str(schedule.id)}
                if schedule.user_id is not None:
                    payload["user_id"] = str(schedule.user_id)
                await enqueue(db, kind=schedule.kind, tenant_id=schedule.tenant_id, payload=payload, now=now)
                schedule.last_run_at = now
                schedule.next_run_at = next_run(schedule.cron, schedule.timezone, now)
            await db.commit()
            return len(due)

    async def dispatch_outbox(self) -> int:
        now = self.clock()
        async with self.sessions() as db:
            await set_context(db, None, worker=True)
            events = (await db.scalars(
                select(DomainEvent).where(DomainEvent.dispatched_at.is_(None))
                .order_by(DomainEvent.created_at).limit(BATCH).with_for_update(skip_locked=True)
            )).all()
            if self.bus is not None:
                return await self._relay(db, events, now)
            for event in events:
                subscriber = SUBSCRIBERS.get(event.type)
                if subscriber is not None:
                    await subscriber(db, event, now)
                event.dispatched_at = now
            await db.commit()
            return len(events)

    async def _relay(self, db: AsyncSession, events, now: datetime) -> int:
        """Send to the bus, then mark dispatched. If the bus fails, nothing is marked."""
        if not events:
            return 0
        try:
            await self.bus.publish([Message.of(e) for e in events])
        except BusError as exc:
            await db.rollback()
            logger.warning("event bus unavailable, %d events wait in the outbox: %s", len(events), exc)
            return 0
        for event in events:
            event.dispatched_at = now
        await db.commit()
        return len(events)

    async def claim(self) -> uuid.UUID | None:
        """Take one due job, or one whose lease ran out (its worker died)."""
        while True:
            now = self.clock()
            async with self.sessions() as db:
                await set_context(db, None, worker=True)
                job = await db.scalar(
                    select(Job).where(or_(
                        and_(Job.status == "queued", Job.run_after <= now),
                        and_(Job.status == "running", Job.locked_at < now - self.lease),
                    )).order_by(Job.run_after).limit(1).with_for_update(skip_locked=True)
                )
                if job is None:
                    return None
                if job.status == "running" and job.attempts >= job.max_attempts:
                    job.status, job.finished_at = "failed", now
                    job.last_error = (job.last_error or "") + f"\nlease expired on attempt {job.attempts} ({job.locked_by})"
                    job.locked_by = job.locked_at = None
                    await db.commit()
                    continue
                if job.status == "running":
                    logger.warning("reclaiming job %s from %s (lease expired)", job.id, job.locked_by)
                job.status, job.locked_by, job.locked_at = "running", self.id, now
                job.attempts += 1
                await db.commit()
                return job.id

    async def run_job(self, job_id: uuid.UUID) -> str:
        now = self.clock()
        error = ""
        async with self.sessions() as db:
            await set_context(db, None, worker=True)
            job = await db.get(Job, job_id)
            if job is None or job.status != "running" or job.locked_by != self.id:
                return "retried"  # the lease was lost to another worker
            kind = job.kind
            handler = HANDLERS.get(kind)
            try:
                if handler is None:
                    raise NoHandler(kind)
                user_id, tenant_id = job_scope(job)
                await set_context(db, user_id, tenant_id, worker=True)
                result = await handler(db, job, now)
                if user_id is not None and kind != "alert_email" and result.get("new_notifications") \
                        and await alerts.alerts_on(db, user_id):
                    await alerts.queue_alert_job(db, job.tenant_id, user_id, now)  # email them too (ADR 0067)
                job.status, job.finished_at, job.last_error = "done", now, None
                job.locked_by = job.locked_at = None
                job.payload = {**job.payload, "result": result}
                await db.commit()  # the handler's writes and "done" together
                if user_id is not None and result.get("new_notifications"):
                    await fanout.publish(fanout.feed_channel(user_id))  # wake the owner's open feeds (ADR 0029)
                return "done"
            except Exception as exc:  # noqa: BLE001 - recorded on the job, retried with back-off
                await db.rollback()
                # Never the message: a database error's text can quote the row (audit F3).
                error = f"no handler for job kind {kind!r}" if isinstance(exc, NoHandler) else describe(exc)
                logger.warning("job %s (%s) failed: %s", job_id, kind, error)

        async with self.sessions() as db:
            await set_context(db, None, worker=True)
            job = await db.get(Job, job_id)
            job.last_error = error[:2000]
            job.locked_by = job.locked_at = None
            if job.attempts >= job.max_attempts:
                job.status, job.finished_at = "failed", now
                outcome = "failed"
            else:
                job.status, job.run_after = "queued", as_aware_utc(now) + backoff(job.attempts)
                outcome = "retried"
            await db.commit()
            return outcome


async def run_forever(session_factory: SessionFactory, *, poll_seconds: float = 30.0,
                      stop: asyncio.Event | None = None, bus: EventBus | None = None) -> None:
    worker = Worker(session_factory, bus=bus)
    logger.info("worker %s started (poll every %ss, events %s)", worker.id, poll_seconds,
                "relayed to the bus" if bus is not None else "handled here")
    stop = stop or asyncio.Event()
    while not stop.is_set():
        try:
            stats = await worker.run_once()
            if any(stats.values()):
                logger.info("worker tick %s", stats)
        except Exception:  # noqa: BLE001 - a bad tick must not stop the loop (e.g. the database restarting)
            logger.exception("worker tick failed")
        try:
            await asyncio.wait_for(stop.wait(), timeout=poll_seconds)
        except asyncio.TimeoutError:
            pass
