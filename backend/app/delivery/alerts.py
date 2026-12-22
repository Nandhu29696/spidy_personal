"""Email alerts (ADR 0067): opt-in, to the person's own verified address only.

Three emails, each in English for now:
- **sample**, at once when the person switches alerts on: what SPIDY would send
  right now (their newest notifications).
- **digest**, from the worker after new notifications arrive (the morning check,
  an approved item, an accepted invitation): one email bundling what is new.
- **approval**, from the worker when SPIDY proposes something that needs approval:
  a generic note to open SPIDY. It never approves: there is no link that acts, and
  it names no personal details (DC9).

Limits: `email_alerts_per_day` per person (counted in `alert_emails`) and
`email_alerts_per_hour_server` for the whole server (app/core/rate_limit.py).
Over a limit nothing is sent: a digest's notifications stay unemailed and go in a
later one; an approval note is dropped.

The worker reads only the columns migration 0036 grants it, never the code hash
or an action's arguments.
"""

import uuid
from datetime import datetime, timedelta

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.compliance import service as compliance
from app.core.config import get_settings
from app.core.problems import ProblemException
from app.core.rate_limit import server_alert_mail_allowed
from app.db.models.delivery import AlertEmail, DeliveryAddress
from app.db.models.jobs import Job, Notification
from app.db.models.pending_action import PendingAction
from app.delivery.service import email_row, mask
from app.providers.email import Email, SendFailed, get_email_sender
from app.worker.cron import ZONES

SAMPLE_ITEMS = 8
DIGEST_ITEMS = 12
# Notifications about an email itself are not emailed again.
NOT_EMAILED = ("pack_emailed", "draft_emailed")
_RANK = {"critical": 0, "high": 1, "info": 2}
_WHAT = {"prepare_renewal_pack": "a renewal checklist", "email_draft": "an email draft"}
_DUBAI = ZONES["Asia/Dubai"]


class _Address:
    """The few columns the worker may read (0036)."""

    def __init__(self, row) -> None:
        self.id, self.address, self.verified_at, self.alerts_since = row


async def _address(db: AsyncSession, user_id: uuid.UUID) -> _Address | None:
    row = (await db.execute(select(DeliveryAddress.id, DeliveryAddress.address, DeliveryAddress.verified_at,
                                   DeliveryAddress.alerts_since)
                            .where(DeliveryAddress.user_id == user_id, DeliveryAddress.channel == "email"))).first()
    return _Address(row) if row is not None else None


async def sent_today(db: AsyncSession, user_id: uuid.UUID, now: datetime) -> int:
    return await db.scalar(select(func.count()).select_from(AlertEmail).where(
        AlertEmail.user_id == user_id, AlertEmail.status.in_(("sent", "mock")),
        AlertEmail.created_at > now - timedelta(days=1))) or 0


async def _room(db: AsyncSession, user_id: uuid.UUID, now: datetime) -> bool:
    """Under the person's daily limit, then the server's hourly one (which counts this email)."""
    if await sent_today(db, user_id, now) >= get_settings().email_alerts_per_day:
        return False
    return await server_alert_mail_allowed()


def _footer() -> list[str]:
    settings = get_settings()
    lines = [""]
    if settings.app_url:
        lines.append(f"Open SPIDY: {settings.app_url}")
    lines += ["Approvals happen only in SPIDY: this email can't approve or send anything.",
              f"At most {settings.email_alerts_per_day} alert emails a day. To stop them, turn off email alerts "
              "in SPIDY (More, then Email alerts).", ""]
    if settings.demo_mode:
        lines.append("This is the SPIDY demo: the family and documents in it are synthetic.")
    lines.append("— SPIDY")
    return lines


def _item_lines(items: list[Notification]) -> list[str]:
    return [f"- {n.title}: {n.body}" for n in items]


async def _send(db: AsyncSession, user_id: uuid.UUID, kind: str, to: str, email: Email, items: int,
                dedupe_key: str, now: datetime) -> AlertEmail:
    sender = get_email_sender()
    log = AlertEmail(id=uuid.uuid4(), user_id=user_id, kind=kind, masked_to=mask(to), status="failed", items=items,
                     dedupe_key=dedupe_key, created_at=now)
    db.add(log)
    await db.flush()  # claims the dedupe key before anything is sent
    try:
        await sender.send(email)
        log.status = sender.status
    except SendFailed as exc:
        log.detail = str(exc)[:300]
    return log


def _ranked(items: list[Notification]) -> list[Notification]:
    return sorted(items, key=lambda n: (_RANK.get(n.severity, 3), -(n.created_at.timestamp() if n.created_at else 0)))


# --------------------------------------------------------------------------- the switch (API)


async def switch(db: AsyncSession, user_id: uuid.UUID, on: bool, now: datetime) -> tuple[DeliveryAddress, dict]:
    """Turn alerts on or off. Turning them on emails the sample at once and marks every
    notification there now as emailed, so the first digest carries only what is new.
    Returns the row and what happened to the sample."""
    if get_email_sender() is None:
        raise ProblemException(409, "Email is not set up on this server", code="email_off")
    row = await email_row(db, user_id)
    if row is None or row.verified_at is None:
        raise ProblemException(409, "Verify your email address first", code="email_not_verified")
    if not on:
        row.alerts_since, row.updated_at = None, now
        return row, {}
    if row.alerts_since is not None:
        return row, {}  # already on: no second sample
    row.alerts_since, row.updated_at = now, now
    waiting = list((await db.scalars(select(Notification).where(
        Notification.user_id == user_id, Notification.emailed_at.is_(None))
        .with_for_update(skip_locked=True))).all())
    for n in waiting:  # what is there now is not "new" for the first digest, sample sent or not
        n.emailed_at = now
    relevant = _ranked([n for n in waiting if n.kind not in NOT_EMAILED])
    shown = relevant[:SAMPLE_ITEMS]
    if not await _room(db, user_id, now):
        return row, {"sample": "limited"}
    lines = ["You turned on email alerts in SPIDY. This is what SPIDY would send you right now:", ""]
    company, plans = await compliance.company_plans(db, user_id, compliance.uae_today())
    if company is not None:  # today's brief, the same sentence as on Home, even before the first morning check
        lines += [f"Today's brief: {compliance.brief_sentence(company, plans)[0]}", ""]
    lines += _item_lines(shown) or ["- Nothing new in your notifications."]
    if len(relevant) > len(shown):
        lines.append(f"- and {len(relevant) - len(shown)} more in SPIDY")
    lines += ["", "From now on SPIDY emails you a short digest when new reminders arrive, and a note when "
              "something is waiting for your approval."] + _footer()
    log = await _send(db, user_id, "sample", row.address,
                      Email(to=row.address, subject="SPIDY email alerts are on", text="\n".join(lines)),
                      len(shown), f"sample:{uuid.uuid4()}", now)
    return row, {"sample": log.status}


# --------------------------------------------------------------------------- the worker's job


async def send_alerts(db: AsyncSession, user_id: uuid.UUID, now: datetime, action_id: str | None = None) -> dict:
    """The `alert_email` job: the approval note for `action_id`, if given and still
    waiting, then a digest of notifications not yet emailed."""
    if get_email_sender() is None:
        return {"alerts": "email off"}
    address = await _address(db, user_id)
    if address is None or address.verified_at is None or address.alerts_since is None:
        return {"alerts": "off"}
    stats: dict = {}
    if action_id:
        stats["approval"] = await _approval(db, user_id, address, uuid.UUID(action_id), now)
    stats["digest"] = await _digest(db, user_id, address, now)
    return stats


async def _approval(db: AsyncSession, user_id: uuid.UUID, address: _Address, action_id: uuid.UUID,
                    now: datetime) -> str:
    action = (await db.execute(select(PendingAction.tool_id, PendingAction.status, PendingAction.expires_at)
                               .where(PendingAction.id == action_id, PendingAction.user_id == user_id))).first()
    if action is None or action.status != "pending":
        return "not waiting"
    key = f"approval:{action_id}"
    if await db.scalar(select(AlertEmail.id).where(AlertEmail.dedupe_key == key)) is not None:
        return "already emailed"
    if not await _room(db, user_id, now):
        return "limited"
    what = _WHAT.get(action.tool_id, "something")
    expires = action.expires_at.astimezone(_DUBAI).strftime("%d %b, %H:%M") if action.expires_at else None
    lines = [f"SPIDY prepared {what} and is waiting for you.", "",
             "Open SPIDY to look at it, then approve or decline it. Nothing happens until you do."]
    if expires:
        lines.append(f"It waits until {expires} (Dubai time).")
    lines += _footer()
    log = await _send(db, user_id, "approval", address.address,
                      Email(to=address.address, subject="SPIDY: something is waiting for your approval",
                            text="\n".join(lines)), 1, key, now)
    return log.status


async def _digest(db: AsyncSession, user_id: uuid.UUID, address: _Address, now: datetime) -> str:
    waiting = list((await db.scalars(select(Notification).where(
        Notification.user_id == user_id, Notification.emailed_at.is_(None))
        .with_for_update(skip_locked=True))).all())
    shown = _ranked([n for n in waiting if n.kind not in NOT_EMAILED])
    if not shown:
        if waiting:
            await db.execute(update(Notification).where(Notification.id.in_([n.id for n in waiting]))
                             .values(emailed_at=now))
        return "nothing new"
    if not await _room(db, user_id, now):
        return "limited"  # they stay unemailed for a later digest
    count = len(shown)
    lines = [f"{count} new {'alert' if count == 1 else 'alerts'} in SPIDY:", ""]
    lines += _item_lines(shown[:DIGEST_ITEMS])
    if count > DIGEST_ITEMS:
        lines.append(f"- and {count - DIGEST_ITEMS} more in SPIDY")
    lines += _footer()
    subject = f"SPIDY: {shown[0].title}" if count == 1 else f"SPIDY: {count} new alerts"
    log = await _send(db, user_id, "digest", address.address,
                      Email(to=address.address, subject=subject[:200], text="\n".join(lines)),
                      count, f"digest:{uuid.uuid4()}", now)
    if log.status in ("sent", "mock"):
        await db.execute(update(Notification).where(Notification.id.in_([n.id for n in waiting]))
                         .values(emailed_at=now))
    return log.status


# --------------------------------------------------------------------------- queueing the job


async def alerts_on(db: AsyncSession, user_id: uuid.UUID) -> bool:
    address = await _address(db, user_id)
    return bool(address and address.verified_at and address.alerts_since)


async def queue_alert_job(db: AsyncSession, tenant_id: uuid.UUID, user_id: uuid.UUID, now: datetime,
                          action_id: str | None = None) -> None:
    """Queue an `alert_email` job. A digest-only job is not queued twice for one person;
    each approval gets its own job, so none is lost to coalescing."""
    if action_id is None:
        queued = (await db.scalars(select(Job.payload).where(
            Job.kind == "alert_email", Job.tenant_id == tenant_id, Job.status == "queued"))).all()
        if any(p.get("user_id") == str(user_id) and not p.get("action_id") for p in queued):
            return
    payload = {"user_id": str(user_id), "trigger": "approval" if action_id else "notifications"}
    if action_id:
        payload["action_id"] = action_id
    db.add(Job(kind="alert_email", tenant_id=tenant_id, status="queued", run_after=now, payload=payload))
