"""Job handlers (ADR 0012). Each runs inside the worker's transaction that
also marks the job done, so its writes and the job's completion commit
together: a crash before the commit leaves the job to be claimed again and
nothing half-written.

Handlers never execute an L2 to L4 action and never call a model: the
Watcher only notifies (§16.9). Proposals from scans are P11 [Advanced].
"""

import logging
import uuid
from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.compliance import service
from app.db.models.compliance import FamilyGroup, FamilyMember
from app.db.models.household import MemoryEmbedding, MemoryRecord
from app.db.models.idempotency import IdempotencyKey
from app.db.models.jobs import Job, Notification
from app.db.models.membership import Invitation
from app.delivery import alerts
from app.delivery.calendar import send_pack_calendar
from app.delivery.service import send_pack_emails
from app.household import removal
from app.household.service import UNDO_WINDOW
from app.core.time import as_aware_utc
from app.household.invites import role_code
from app.tools import weather

logger = logging.getLogger("spidy.worker")

Handler = Callable[[AsyncSession, Job, datetime], Awaitable[dict]]

_NOTIFY = {
    # status -> (kind, severity, title)
    "expired": ("document_expired", "critical", "Document expired"),
    "urgent": ("renewal_due", "high", "Renewal is urgent"),
    "due": ("renewal_due", "info", "Renewal coming up"),
}


def _days(n: int) -> str:
    return f"{n} day" if n == 1 else f"{n} days"


async def expiry_scan(db: AsyncSession, job: Job, now: datetime) -> dict:
    """Plan every member; one notification per due item and stage (§16.9).

    The key is (member, document type, expiry date, status): a second scan
    the same day, or the next day, adds nothing; a document that moves from
    `due` to `urgent` to `expired` gets one notification per stage; a renewed
    document (new expiry date) starts again."""
    household = await db.get(FamilyGroup, job.tenant_id)
    if household is None:
        return {"skipped": "household not found"}
    today = now.astimezone(service.UAE_TZ).date()
    plans = await service.plans_for(db, household, today)

    wanted: dict[str, Notification] = {}
    for member, plan in plans:
        for doc in plan.documents:
            if doc.status not in _NOTIFY:
                continue
            kind, severity, title = _NOTIFY[doc.status]
            key = f"doc:{member.id}:{doc.doc_type}:{doc.expiry_date}:{doc.status}"
            when = (f"expired {_days(-doc.days_left)} ago" if doc.days_left < 0
                    else "expires today" if doc.days_left == 0 else f"expires in {_days(doc.days_left)}")
            wanted[key] = Notification(
                tenant_id=household.id, user_id=household.owner_user_id, kind=kind, severity=severity, title=title,
                body=f"{plan.name}'s {doc.label} {when}.", link="/plan", dedupe_key=key, source_job_id=job.id,
            )
    have = set()
    if wanted:
        have = set((await db.scalars(select(Notification.dedupe_key).where(
            Notification.tenant_id == household.id, Notification.dedupe_key.in_(list(wanted))))).all())
    new = [n for key, n in wanted.items() if key not in have]
    db.add_all(new)  # the unique key (tenant_id, dedupe_key) stops a duplicate even in a race
    summary = await _daily_summary(db, household, plans, today, job)
    if summary is not None:
        new.append(summary)

    trace = service.Trace(db, household.owner_user_id)
    trace.add("watcher", "scanned",
              f"Scheduled check: {len(wanted)} item{'s' if len(wanted) != 1 else ''} need attention, "
              f"{len(new)} new notification{'s' if len(new) != 1 else ''}",
              {"trigger": job.payload.get("trigger", "schedule"), "due_items": len(wanted), "new_notifications": len(new)})
    return {"due_items": len(wanted), "new_notifications": len(new)}


async def _daily_summary(db: AsyncSession, household: FamilyGroup, plans, today, job: Job) -> Notification | None:
    """Today's summary for the owner (Notification agent, ADR 0064): the brief's
    sentence and today's weather, once a day, from the first scan of the day.
    In the in-app feed only, which is never held for quiet hours: the person
    opened the app. The weather is left out when Open-Meteo can't be reached;
    only the emirate's name is sent."""
    key = f"summary:{today.isoformat()}"
    if await db.scalar(select(Notification.id).where(Notification.tenant_id == household.id,
                                                     Notification.dedupe_key == key)) is not None:
        return None
    sentence, alerts = service.brief_sentence(household, plans)
    today_weather = await weather.today_in(weather.home_city(household.emirate))
    body = sentence
    if today_weather is not None and today_weather["high_c"] is not None and today_weather["low_c"] is not None:
        body += (f" {today_weather['city']} today: {today_weather['conditions']}, "
                 f"{round(today_weather['high_c'])}° / {round(today_weather['low_c'])}°.")
    note = Notification(
        tenant_id=household.id, user_id=household.owner_user_id, kind="daily_summary",
        severity="high" if alerts else "info", title="Today's summary", body=body[:500], link="/",
        dedupe_key=key, source_job_id=job.id)
    db.add(note)
    return note


async def idempotency_sweep(db: AsyncSession, job: Job, now: datetime) -> dict:
    """Delete expired Idempotency-Key rows (ADR 0011). System job, worker scope."""
    result = await db.execute(delete(IdempotencyKey).where(IdempotencyKey.expires_at < now)
                              .execution_options(synchronize_session=False))
    return {"deleted": result.rowcount or 0}


async def memory_purge(db: AsyncSession, job: Job, now: datetime) -> dict:
    """Erase memories deleted more than 24 hours ago (the undo window), with their embeddings (ADR 0060).
    System job, worker scope: the database lets the worker see and delete only those rows."""
    cutoff = as_aware_utc(now) - UNDO_WINDOW
    ids = list((await db.scalars(select(MemoryRecord.id).where(
        MemoryRecord.deleted_at.is_not(None), MemoryRecord.deleted_at < cutoff))).all())
    if not ids:
        return {"purged": 0}
    if (await db.connection()).dialect.name != "postgresql":
        # PostgreSQL removes the embeddings by ON DELETE CASCADE (the worker has no grant on them).
        await db.execute(delete(MemoryEmbedding).where(MemoryEmbedding.memory_id.in_(ids))
                         .execution_options(synchronize_session=False))
    result = await db.execute(delete(MemoryRecord).where(MemoryRecord.id.in_(ids))
                              .execution_options(synchronize_session=False))
    return {"purged": result.rowcount or 0}


async def account_purge(db: AsyncSession, job: Job, now: datetime) -> dict:
    """Erase accounts deleted 30 days ago or more (ADR 0032). System job, worker scope."""
    return {"purged": await removal.purge_due(db, now)}


NOTICE_WINDOW = timedelta(days=7)  # acceptances older than this are not announced late


async def invitation_notice(db: AsyncSession, job: Job, now: datetime) -> dict:
    """Tell the owner about each invitation accepted and not yet announced (W71;
    ADR 0033). The key `invite:{invitation}:{role}:{member}` makes it once per
    invitation, however many events or jobs ask; it is also the structured
    subject the app words in its own language."""
    household = await db.get(FamilyGroup, job.tenant_id)
    if household is None:
        return {"skipped": "household not found"}
    accepted = (await db.scalars(select(Invitation).where(
        Invitation.tenant_id == household.id, Invitation.status == "accepted",
        Invitation.accepted_at >= now - NOTICE_WINDOW))).all()
    wanted = {f"invite:{i.id}:{role_code(i.role_id)}:{i.member_id or ''}": i for i in accepted}
    have = set()
    if wanted:
        have = set((await db.scalars(select(Notification.dedupe_key).where(
            Notification.tenant_id == household.id, Notification.dedupe_key.in_(list(wanted))))).all())
    names = {m.id: m.full_name for m in (await db.scalars(
        select(FamilyMember).where(FamilyMember.tenant_id == household.id))).all()}
    new = []
    for key, invitation in wanted.items():
        if key in have:
            continue
        role = role_code(invitation.role_id)
        who = names.get(invitation.member_id) or "The account you invited"
        new.append(Notification(
            tenant_id=household.id, user_id=household.owner_user_id, kind="invitation_accepted", severity="info",
            title="Invitation accepted", body=f"{who} joined “{household.name}” as {'an adult' if role == 'adult' else 'a viewer'}.",
            link="/more", dedupe_key=key, source_job_id=job.id))
    db.add_all(new)
    return {"new_notifications": len(new)}


async def pack_delivery(db: AsyncSession, job: Job, now: datetime) -> dict:
    """Email this person's approved renewal packs and add their dates to Google
    Calendar, where each pack asked for it, once each (ADR 0054)."""
    user_id = uuid.UUID(job.payload["user_id"])
    return {**await send_pack_emails(db, user_id, job.tenant_id, now, job.id),
            **await send_pack_calendar(db, user_id, job.tenant_id, now, job.id)}


async def alert_email(db: AsyncSession, job: Job, now: datetime) -> dict:
    """Email alerts to the person's own verified address, when they turned them on (ADR 0067):
    the approval note for `action_id`, then a digest of what is new."""
    user_id = uuid.UUID(job.payload["user_id"])
    return await alerts.send_alerts(db, user_id, now, job.payload.get("action_id"))


HANDLERS: dict[str, Handler] = {"expiry_scan": expiry_scan, "idempotency_sweep": idempotency_sweep,
                                "account_purge": account_purge, "invitation_notice": invitation_notice,
                                "pack_delivery": pack_delivery, "memory_purge": memory_purge,
                                "alert_email": alert_email}
# Kinds that run in one household's RLS scope (tenant and owner from the job).
HOUSEHOLD_KINDS = {"expiry_scan", "invitation_notice", "pack_delivery", "alert_email"}


def job_scope(job: Job) -> tuple[uuid.UUID | None, uuid.UUID | None]:
    if job.kind in HOUSEHOLD_KINDS:
        return uuid.UUID(job.payload["user_id"]), job.tenant_id
    return None, None
