"""Google Calendar after approval (ADR 0054, step 2): connect the person's own
calendar, and add an approved renewal pack's dates to it from the worker, once.

The refresh token is sealed with the household data key
(`calendar.refresh_token`). A data-key reset with `--new-deks` does not know
this field: the token then no longer opens, SPIDY marks the connection
"needs reconnect" and tells the person.
"""

import hashlib
import hmac
import secrets
import uuid
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.problems import ProblemException
from app.core.time import as_aware_utc
from app.db.membership import first_household_id
from app.db.models.delivery import CalendarConnection, Delivery
from app.db.models.jobs import Notification
from app.db.models.pending_action import PendingAction
from app.db.tenancy import set_user_context
from app.delivery import google_calendar as google
from app.delivery.service import LOOK_BACK, PACK_TOOL, mask
from app.security import fieldcrypt

FIELD = "calendar.refresh_token"
STATE_MINUTES = 10


def _hash(state: str) -> str:
    return hashlib.sha256(state.encode()).hexdigest()


async def connection(db: AsyncSession, user_id: uuid.UUID) -> CalendarConnection | None:
    return await db.scalar(select(CalendarConnection).where(CalendarConnection.user_id == user_id,
                                                            CalendarConnection.provider == "google"))


async def connected_calendar(db: AsyncSession, user_id: uuid.UUID) -> CalendarConnection | None:
    """The person's connected calendar, when Calendar is set up on this server; else None."""
    if not google.configured():
        return None
    row = await connection(db, user_id)
    return row if row is not None and row.status == "connected" else None


def state_of(row: CalendarConnection | None) -> dict:
    return {
        "available": google.configured(),
        "status": row.status if row else "not_connected",
        "connected": bool(row and row.status == "connected"),
        "account": mask(row.account_email) if row and row.account_email else None,
    }


async def start_connect(db: AsyncSession, user_id: uuid.UUID, now: datetime) -> str:
    """Google's consent page URL. Its `state` names the person and carries a random
    part kept here only as a hash, for 10 minutes, usable once."""
    if not google.configured():
        raise ProblemException(409, "Google Calendar is not set up on this server", code="calendar_off")
    tenant_id = await first_household_id(db, user_id)
    if tenant_id is None:
        raise ProblemException(409, "Set up your household first", code="no_household")
    row = await connection(db, user_id)
    if row is None:
        row = CalendarConnection(user_id=user_id, tenant_id=tenant_id, provider="google", status="pending")
        db.add(row)
    state = f"{user_id}.{secrets.token_urlsafe(32)}"
    row.state_sha256, row.state_expires_at, row.updated_at = _hash(state), now + timedelta(minutes=STATE_MINUTES), now
    return google.authorization_url(state)


async def finish_connect(db: AsyncSession, *, state: str, code: str, now: datetime) -> CalendarConnection:
    """The callback: check the state, exchange the code, keep the sealed refresh token.
    Raises ProblemException with a code the callback page words."""
    user_part = (state or "").split(".", 1)[0]
    try:
        user_id = uuid.UUID(user_part)
    except ValueError:
        raise ProblemException(400, "This link is not valid", code="bad_state") from None
    await set_user_context(db, user_id)  # the browser carries no sign-in; the state's hash decides
    row = await connection(db, user_id)
    expires = as_aware_utc(row.state_expires_at) if row is not None and row.state_expires_at else None
    if row is None or row.state_sha256 is None or not hmac.compare_digest(row.state_sha256, _hash(state)):
        raise ProblemException(400, "This link is not valid", code="bad_state")
    row.state_sha256, row.state_expires_at = None, None  # once only, whatever happens next
    if expires is None or now > expires:
        raise ProblemException(410, "This link has expired", code="state_expired")
    try:
        tokens = await google.exchange_code(code)
    except google.CalendarError as exc:
        raise ProblemException(502, str(exc), code="google_refused") from exc
    if google.SCOPE_EVENTS not in (tokens.get("scope") or "").split():
        raise ProblemException(403, "Calendar access was not allowed", code="scope_missing")
    if not tokens.get("refresh_token"):
        raise ProblemException(502, "Google did not give lasting access", code="no_refresh_token")
    row.refresh_token_enc = await fieldcrypt.seal(db, row.tenant_id, FIELD, tokens["refresh_token"])
    row.account_email = (tokens.get("email") or "")[:320] or None
    row.status, row.connected_at, row.updated_at = "connected", now, now
    return row


async def _refresh_token(db: AsyncSession, row: CalendarConnection) -> str | None:
    try:
        return await fieldcrypt.unseal(db, row.tenant_id, FIELD, row.refresh_token_enc)
    except Exception:  # noqa: BLE001 — a data key it no longer opens: the person connects again
        return None


async def disconnect(db: AsyncSession, user_id: uuid.UUID) -> None:
    row = await connection(db, user_id)
    if row is None:
        return
    token = await _refresh_token(db, row) if row.refresh_token_enc else None
    if token:
        await google.revoke(token)
    await db.delete(row)


async def send_pack_calendar(db: AsyncSession, user_id: uuid.UUID, tenant_id: uuid.UUID, now: datetime,
                             job_id: uuid.UUID | None = None) -> dict:
    """Add every approved pack's dates that asked for it, once each (`calendar:<action id>`)."""
    actions = (await db.scalars(select(PendingAction).where(
        PendingAction.user_id == user_id, PendingAction.tool_id == PACK_TOOL, PendingAction.status == "executed",
        PendingAction.executed_at >= now - LOOK_BACK).order_by(PendingAction.executed_at))).all()
    wanted = {f"calendar:{a.id}": a for a in actions if (a.args or {}).get("calendar_to")}
    if not wanted:
        return {"calendar": 0}
    done = set((await db.scalars(select(Delivery.dedupe_key).where(Delivery.dedupe_key.in_(list(wanted))))).all())
    row = await connection(db, user_id)
    stats = {"calendar": 0, "calendar_failed": 0, "calendar_skipped": 0}
    token: str | None = None
    for key, action in wanted.items():
        if key in done:
            continue
        target = action.args["calendar_to"]
        delivery = Delivery(user_id=user_id, action_id=action.id, channel="calendar",
                            masked_to=str(target.get("account") or "")[:320], status="skipped", dedupe_key=key)
        db.add(delivery)
        await db.flush()  # claims the send
        if not google.configured():
            delivery.detail = "Google Calendar is off on this server"
        elif row is None or str(row.id) != target.get("connection_id") or row.status != "connected":
            delivery.detail = "Google Calendar was disconnected after approval"
        else:
            try:
                if token is None:
                    refresh = await _refresh_token(db, row)
                    if refresh is None:
                        raise google.CalendarError("SPIDY can no longer open the saved access", reconnect=True)
                    token = await google.access_token(refresh)
                await google.add_all_day_events(token, str(action.id), action.args.get("calendar_events") or [])
                delivery.status = "sent"
            except google.CalendarError as exc:
                delivery.status, delivery.detail = "failed", str(exc)[:300]
                if exc.reconnect:
                    row.status = "needs_reconnect"
        stats["calendar" if delivery.status == "sent" else f"calendar_{delivery.status}"] += 1
        member = action.args.get("member", "")
        title, body, severity = {
            "sent": ("Added to Google Calendar", f"The renewal dates for {member} are in your Google Calendar.",
                     "info"),
            "failed": ("Not added to Google Calendar", f"The dates for {member} could not be added: "
                       f"{delivery.detail}. The calendar file is still in SPIDY.", "high"),
            "skipped": ("Not added to Google Calendar", f"The dates for {member} were not added: {delivery.detail}.",
                        "high"),
        }[delivery.status]
        db.add(Notification(tenant_id=tenant_id, user_id=user_id, kind="pack_calendar", title=title, body=body[:500],
                            link="/plan", severity=severity, dedupe_key=key, source_job_id=job_id))
    return stats
