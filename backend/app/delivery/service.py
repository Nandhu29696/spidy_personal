"""Sending after approval (ADR 0054): the person's own verified address, and
emailing approved renewal packs from the worker, once each."""

import hashlib
import hmac
import re
import secrets
import uuid
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.problems import ProblemException
from app.core.time import as_aware_utc
from app.db.models.delivery import Delivery, DeliveryAddress
from app.db.models.jobs import Notification
from app.db.models.pending_action import PendingAction
from app.providers.email import Attachment, Email, SendFailed, get_email_sender

CODE_MINUTES = 15
CODE_TRIES = 5
CODES_PER_HOUR = 3
PACK_TOOL = "prepare_renewal_pack"
DRAFT_TOOL = "email_draft"  # ADR 0065: an approved draft emailed to the person themselves
LOOK_BACK = timedelta(days=2)  # executed packs older than this are not emailed late

_EMAIL = re.compile(r"^[A-Za-z0-9._%+-]{1,64}@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,24}$")


def normalise(address: str) -> str:
    address = (address or "").strip()
    if len(address) > 254 or not _EMAIL.match(address):
        raise ProblemException(422, "That doesn't look like an email address", code="invalid_email")
    local, domain = address.rsplit("@", 1)
    return f"{local}@{domain.lower()}"


def mask(address: str) -> str:
    local, _, domain = address.partition("@")
    return f"{local[:1]}•••@{domain}"


def _code_hash(row_id: uuid.UUID, code: str) -> str:
    return hashlib.sha256(f"{row_id}:{code}".encode()).hexdigest()


def email_on() -> bool:
    return get_email_sender() is not None


def _sender_or_off():
    sender = get_email_sender()
    if sender is None:
        raise ProblemException(409, "Email is not set up on this server", code="email_off")
    return sender


async def email_row(db: AsyncSession, user_id: uuid.UUID) -> DeliveryAddress | None:
    return await db.scalar(select(DeliveryAddress).where(DeliveryAddress.user_id == user_id,
                                                         DeliveryAddress.channel == "email"))


async def verified_email(db: AsyncSession, user_id: uuid.UUID) -> DeliveryAddress | None:
    """The person's verified address, when email is on; else None."""
    if not email_on():
        return None
    row = await email_row(db, user_id)
    return row if row is not None and row.verified_at is not None else None


def state(row: DeliveryAddress | None) -> dict:
    sender = get_email_sender()
    return {
        "available": sender is not None,
        "mock": getattr(sender, "status", None) == "mock",
        "address": row.address if row else None,
        "masked": mask(row.address) if row else None,
        "verified": bool(row and row.verified_at),
        "code_pending": bool(row and row.verified_at is None and row.code_sha256),
        # Email alerts (ADR 0067): on only for a verified address.
        "alerts": bool(row and row.verified_at and row.alerts_since),
        "alerts_per_day": get_settings().email_alerts_per_day,
    }


async def start(db: AsyncSession, user_id: uuid.UUID, address: str, now: datetime) -> tuple[DeliveryAddress, str]:
    """Set the address and email it a code. A new address is unverified until the code comes back.
    Returns the row and the code; only the route decides whether a mock code may be shown."""
    sender = _sender_or_off()
    address = normalise(address)
    row = await email_row(db, user_id)
    if row is None:
        row = DeliveryAddress(id=uuid.uuid4(), user_id=user_id, channel="email", address=address,
                              code_attempts=0, codes_sent=0)
        db.add(row)
    elif row.address != address:
        row.address, row.verified_at, row.alerts_since = address, None, None
    window = as_aware_utc(row.codes_window_start) if row.codes_window_start else None
    if window is None or now - window >= timedelta(hours=1):
        row.codes_window_start, row.codes_sent = now, 0
    if row.codes_sent >= CODES_PER_HOUR:
        raise ProblemException(429, "Too many codes this hour. Try again later.", code="too_many_codes")
    code = f"{secrets.randbelow(1_000_000):06d}"
    row.code_sha256 = _code_hash(row.id, code)
    row.code_expires_at = now + timedelta(minutes=CODE_MINUTES)
    row.code_attempts = 0
    row.codes_sent += 1
    row.updated_at = now
    try:
        await sender.send(Email(
            to=address,
            subject=f"Your SPIDY code: {code}",
            text=(f"Your SPIDY code is {code}. It works for {CODE_MINUTES} minutes.\n\n"
                  "Enter it in SPIDY to let it email you the checklists you approve. "
                  "If you didn't ask for this, ignore this email: nothing will be sent to you.\n\n— SPIDY"),
        ))
    except SendFailed as exc:
        raise ProblemException(502, f"The code could not be sent: {exc}", code="email_failed") from exc
    return row, code


async def verify(db: AsyncSession, user_id: uuid.UUID, code: str, now: datetime) -> DeliveryAddress:
    _sender_or_off()
    row = await email_row(db, user_id)
    if row is None or row.code_sha256 is None:
        raise ProblemException(409, "There is no code waiting. Ask for a new one.", code="no_code")
    expires = as_aware_utc(row.code_expires_at) if row.code_expires_at else None
    if expires is None or now > expires or row.code_attempts >= CODE_TRIES:
        row.code_sha256 = None
        raise ProblemException(410, "That code has expired. Ask for a new one.", code="code_expired")
    if not hmac.compare_digest(row.code_sha256, _code_hash(row.id, (code or "").strip())):
        row.code_attempts += 1
        raise ProblemException(400, "That code is not right", code="wrong_code",
                               extra={"tries_left": max(CODE_TRIES - row.code_attempts, 0)})
    row.verified_at, row.code_sha256, row.code_expires_at, row.updated_at = now, None, None, now
    return row


async def remove(db: AsyncSession, user_id: uuid.UUID) -> None:
    row = await email_row(db, user_id)
    if row is not None:
        await db.delete(row)


# --- the pack email, sent by the worker (handlers.pack_delivery) ------------------

def pack_email(to: str, pack: dict, calendar_ics: str | None) -> Email:
    member = pack.get("member", "your family member")
    lines = [f"You approved this renewal checklist in SPIDY for {member}.", ""]
    for i, event in enumerate(pack.get("calendar_events") or [], start=1):
        title = str(event.get("summary", "")).removeprefix("SPIDY: ")
        lines.append(f"{i}. {title}: start by {event.get('date')}")
        if event.get("description"):
            lines.append(f"   {event['description']}")
    lines += ["", "The calendar file is attached: open it to add these dates to your calendar." if calendar_ics
              else "", "SPIDY never pays fees or submits applications. Check the current requirements on the "
              "official sites before you go.", "", "— SPIDY. Sent because you approved it on your device."]
    attachments = [Attachment("spidy-renewals.ics", "text/calendar", calendar_ics.encode())] if calendar_ics else []
    return Email(to=to, subject=f"SPIDY renewal checklist: {member}", text="\n".join(lines), attachments=attachments)


def draft_email(to: str, draft: dict) -> Email:
    """The approved draft, to the person's own address, for them to forward. Never to the recipient."""
    recipient = draft.get("to", "the recipient")
    if draft.get("to_address"):
        recipient += f" ({draft['to_address']})"
    lines = [f"Here is the email you approved in SPIDY, for you to send to {recipient}.",
             "SPIDY has not sent it to them.", "", "-----", f"Subject: {draft.get('subject', '')}", "",
             str(draft.get("body", "")), "-----", "", "— SPIDY. Sent to you because you approved it on your device."]
    return Email(to=to, subject=f"SPIDY draft: {draft.get('subject', '')}"[:200], text="\n".join(lines))


async def send_pack_emails(db: AsyncSession, user_id: uuid.UUID, tenant_id: uuid.UUID, now: datetime,
                           job_id: uuid.UUID | None = None) -> dict:
    """Email every approved pack or draft (ADR 0065) of this person that asked for
    it and has not been emailed. The `deliveries` row is claimed before sending, so a second job or
    event never sends the same pack twice."""
    actions = (await db.scalars(select(PendingAction).where(
        PendingAction.user_id == user_id, PendingAction.tool_id.in_((PACK_TOOL, DRAFT_TOOL)),
        PendingAction.status == "executed", PendingAction.executed_at >= now - LOOK_BACK)
        .order_by(PendingAction.executed_at))).all()
    wanted = {f"email:{a.id}": a for a in actions if (a.args or {}).get("email_to")}
    if not wanted:
        return {"emailed": 0}
    done = set((await db.scalars(select(Delivery.dedupe_key).where(Delivery.dedupe_key.in_(list(wanted))))).all())
    row = await email_row(db, user_id)
    sender = get_email_sender()
    stats = {"emailed": 0, "mock": 0, "failed": 0, "skipped": 0}
    for key, action in wanted.items():
        if key in done:
            continue
        email_to = action.args["email_to"]
        delivery = Delivery(user_id=user_id, action_id=action.id, channel="email",
                            masked_to=email_to.get("masked", ""), status="skipped", dedupe_key=key)
        db.add(delivery)
        await db.flush()  # claims the send
        if sender is None:
            delivery.detail = "email is off on this server"
        elif row is None or str(row.id) != email_to.get("address_id") or row.verified_at is None \
                or mask(row.address) != email_to.get("masked"):
            delivery.detail = "the address was changed or removed after approval"
        else:
            try:
                await sender.send(draft_email(row.address, action.args) if action.tool_id == DRAFT_TOOL else
                                  pack_email(row.address, action.args, (action.result or {}).get("calendar_ics")))
                delivery.status = sender.status
            except SendFailed as exc:
                delivery.status, delivery.detail = "failed", str(exc)[:300]
        stats["emailed" if delivery.status == "sent" else delivery.status] += 1
        if action.tool_id == DRAFT_TOOL:
            kind, link, what = "draft_emailed", "/", f"The draft to {action.args.get('to', 'them')}"
            title, body, severity = {
                "sent": ("Draft emailed", f"{what} was emailed to you at {delivery.masked_to}.", "info"),
                "mock": ("Mock: draft not really sent", f"This server uses mock email, so the draft to "
                         f"{action.args.get('to', 'them')} was not sent to {delivery.masked_to}.", "info"),
                "failed": ("Draft not emailed", f"{what} could not be emailed: {delivery.detail}. It is still in "
                           "SPIDY.", "high"),
                "skipped": ("Draft not emailed", f"{what} was not emailed: {delivery.detail}.", "high"),
            }[delivery.status]
        else:
            kind, link, member = "pack_emailed", "/plan", action.args.get("member", "")
            title, body, severity = {
                "sent": ("Checklist emailed", f"The renewal checklist for {member} was emailed to "
                         f"{delivery.masked_to}.", "info"),
                "mock": ("Mock: checklist not really sent", f"This server uses mock email, so the checklist for "
                         f"{member} was not sent to {delivery.masked_to}.", "info"),
                "failed": ("Checklist not emailed", f"The checklist for {member} could not be emailed: "
                           f"{delivery.detail}. It is still in SPIDY.", "high"),
                "skipped": ("Checklist not emailed", f"The checklist for {member} was not emailed: "
                            f"{delivery.detail}.", "high"),
            }[delivery.status]
        db.add(Notification(tenant_id=tenant_id, user_id=user_id, kind=kind, title=title, body=body[:500],
                            link=link, severity=severity, dedupe_key=key, source_job_id=job_id))
    return stats
