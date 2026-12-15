"""Transactional outbox and household schedules (blueprint §11.12; ADR 0012).

`emit()` adds a `DomainEvent` to the caller's session, so it commits or rolls
back together with the change it records: there is no event for a change
that did not happen, and no change without its event. The worker dispatches
events afterwards (`app/worker/runner.py`).
"""

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.time import utcnow
from app.db.models.jobs import DomainEvent, Schedule
from app.worker.cron import next_run

# Every household gets these (Target time from §16.9: 07:00 Asia/Dubai).
HOUSEHOLD_SCHEDULES = {"expiry_scan": ("0 7 * * *", "Asia/Dubai")}


def emit(
    db: AsyncSession,
    *,
    tenant_id: uuid.UUID | None,
    user_id: uuid.UUID | None,
    aggregate: str,
    aggregate_id: uuid.UUID | None,
    type: str,
    payload: dict | None = None,
) -> DomainEvent:
    """Record that something happened. Ids only in the payload, never DC2 values."""
    event = DomainEvent(tenant_id=tenant_id, user_id=user_id, aggregate=aggregate, aggregate_id=aggregate_id,
                        type=type, payload=payload or {})
    db.add(event)
    return event


async def ensure_household_schedules(db: AsyncSession, household_id: uuid.UUID, owner_id: uuid.UUID) -> None:
    """Idempotent: adds any missing household schedule. Call in the household's own RLS scope."""
    existing = set((await db.scalars(select(Schedule.kind).where(Schedule.tenant_id == household_id))).all())
    now = utcnow()
    for kind, (cron, tz_name) in HOUSEHOLD_SCHEDULES.items():
        if kind not in existing:
            db.add(Schedule(tenant_id=household_id, user_id=owner_id, kind=kind, cron=cron, timezone=tz_name,
                            next_run_at=next_run(cron, tz_name, now)))
